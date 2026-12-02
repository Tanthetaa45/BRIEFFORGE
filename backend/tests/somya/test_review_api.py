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
