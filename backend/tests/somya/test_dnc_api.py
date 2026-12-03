"""
WHAT THIS FILE IS FOR
  HTTP API and concurrency tests for P3-2: manual row element validation and
  Do-Not-Change group CRUD (POST / PATCH / DELETE /sessions/{id}/do-not-change),
  exercising the real FastAPI app and LangGraph/SQLite checkpointer offline.

WHERE IT SITS IN THE WORKFLOW
  pytest (make test) -> TestClient(app) -> routes/review.py Do-Not-Change endpoints -> graph checkpoint (SQLite).

ON THE FRONTEND
  Nothing; guards the Do-Not-Change panel's API (components/review/DoNotChangeManager.tsx).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, graph
from app.main import app
from app.models import DoNotChange
from app.pipeline import extract as extract_mod


@pytest.fixture
def client(
    isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """FastAPI TestClient with isolated DB, caches, and offline LLM mode."""
    _ = isolated_db
    for name, attr in (("sessions", "SESSIONS_DIR"), ("cache", "CACHE_DIR"), ("llm", "LLM_CACHE_DIR")):
        d = tmp_path / name
        d.mkdir()
        monkeypatch.setattr(config, attr, d)
        if name == "cache":
            monkeypatch.setattr(extract_mod, "CACHE_DIR", d)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    return TestClient(app)


def _advance_to_in_review(session_id: str) -> None:
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "needs_input"
    graph.submit_answers(session_id, {})
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "rows_ready"


def _unassigned_element_ids(session_id: str, count: int = 2) -> list[str]:
    """Return real extracted element IDs that are not currently in any Do-Not-Change group."""
    state = graph.get_state(session_id)
    assigned: set[str] = set()
    for g in state.get("do_not_change", []):
        assigned.update(g.get("element_ids", []))
    free = [el["id"] for el in state.get("elements", []) if el["id"] not in assigned]
    assert len(free) >= count, f"Expected at least {count} unassigned elements, got {len(free)}"
    return free[:count]


# ---------------------------------------------------------------- Manual row validation & lifecycle
def test_manual_row_rejects_unknown_element_id(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    res = client.post(
        f"/sessions/{session_id}/rows",
        json={
            "element": "Custom note",
            "current_value": "None",
            "new_value": "Add symbol",
            "location": "Back panel, page 1",
            "reason": "Reviewer addition",
            "element_ids": ["E99999"],
        },
    )
    assert res.status_code == 400
    assert "E99999" in res.json()["detail"]


def test_manual_row_persists_across_checkpoint_reload_and_supports_p3_1_decisions(
    client: TestClient,
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 1)

    create_res = client.post(
        f"/sessions/{session_id}/rows",
        json={
            "element": "Recycling icon",
            "current_value": "Not present",
            "new_value": "Add How2Recycle box",
            "location": "Back panel, page 1",
            "reason": "Sustainability mandate",
            "theme": "copy",
            "element_ids": eids,
        },
    )
    assert create_res.status_code == 200
    created = create_res.json()
    row_id = created["id"]
    assert created["origin"] == "manual"
    assert created["status"] == "accepted"
    assert created["element_ids"] == eids

    # Simulate fresh process / checkpoint reload.
    graph.reset_app()
    state = client.get(f"/sessions/{session_id}/state").json()
    assert any(r["id"] == row_id and r["element"] == "Recycling icon" for r in state["rows"])

    # Edit via P3-1 PATCH endpoint.
    edit_res = client.patch(
        f"/sessions/{session_id}/rows/{row_id}",
        json={"status": "edited", "new_value": "Add How2Recycle Paper Box"},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["status"] == "edited"
    assert edit_res.json()["new_value"] == "Add How2Recycle Paper Box"

    # Reject via P3-1 PATCH endpoint -> moves element into Reserved "Rejected changes" group.
    reject_res = client.patch(
        f"/sessions/{session_id}/rows/{row_id}",
        json={"status": "rejected"},
    )
    assert reject_res.status_code == 200
    brief = client.post(f"/sessions/{session_id}/brief").json()
    rejected_group = next(
        (g for g in brief["do_not_change"] if g["group"] == "Rejected changes"),
        None,
    )
    assert rejected_group is not None
    assert eids[0] in rejected_group["element_ids"]


# ---------------------------------------------------------------- DNC CRUD
def test_dnc_create_edit_delete_and_checkpoint_persistence(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 2)

    # Create
    create_res = client.post(
        f"/sessions/{session_id}/do-not-change",
        json={
            "group": "  Legal Lockup  ",
            "element_ids": [eids[0], eids[0]],  # duplicate deduplicated
            "note": "  Do not touch legal copy  ",
        },
    )
    assert create_res.status_code == 200
    body = create_res.json()
    created = body["group"]
    DoNotChange(**created)
    assert created["group"] == "Legal Lockup"
    assert created["element_ids"] == [eids[0]]
    assert created["note"] == "Do not touch legal copy"
    assert len(created["items"]) == 1 and created["items"][0].strip() != ""
    assert any(g["group"] == "Legal Lockup" for g in body["do_not_change"])

    # Edit note & element_ids
    encoded = quote("Legal Lockup", safe="")
    patch_res = client.patch(
        f"/sessions/{session_id}/do-not-change/{encoded}",
        json={"element_ids": [eids[0], eids[1]], "note": "Updated legal note"},
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()["group"]
    assert updated["element_ids"] == [eids[0], eids[1]]
    assert len(updated["items"]) == 2
    assert updated["note"] == "Updated legal note"

    # Survives checkpoint reload
    graph.reset_app()
    reloaded = client.get(f"/sessions/{session_id}/state").json()
    found = next((g for g in reloaded["do_not_change"] if g["group"] == "Legal Lockup"), None)
    assert found is not None
    assert found["element_ids"] == [eids[0], eids[1]]
    assert found["note"] == "Updated legal note"

    # Delete
    del_res = client.delete(f"/sessions/{session_id}/do-not-change/{encoded}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] == "Legal Lockup"
    assert all(g["group"] != "Legal Lockup" for g in del_res.json()["do_not_change"])

    # Verify deletion survives checkpoint reload
    graph.reset_app()
    after_del = client.get(f"/sessions/{session_id}/state").json()
    assert all(g["group"] != "Legal Lockup" for g in after_del["do_not_change"])


def test_dnc_reserved_rejected_changes_group_is_protected(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 1)

    # Cannot create a group named "Rejected changes" (case-insensitive)
    res_create = client.post(
        f"/sessions/{session_id}/do-not-change",
        json={"group": "rejected changes", "element_ids": eids, "note": "Try overwrite"},
    )
    assert res_create.status_code == 400

    # Reject a real row so "Rejected changes" exists
    rows = graph.get_state(session_id).get("rows", [])
    reject_target = next(r for r in rows if r.get("element_ids"))
    assert (
        client.patch(
            f"/sessions/{session_id}/rows/{reject_target['id']}",
            json={"status": "rejected"},
        ).status_code
        == 200
    )

    encoded = quote("Rejected changes", safe="")
    # Cannot edit
    assert (
        client.patch(
            f"/sessions/{session_id}/do-not-change/{encoded}",
            json={"note": "Tampered"},
        ).status_code
        == 400
    )
    # Cannot delete
    assert client.delete(f"/sessions/{session_id}/do-not-change/{encoded}").status_code == 400

    # Cannot steal a rejected element into a custom group
    res_steal = client.post(
        f"/sessions/{session_id}/do-not-change",
        json={
            "group": "Custom Group",
            "element_ids": [reject_target["element_ids"][0]],
            "note": "Steal rejected",
        },
    )
    assert res_steal.status_code == 409
    assert "Rejected changes" in res_steal.json()["detail"]


def test_dnc_validation_duplicates_and_element_conflicts(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 2)

    # Unknown element ID -> 400
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Bad IDs", "element_ids": ["E99999"], "note": ""},
        ).status_code
        == 400
    )

    # Empty element_ids -> 400
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Empty", "element_ids": [], "note": ""},
        ).status_code
        == 400
    )

    # Valid create
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Group A", "element_ids": [eids[0]], "note": "Note A"},
        ).status_code
        == 200
    )

    # Duplicate group name (case-insensitive) -> 409
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "group a", "element_ids": [eids[1]], "note": "Dup"},
        ).status_code
        == 409
    )

    # Element already assigned to Group A -> 409
    res_overlap = client.post(
        f"/sessions/{session_id}/do-not-change",
        json={"group": "Group B", "element_ids": [eids[0]], "note": "Overlap"},
    )
    assert res_overlap.status_code == 409
    assert "Group A" in res_overlap.json()["detail"]

    # Empty PATCH body -> 400
    assert (
        client.patch(
            f"/sessions/{session_id}/do-not-change/{quote('Group A', safe='')}",
            json={},
        ).status_code
        == 400
    )

    # Unknown group -> 404
    assert (
        client.patch(
            f"/sessions/{session_id}/do-not-change/DoesNotExist",
            json={"note": "x"},
        ).status_code
        == 404
    )
    assert client.delete(f"/sessions/{session_id}/do-not-change/DoesNotExist").status_code == 404


def test_dnc_status_guards_before_review_and_after_final(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    # Before analysis (status=analyzing) -> 400
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Early", "element_ids": ["E001"], "note": ""},
        ).status_code
        == 400
    )

    # Advance to final -> 400
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 1)
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Before Final", "element_ids": eids, "note": ""},
        ).status_code
        == 200
    )
    for row in graph.get_state(session_id).get("rows", []):
        graph.decide_row(session_id, row["id"], "accepted")
    graph.finalize(session_id)

    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "After Final", "element_ids": eids, "note": ""},
        ).status_code
        == 400
    )
    assert (
        client.delete(
            f"/sessions/{session_id}/do-not-change/{quote('Before Final', safe='')}"
        ).status_code
        == 400
    )


def test_dnc_concurrent_mutations_preserve_all_updates_and_rejections(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 2)
    rows = graph.get_state(session_id).get("rows", [])
    reject_row = next(r for r in rows if r.get("element_ids") and r["element_ids"][0] not in eids)

    def add_group_1() -> None:
        graph.add_do_not_change_group(session_id, "Concurrent 1", [eids[0]], note="C1")

    def add_group_2() -> None:
        graph.add_do_not_change_group(session_id, "Concurrent 2", [eids[1]], note="C2")

    def reject_a_row() -> None:
        graph.decide_row(session_id, reject_row["id"], "rejected")

    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = [pool.submit(add_group_1), pool.submit(add_group_2), pool.submit(reject_a_row)]
        for f in futs:
            f.result()

    final_dnc = graph.get_state(session_id).get("do_not_change", [])
    names = {g["group"] for g in final_dnc}
    assert "Concurrent 1" in names
    assert "Concurrent 2" in names
    assert "Rejected changes" in names
    rejected_group = next(g for g in final_dnc if g["group"] == "Rejected changes")
    assert set(reject_row["element_ids"]) <= set(rejected_group["element_ids"])


def test_rejecting_row_removes_elements_from_custom_dnc_group_and_keeps_it_editable(
    client: TestClient,
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    state = graph.get_state(session_id)
    rows = state.get("rows", [])
    assigned: set[str] = set()
    for g in state.get("do_not_change", []):
        assigned.update(g.get("element_ids", []))

    target_row = next(
        r for r in rows if r.get("element_ids") and all(eid not in assigned for eid in r["element_ids"])
    )
    row_eid = target_row["element_ids"][0]
    other_eid = next(
        el["id"]
        for el in state.get("elements", [])
        if el["id"] not in assigned and el["id"] not in target_row["element_ids"]
    )

    # 1. Create a custom DNC group containing both the row's element and another element.
    create_res = client.post(
        f"/sessions/{session_id}/do-not-change",
        json={
            "group": "Reviewer Custom",
            "element_ids": [row_eid, other_eid],
            "note": "Keep brand lockup intact",
        },
    )
    assert create_res.status_code == 200

    # 2. Reject the brief row.
    reject_res = client.patch(
        f"/sessions/{session_id}/rows/{target_row['id']}",
        json={"status": "rejected"},
    )
    assert reject_res.status_code == 200

    # 3 & 4. Verify single-group ownership: row_eid only in "Rejected changes", custom keeps other_eid + note.
    dnc = client.post(f"/sessions/{session_id}/brief").json()["do_not_change"]
    rejected_group = next(g for g in dnc if g["group"] == "Rejected changes")
    custom_group = next(g for g in dnc if g["group"] == "Reviewer Custom")

    assert row_eid in rejected_group["element_ids"]
    assert row_eid not in custom_group["element_ids"]
    assert custom_group["element_ids"] == [other_eid]
    assert len(custom_group["items"]) == 1
    assert custom_group["note"] == "Keep brand lockup intact"

    # 5. Verify subsequent editing of the custom group succeeds without 409 conflict.
    encoded = quote("Reviewer Custom", safe="")
    patch_res = client.patch(
        f"/sessions/{session_id}/do-not-change/{encoded}",
        json={"element_ids": [other_eid], "note": "Updated note after rejection"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["group"]["note"] == "Updated note after rejection"

    # 6. Verify checkpoint reload preserves the exact state.
    graph.reset_app()
    reloaded_dnc = client.get(f"/sessions/{session_id}/state").json()["do_not_change"]
    reloaded_rejected = next(g for g in reloaded_dnc if g["group"] == "Rejected changes")
    reloaded_custom = next(g for g in reloaded_dnc if g["group"] == "Reviewer Custom")
    assert row_eid in reloaded_rejected["element_ids"]
    assert reloaded_custom["element_ids"] == [other_eid]
    assert reloaded_custom["note"] == "Updated note after rejection"


def test_finalize_serializes_with_concurrent_dnc_mutation(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    eids = _unassigned_element_ids(session_id, 1)

    for row in graph.get_state(session_id).get("rows", []):
        graph.decide_row(session_id, row["id"], "accepted")

    dnc_outcome: list[str] = []

    def run_finalize() -> dict[str, int]:
        return graph.finalize(session_id)

    def run_dnc_add() -> None:
        try:
            graph.add_do_not_change_group(session_id, "Race Group", eids, note="Concurrent")
            dnc_outcome.append("added")
        except ValueError:
            # Expected if finalize acquired the lock first and transitioned status to "final".
            dnc_outcome.append("blocked_by_final")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_fin = pool.submit(run_finalize)
        f_dnc = pool.submit(run_dnc_add)
        fin_result = f_fin.result()
        f_dnc.result()

    assert fin_result == {"final_version": 1}
    state = graph.get_state(session_id)
    assert state.get("status") == "final"
    assert dnc_outcome in (["added"], ["blocked_by_final"])
    names = {g["group"] for g in state.get("do_not_change", [])}
    if dnc_outcome == ["added"]:
        assert "Race Group" in names
    else:
        assert "Race Group" not in names


def test_graph_add_manual_row_enforces_in_review_status_directly(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    row_payload = {
        "element": "Direct graph row",
        "current_value": "Old",
        "new_value": "New",
        "location": "Front panel, page 1",
        "reason": "Direct guard test",
    }

    # While analyzing -> ValueError
    with pytest.raises(ValueError, match="in review"):
        graph.add_manual_row(session_id, row_payload)

    # Advance to final -> ValueError
    _advance_to_in_review(session_id)
    for row in graph.get_state(session_id).get("rows", []):
        graph.decide_row(session_id, row["id"], "accepted")
    graph.finalize(session_id)

    with pytest.raises(ValueError, match="in review"):
        graph.add_manual_row(session_id, row_payload)
