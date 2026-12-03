"""
WHAT THIS FILE IS FOR
  Focused backend tests for P3-3: finalization readiness validation, immutable versioned
  brief snapshots, concurrent finalization safety, final-state mutation locks, and
  checkpoint reload survival.

WHERE IT SITS IN THE WORKFLOW
  pytest (make test) -> TestClient(app) -> POST /sessions/{id}/finalize -> versioned brief snapshot in SQLite.

ON THE FRONTEND
  Nothing; guards the Finalise button and the exports that follow it.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, graph
from app.main import app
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


def _unassigned_element_id(session_id: str) -> str:
    state = graph.get_state(session_id)
    assigned: set[str] = set()
    for g in state.get("do_not_change", []):
        assigned.update(g.get("element_ids", []))
    return next(el["id"] for el in state.get("elements", []) if el["id"] not in assigned)


def test_empty_brief_cannot_be_finalized(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    # Clear rows in checkpoint to simulate an empty brief.
    graph.app().update_state(graph._cfg(session_id), {"rows": []})  # pyright: ignore[reportPrivateUsage]

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 400
    assert "no rows" in res.json()["detail"].lower()
    assert graph.get_state(session_id).get("status") == "in_review"


def test_pending_rows_block_finalization_with_409(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    rows = graph.get_state(session_id).get("rows", [])
    assert len(rows) >= 2
    client.patch(f"/sessions/{session_id}/rows/{rows[0]['id']}", json={"status": "accepted"})

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 409
    assert res.json()["pending"] == [r["id"] for r in rows[1:]]
    assert graph.get_state(session_id).get("status") == "in_review"
    assert graph.get_state(session_id).get("final_snapshot") is None


def test_all_four_decided_statuses_permit_finalization_and_write_immutable_snapshot(
    client: TestClient,
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    rows = graph.get_state(session_id).get("rows", [])
    assert len(rows) >= 4

    # Apply all four valid decided statuses: accepted, edited, rejected, deferred.
    assert client.patch(f"/sessions/{session_id}/rows/{rows[0]['id']}", json={"status": "accepted"}).status_code == 200
    assert (
        client.patch(
            f"/sessions/{session_id}/rows/{rows[1]['id']}",
            json={"status": "edited", "new_value": "Edited Final Value"},
        ).status_code
        == 200
    )
    assert client.patch(f"/sessions/{session_id}/rows/{rows[2]['id']}", json={"status": "rejected"}).status_code == 200
    assert client.patch(f"/sessions/{session_id}/rows/{rows[3]['id']}", json={"status": "deferred"}).status_code == 200
    for row in rows[4:]:
        assert client.patch(f"/sessions/{session_id}/rows/{row['id']}", json={"status": "accepted"}).status_code == 200

    brief_before = client.post(f"/sessions/{session_id}/brief").json()

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 200
    assert res.json() == {"final_version": 1}

    # Verify snapshot schema, contents, timestamp, and audit log.
    state = graph.get_state(session_id)
    assert state.get("status") == "final"
    assert state.get("final_version") == 1

    snapshot = state.get("final_snapshot")
    assert isinstance(snapshot, dict)
    assert snapshot["final_version"] == 1
    # Valid ISO-8601 UTC timestamp.
    parsed_ts = datetime.fromisoformat(snapshot["finalized_at"])
    assert parsed_ts.tzinfo is not None
    assert snapshot["rows"] == brief_before["rows"]
    assert snapshot["do_not_change"] == brief_before["do_not_change"]

    statuses_in_snapshot = {r["status"] for r in snapshot["rows"]}
    assert {"accepted", "edited", "rejected", "deferred"} <= statuses_in_snapshot

    audit = graph.audit_log(session_id)
    assert sum(1 for entry in audit if entry["action"] == "finalize") == 1

    # Verify snapshot independence from subsequent in-memory mutation of returned dicts.
    snapshot["rows"][0]["new_value"] = "MUTATED_IN_MEMORY"
    snapshot["do_not_change"].clear()
    fresh_state = graph.get_state(session_id)
    fresh_snapshot = fresh_state.get("final_snapshot")
    assert isinstance(fresh_snapshot, dict)
    assert fresh_snapshot["rows"][0]["new_value"] != "MUTATED_IN_MEMORY"
    assert fresh_snapshot["do_not_change"] == brief_before["do_not_change"]

    # Verify snapshot survives checkpoint reload.
    graph.reset_app()
    reloaded = client.get(f"/sessions/{session_id}/state").json()
    assert reloaded["status"] == "final"
    assert reloaded["final_version"] == 1
    assert reloaded["final_snapshot"] == fresh_snapshot


def test_duplicate_and_concurrent_finalization_do_not_create_duplicate_versions(
    client: TestClient,
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    for row in graph.get_state(session_id).get("rows", []):
        graph.decide_row(session_id, row["id"], "accepted")

    # Concurrent graph.finalize calls serialize under _session_lock and yield version 1.
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = [f.result() for f in [pool.submit(graph.finalize, session_id) for _ in range(3)]]

    assert results == [{"final_version": 1}, {"final_version": 1}, {"final_version": 1}]
    state = graph.get_state(session_id)
    assert state.get("final_version") == 1
    snapshot_first = state.get("final_snapshot")
    assert isinstance(snapshot_first, dict)

    # Repeated HTTP POST /finalize returns 400 and does not alter version or snapshot.
    res_repeat = client.post(f"/sessions/{session_id}/finalize")
    assert res_repeat.status_code == 400
    assert "already finalized" in res_repeat.json()["detail"].lower()

    # Repeated direct graph.finalize returns deterministic version 1 without overwriting snapshot.
    assert graph.finalize(session_id) == {"final_version": 1}
    assert graph.get_state(session_id).get("final_snapshot") == snapshot_first
    audit = graph.audit_log(session_id)
    assert sum(1 for entry in audit if entry["action"] == "finalize") == 1


def test_finalize_racing_with_row_mutation_is_serialized(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    rows = graph.get_state(session_id).get("rows", [])
    for row in rows:
        graph.decide_row(session_id, row["id"], "accepted")

    target_row_id = rows[0]["id"]
    edit_outcome: list[str] = []

    def do_edit() -> None:
        try:
            graph.decide_row(session_id, target_row_id, "edited", new_value="Race Edit")
            edit_outcome.append("edited")
        except ValueError:
            edit_outcome.append("blocked_by_final")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_fin = pool.submit(graph.finalize, session_id)
        f_edit = pool.submit(do_edit)
        fin = f_fin.result()
        f_edit.result()

    assert fin == {"final_version": 1}
    state = graph.get_state(session_id)
    snapshot = state.get("final_snapshot")
    assert isinstance(snapshot, dict)
    row_in_snapshot = next(r for r in snapshot["rows"] if r["id"] == target_row_id)

    # Snapshot must match whichever serialized order ran — never inconsistent.
    if edit_outcome == ["edited"]:
        assert row_in_snapshot["new_value"] == "Race Edit"
    else:
        assert edit_outcome == ["blocked_by_final"]
        assert row_in_snapshot["new_value"] != "Race Edit"


def test_all_review_mutations_rejected_after_finalization_and_snapshot_unchanged(
    client: TestClient,
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    free_eid = _unassigned_element_id(session_id)

    # Create a custom DNC group before finalization.
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Locked Group", "element_ids": [free_eid], "note": "Keep"},
        ).status_code
        == 200
    )

    rows = graph.get_state(session_id).get("rows", [])
    for row in rows:
        graph.decide_row(session_id, row["id"], "accepted")

    assert client.post(f"/sessions/{session_id}/finalize").status_code == 200
    snapshot_before = graph.get_state(session_id).get("final_snapshot")
    assert isinstance(snapshot_before, dict)

    # HTTP route guards
    assert client.patch(f"/sessions/{session_id}/rows/{rows[0]['id']}", json={"status": "rejected"}).status_code == 400
    assert (
        client.post(
            f"/sessions/{session_id}/rows",
            json={
                "element": "Late row",
                "current_value": "A",
                "new_value": "B",
                "location": "Front panel, page 1",
                "reason": "Too late",
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/sessions/{session_id}/do-not-change",
            json={"group": "Late Group", "element_ids": [free_eid], "note": ""},
        ).status_code
        == 400
    )
    encoded_group = quote("Locked Group", safe="")
    assert (
        client.patch(
            f"/sessions/{session_id}/do-not-change/{encoded_group}",
            json={"note": "Tampered"},
        ).status_code
        == 400
    )
    assert client.delete(f"/sessions/{session_id}/do-not-change/{encoded_group}").status_code == 400
    assert client.post(f"/sessions/{session_id}/answers", json={"answers": {}}).status_code == 400

    # Direct graph-layer guards
    with pytest.raises(ValueError, match="final"):
        graph.decide_row(session_id, rows[0]["id"], "rejected")
    with pytest.raises(ValueError, match="in review"):
        graph.add_manual_row(
            session_id,
            {"element": "X", "current_value": "A", "new_value": "B", "location": "Front", "reason": "Y"},
        )
    with pytest.raises(ValueError, match="in review"):
        graph.add_do_not_change_group(session_id, "Late", [free_eid])
    with pytest.raises(ValueError, match="in review"):
        graph.update_do_not_change_group(session_id, "Locked Group", note="Tampered")
    with pytest.raises(ValueError, match="in review"):
        graph.delete_do_not_change_group(session_id, "Locked Group")

    # Persisted snapshot remains completely unchanged.
    assert graph.get_state(session_id).get("final_snapshot") == snapshot_before
