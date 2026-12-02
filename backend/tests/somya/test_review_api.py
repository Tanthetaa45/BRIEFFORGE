"""
WHAT THIS FILE IS FOR
  HTTP API tests for backend/app/routes/review.py (Part 4: GET /sessions/{id}/issues and
  POST /sessions/{id}/brief), exercising the real FastAPI app and LangGraph/SQLite stack
  offline against the shared isolated_db fixture.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> TestClient(app) -> routes/review.py -> graph.get_state().

ON THE FRONTEND
  Guards the Conflicts/Questions tabs (Step 2) and Review table / Do-Not-Change drawer (Step 3).
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, graph
from app.main import app
from app.models import BriefRow, Conflict, DoNotChange, Question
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


def _advance_to_needs_input(session_id: str) -> None:
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "needs_input"


def _advance_to_in_review(session_id: str) -> None:
    _advance_to_needs_input(session_id)
    graph.submit_answers(session_id, {})
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "rows_ready"


def _advance_to_final(session_id: str) -> None:
    _advance_to_in_review(session_id)
    rows = graph.get_state(session_id).get("rows", [])
    for row in rows:
        graph.decide_row(session_id, row["id"], "accepted")
    graph.finalize(session_id)


# ---------------------------------------------------------------- GET /sessions/{id}/issues
def test_issues_before_analysis_returns_empty_arrays_without_mutating_state(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    before = dict(graph.get_state(session_id))

    res = client.get(f"/sessions/{session_id}/issues")
    assert res.status_code == 200
    assert res.json() == {"conflicts": [], "questions": []}
    assert dict(graph.get_state(session_id)) == before


def test_issues_at_needs_input_returns_validated_conflicts_and_questions(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_needs_input(session_id)
    before = dict(graph.get_state(session_id))

    res = client.get(f"/sessions/{session_id}/issues")
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"conflicts", "questions"}
    assert "warnings" not in body
    assert len(body["conflicts"]) >= 1
    assert len(body["questions"]) == 5

    # Validate every item against the shared Pydantic models.
    for c in body["conflicts"]:
        Conflict(**c)
    for q in body["questions"]:
        Question(**q)

    assert dict(graph.get_state(session_id)) == before


def test_issues_in_review_and_final_returns_persisted_values(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    res_review = client.get(f"/sessions/{session_id}/issues")
    assert res_review.status_code == 200
    body_review = res_review.json()
    assert len(body_review["conflicts"]) >= 1
    assert len(body_review["questions"]) == 5

    for row in graph.get_state(session_id).get("rows", []):
        graph.decide_row(session_id, row["id"], "accepted")
    graph.finalize(session_id)

    res_final = client.get(f"/sessions/{session_id}/issues")
    assert res_final.status_code == 200
    assert res_final.json() == body_review


def test_issues_unknown_session_returns_404(client: TestClient) -> None:
    res = client.get("/sessions/unknown-id/issues")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


# ---------------------------------------------------------------- POST /sessions/{id}/brief
def test_brief_before_analysis_returns_empty_arrays_without_mutating_state(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    before = dict(graph.get_state(session_id))

    res = client.post(f"/sessions/{session_id}/brief")
    assert res.status_code == 200
    assert res.json() == {"rows": [], "do_not_change": []}
    assert dict(graph.get_state(session_id)) == before


def test_brief_at_needs_input_returns_empty_arrays(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_needs_input(session_id)
    before = dict(graph.get_state(session_id))

    res = client.post(f"/sessions/{session_id}/brief")
    assert res.status_code == 200
    assert res.json() == {"rows": [], "do_not_change": []}
    assert dict(graph.get_state(session_id)) == before


def test_brief_in_review_returns_validated_rows_and_do_not_change(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    before = dict(graph.get_state(session_id))

    res = client.post(f"/sessions/{session_id}/brief")
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"rows", "do_not_change"}
    assert len(body["rows"]) == 15
    assert len(body["do_not_change"]) >= 1

    for r in body["rows"]:
        BriefRow(**r)
    for g in body["do_not_change"]:
        DoNotChange(**g)

    assert dict(graph.get_state(session_id)) == before


def test_brief_reflects_review_mutations_and_manual_rows(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    rows = graph.get_state(session_id).get("rows", [])
    edited_id = rows[0]["id"]
    rejected_id = rows[1]["id"]

    graph.decide_row(session_id, edited_id, "edited", "600 g (revised)")
    graph.decide_row(session_id, rejected_id, "rejected")
    manual = graph.add_manual_row(
        session_id,
        {
            "element": "Lot code",
            "current_value": "LOT 001",
            "new_value": "LOT 002",
            "location": "Bottom flap, page 1",
            "reason": "Reviewer addition",
        },
    )

    res = client.post(f"/sessions/{session_id}/brief")
    assert res.status_code == 200
    body = res.json()
    by_id = {r["id"]: r for r in body["rows"]}

    assert by_id[edited_id]["status"] == "edited"
    assert by_id[edited_id]["new_value"] == "600 g (revised)"
    assert by_id[rejected_id]["status"] == "rejected"
    assert manual["id"] in by_id
    assert by_id[manual["id"]]["origin"] == "manual"
    assert any(g["group"] == "Rejected changes" for g in body["do_not_change"])


def test_brief_in_final_state_returns_populated_values(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_final(session_id)
    before = dict(graph.get_state(session_id))

    res = client.post(f"/sessions/{session_id}/brief")
    assert res.status_code == 200
    body = res.json()
    assert len(body["rows"]) == 15
    assert all(r["status"] == "accepted" for r in body["rows"])
    assert len(body["do_not_change"]) >= 1
    assert dict(graph.get_state(session_id)) == before


def test_brief_unknown_session_returns_404(client: TestClient) -> None:
    res = client.post("/sessions/unknown-id/brief")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


# ---------------------------------------------------------------- POST /sessions/{id}/answers
def test_submit_answers_at_needs_input_and_resume(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_needs_input(session_id)

    res = client.post(
        f"/sessions/{session_id}/answers",
        json={"answers": {"Q-SERVING": "40 g", "K3": "Remove the claim"}},
    )
    assert res.status_code == 200
    assert res.json() == {"status": "needs_input"}

    # Endpoint must not resume the graph itself; resuming happens on /analyze.
    assert graph.get_state(session_id).get("status") == "needs_input"

    events = list(graph.stream_events(session_id))
    assert events[0]["stage"] == "ask_user"
    assert events[-1]["stage"] == "rows_ready"
    answers = graph.get_state(session_id).get("answers", {})
    assert answers["Q-SERVING"] == "40 g"
    assert answers["K3"] == "Remove the claim"


def test_submit_empty_answers_continues_with_defaults(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_needs_input(session_id)

    res = client.post(f"/sessions/{session_id}/answers", json={"answers": {}})
    assert res.status_code == 200
    assert res.json() == {"status": "needs_input"}

    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "rows_ready"
    assert len(graph.get_state(session_id).get("answers", {})) == 8


def test_submit_answers_ignores_unknown_keys(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_needs_input(session_id)

    res = client.post(
        f"/sessions/{session_id}/answers",
        json={"answers": {"Q-SERVING": "40 g", "Q-DOES-NOT-EXIST": "ignored"}},
    )
    assert res.status_code == 200
    assert res.json() == {"status": "needs_input"}

    list(graph.stream_events(session_id))
    answers = graph.get_state(session_id).get("answers", {})
    assert answers["Q-SERVING"] == "40 g"
    assert "Q-DOES-NOT-EXIST" not in answers


def test_submit_answers_during_in_review_returns_analyzing_and_reassembles(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    rows = graph.get_state(session_id).get("rows", [])
    graph.decide_row(session_id, rows[0]["id"], "accepted")

    res = client.post(
        f"/sessions/{session_id}/answers",
        json={"answers": {"Q-SERVING": "40 g"}},
    )
    assert res.status_code == 200
    assert res.json() == {"status": "analyzing"}

    # Re-opening /analyze rebuilds the brief and preserves earlier row decisions.
    sse = client.get(f"/sessions/{session_id}/analyze")
    assert sse.status_code == 200
    assert '"stage": "rows_ready"' in sse.text
    state = graph.get_state(session_id)
    assert state.get("answers", {})["Q-SERVING"] == "40 g"
    assert state.get("rows", [])[0]["status"] == "accepted"


def test_submit_answers_before_analysis_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.post(f"/sessions/{session_id}/answers", json={"answers": {"Q-SERVING": "40 g"}})
    assert res.status_code == 400
    assert res.json().get("detail")


def test_submit_answers_after_finalize_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_final(session_id)

    res = client.post(f"/sessions/{session_id}/answers", json={"answers": {"Q-SERVING": "40 g"}})
    assert res.status_code == 400
    assert "final" in res.json()["detail"].lower()


def test_submit_answers_unknown_session_returns_404(client: TestClient) -> None:
    res = client.post("/sessions/unknown-id/answers", json={"answers": {}})
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


def test_submit_answers_invalid_payload_returns_422(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_needs_input(session_id)

    res = client.post(f"/sessions/{session_id}/answers", json={"wrong_field": {}})
    assert res.status_code == 422


# ---------------------------------------------------------------- PATCH /sessions/{id}/rows/{row_id}
def test_decide_row_accept_defer_edit_and_reject(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    rows = graph.get_state(session_id).get("rows", [])
    assert len(rows) >= 4

    # Accept
    r_accept = rows[0]["id"]
    res_accept = client.patch(f"/sessions/{session_id}/rows/{r_accept}", json={"status": "accepted"})
    assert res_accept.status_code == 200
    assert res_accept.json()["id"] == r_accept
    assert res_accept.json()["status"] == "accepted"

    # Defer
    r_defer = rows[1]["id"]
    res_defer = client.patch(f"/sessions/{session_id}/rows/{r_defer}", json={"status": "deferred"})
    assert res_defer.status_code == 200
    assert res_defer.json()["status"] == "deferred"

    # Edit (value trimmed)
    r_edit = rows[2]["id"]
    res_edit = client.patch(
        f"/sessions/{session_id}/rows/{r_edit}",
        json={"status": "edited", "new_value": "  600 g net  "},
    )
    assert res_edit.status_code == 200
    assert res_edit.json()["status"] == "edited"
    assert res_edit.json()["new_value"] == "600 g net"

    # Reject a row with element_ids -> updates Do-Not-Change
    reject_row = next(r for r in rows[3:] if r.get("element_ids"))
    res_reject = client.patch(
        f"/sessions/{session_id}/rows/{reject_row['id']}",
        json={"status": "rejected"},
    )
    assert res_reject.status_code == 200
    assert res_reject.json()["status"] == "rejected"

    brief = client.post(f"/sessions/{session_id}/brief").json()
    rejected_group = next(
        (g for g in brief["do_not_change"] if g["group"] == "Rejected changes"),
        None,
    )
    assert rejected_group is not None
    assert set(reject_row["element_ids"]) <= set(rejected_group["element_ids"])


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "edited"},
        {"status": "edited", "new_value": ""},
        {"status": "edited", "new_value": "   \t  "},
        {"status": "pending"},
        {"status": "not-a-valid-status"},
    ],
    ids=["missing_new_value", "empty_new_value", "whitespace_new_value", "pending_status", "invalid_status"],
)
def test_decide_row_invalid_status_or_edit_returns_400(client: TestClient, payload: dict[str, str]) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    row_id = graph.get_state(session_id).get("rows", [])[0]["id"]

    res = client.patch(f"/sessions/{session_id}/rows/{row_id}", json=payload)
    assert res.status_code == 400
    assert res.json().get("detail")


def test_decide_row_forbids_editing_other_fields(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)
    row_id = graph.get_state(session_id).get("rows", [])[0]["id"]

    res = client.patch(
        f"/sessions/{session_id}/rows/{row_id}",
        json={"status": "accepted", "current_value": "tampered"},
    )
    assert res.status_code == 422


def test_decide_row_unknown_row_returns_404(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    res = client.patch(f"/sessions/{session_id}/rows/R999", json={"status": "accepted"})
    assert res.status_code == 404
    assert res.json() == {"detail": "Row 'R999' not found."}


def test_decide_row_unknown_session_returns_404(client: TestClient) -> None:
    res = client.patch("/sessions/unknown-id/rows/R1", json={"status": "accepted"})
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


def test_decide_row_before_in_review_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res_analyzing = client.patch(f"/sessions/{session_id}/rows/R1", json={"status": "accepted"})
    assert res_analyzing.status_code == 400

    _advance_to_needs_input(session_id)
    res_needs_input = client.patch(f"/sessions/{session_id}/rows/R1", json={"status": "accepted"})
    assert res_needs_input.status_code == 400


def test_decide_row_after_finalize_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_final(session_id)
    row_id = graph.get_state(session_id).get("rows", [])[0]["id"]

    res = client.patch(f"/sessions/{session_id}/rows/{row_id}", json={"status": "rejected"})
    assert res.status_code == 400
    assert "final" in res.json()["detail"].lower()


# ---------------------------------------------------------------- POST /sessions/{id}/rows
_VALID_MANUAL_ROW = {
    "element": "Front-of-pack claim",
    "current_value": "Naturally delicious",
    "new_value": "Made with real berries",
    "location": "Front panel, below product name",
    "reason": "Updated marketing direction",
}


def test_add_manual_row_defaults_and_appears_in_brief(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    res = client.post(
        f"/sessions/{session_id}/rows",
        json={k: f"  {v}  " for k, v in _VALID_MANUAL_ROW.items()},
    )
    assert res.status_code == 200
    created = res.json()
    BriefRow(**created)
    assert created["id"].startswith("R") and created["id"][1:].isdigit()
    assert created["origin"] == "manual"
    assert created["source"] == "Added by reviewer"
    assert created["status"] == "accepted"
    assert created["theme"] == "other"
    assert created["element_ids"] == []
    for k, v in _VALID_MANUAL_ROW.items():
        assert created[k] == v

    brief = client.post(f"/sessions/{session_id}/brief").json()
    assert any(r["id"] == created["id"] and r["element"] == _VALID_MANUAL_ROW["element"] for r in brief["rows"])


def test_add_manual_row_preserves_optional_theme_and_element_ids(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    payload = {**_VALID_MANUAL_ROW, "theme": "claims", "element_ids": ["E001", "E002"]}
    res = client.post(f"/sessions/{session_id}/rows", json=payload)
    assert res.status_code == 200
    created = res.json()
    assert created["theme"] == "claims"
    assert created["element_ids"] == ["E001", "E002"]


@pytest.mark.parametrize("missing_field", ["element", "current_value", "new_value", "location", "reason"])
def test_add_manual_row_missing_required_field_returns_422(client: TestClient, missing_field: str) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    payload = {k: v for k, v in _VALID_MANUAL_ROW.items() if k != missing_field}
    res = client.post(f"/sessions/{session_id}/rows", json=payload)
    assert res.status_code == 422


@pytest.mark.parametrize("blank_field", ["element", "current_value", "new_value", "location", "reason"])
def test_add_manual_row_blank_required_field_returns_400(client: TestClient, blank_field: str) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    payload = {**_VALID_MANUAL_ROW, blank_field: "   \t  "}
    res = client.post(f"/sessions/{session_id}/rows", json=payload)
    assert res.status_code == 400
    assert blank_field in res.json()["detail"]


@pytest.mark.parametrize(
    "override",
    [
        {"id": "R1"},
        {"origin": "requested"},
        {"source": "Forged source"},
        {"status": "pending"},
    ],
    ids=["id", "origin", "source", "status"],
)
def test_add_manual_row_rejects_protected_field_overrides(client: TestClient, override: dict[str, str]) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    res = client.post(f"/sessions/{session_id}/rows", json={**_VALID_MANUAL_ROW, **override})
    assert res.status_code == 422


def test_add_manual_row_before_in_review_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res_analyzing = client.post(f"/sessions/{session_id}/rows", json=_VALID_MANUAL_ROW)
    assert res_analyzing.status_code == 400

    _advance_to_needs_input(session_id)
    res_needs_input = client.post(f"/sessions/{session_id}/rows", json=_VALID_MANUAL_ROW)
    assert res_needs_input.status_code == 400


def test_add_manual_row_after_finalize_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_final(session_id)

    res = client.post(f"/sessions/{session_id}/rows", json=_VALID_MANUAL_ROW)
    assert res.status_code == 400
    assert "final" in res.json()["detail"].lower()


def test_add_manual_row_unknown_session_returns_404(client: TestClient) -> None:
    res = client.post("/sessions/unknown-id/rows", json=_VALID_MANUAL_ROW)
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


# ---------------------------------------------------------------- POST /sessions/{id}/finalize
def test_finalize_from_in_review_succeeds_locks_brief_and_preserves_contents(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    rows = graph.get_state(session_id).get("rows", [])
    for row in rows:
        client.patch(f"/sessions/{session_id}/rows/{row['id']}", json={"status": "accepted"})
    brief_before = client.post(f"/sessions/{session_id}/brief").json()

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 200
    assert res.json() == {"final_version": 1}

    state = graph.get_state(session_id)
    assert state.get("status") == "final"
    assert state.get("final_version") == 1
    assert client.post(f"/sessions/{session_id}/brief").json() == brief_before

    # Subsequent row edits and manual row additions are rejected.
    res_edit = client.patch(f"/sessions/{session_id}/rows/{rows[0]['id']}", json={"status": "rejected"})
    assert res_edit.status_code == 400
    res_manual = client.post(f"/sessions/{session_id}/rows", json=_VALID_MANUAL_ROW)
    assert res_manual.status_code == 400


def test_finalize_with_pending_rows_returns_409_with_pending_ids(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    rows = graph.get_state(session_id).get("rows", [])
    # Accept all but the last two rows.
    for row in rows[:-2]:
        client.patch(f"/sessions/{session_id}/rows/{row['id']}", json={"status": "accepted"})
    expected_pending = [row["id"] for row in rows[-2:]]

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 409
    assert res.json() == {"pending": expected_pending}
    assert graph.get_state(session_id).get("status") == "in_review"


def test_finalize_before_review_and_during_analysis_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    # Analyzing (pre-analysis)
    res_analyzing = client.post(f"/sessions/{session_id}/finalize")
    assert res_analyzing.status_code == 400
    assert res_analyzing.json().get("detail")

    # Paused at needs_input
    _advance_to_needs_input(session_id)
    res_needs_input = client.post(f"/sessions/{session_id}/finalize")
    assert res_needs_input.status_code == 400
    assert res_needs_input.json().get("detail")


def test_finalize_repeated_call_returns_400(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_final(session_id)

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 400
    assert "final" in res.json()["detail"].lower()


def test_finalize_unknown_session_returns_404(client: TestClient) -> None:
    res = client.post("/sessions/unknown-id/finalize")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


def test_finalize_graph_value_error_returns_400(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    def _raise_value_error(_sid: str) -> dict[str, int]:
        raise ValueError("brief cannot be finalized in this state")

    monkeypatch.setattr(graph, "finalize", _raise_value_error)

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 400
    assert res.json() == {"detail": "brief cannot be finalized in this state"}


def test_finalize_unexpected_exception_returns_sanitized_500(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    _advance_to_in_review(session_id)

    def _boom(_sid: str) -> dict[str, int]:
        raise RuntimeError(f"sqlite failure at {config.DATA_DIR}/briefforge.db")

    monkeypatch.setattr(graph, "finalize", _boom)

    res = client.post(f"/sessions/{session_id}/finalize")
    assert res.status_code == 500
    detail = res.json()["detail"]
    assert str(config.DATA_DIR) not in detail
    assert "Traceback" not in detail
