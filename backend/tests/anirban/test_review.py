"""
WHAT THIS FILE IS FOR
  Tests Anirban's human-in-the-loop review routes (routes/review.py):
    * submitting answers & resuming /analyze to rows_ready;
    * POST /brief returning rows and do_not_change;
    * PATCH /rows/{row_id} (accepted, edited, rejected, deferred) + validation (400 / 404);
    * POST /rows adding a manual row;
    * POST /finalize returning 409 {"pending": [...]} while rows are pending, then 200 once done;
    * locked brief after finalize (400 on further edits) and answer-change rebuild during review.

WHERE IT SITS IN THE WORKFLOW
  pytest -> FastAPI TestClient(app) -> routes/sessions.py + routes/review.py -> graph.py.

ON THE FRONTEND
  Nothing visible; guarantees Step 2 Continue and Step 3 Review -> Finalize work end to end.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config
from app.main import app
from app.pipeline import extract


@pytest.fixture(autouse=True)
def isolated_review(isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate DB, uploaded files, extraction cache, and offline LLM cache per test."""
    sessions_dir = tmp_path / "sessions"
    cache_dir = tmp_path / "cache"
    llm_dir = tmp_path / "llm"
    for d in (sessions_dir, cache_dir, llm_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "SESSIONS_DIR", sessions_dir)
    monkeypatch.setattr(config, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(extract, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(config, "LLM_CACHE_DIR", llm_dir)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    yield


def _consume_sse(client: TestClient, session_id: str) -> list[dict[str, Any]]:
    with client.stream("GET", f"/sessions/{session_id}/analyze") as stream:
        assert stream.status_code == 200
        raw = "".join(stream.iter_text())
    events: list[dict[str, Any]] = []
    for block in raw.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def _advance_to_review(client: TestClient) -> tuple[str, list[dict[str, Any]]]:
    sid = client.post("/sessions/sample").json()["session_id"]
    first_events = _consume_sse(client, sid)
    assert first_events[-1]["stage"] == "needs_input"

    ans_res = client.post(
        f"/sessions/{sid}/answers",
        json={"answers": {"Q-SERVING": "85 g, round to 'about 7'"}},
    )
    assert ans_res.status_code == 200

    second_events = _consume_sse(client, sid)
    assert second_events[-1]["stage"] == "rows_ready"

    brief_res = client.post(f"/sessions/{sid}/brief")
    assert brief_res.status_code == 200
    data = brief_res.json()
    assert len(data["rows"]) == 15
    assert len(data["do_not_change"]) > 0
    return sid, data["rows"]


def test_review_decisions_manual_row_and_finalize_flow() -> None:
    client = TestClient(app)
    sid, rows = _advance_to_review(client)

    # Finalize must fail with 409 and list all pending row IDs
    pending_res = client.post(f"/sessions/{sid}/finalize")
    assert pending_res.status_code == 409
    assert pending_res.json()["pending"] == [r["id"] for r in rows]

    # Edit row 0, reject row 1, defer row 2, accept the rest
    edit_res = client.patch(
        f"/sessions/{sid}/rows/{rows[0]['id']}",
        json={"status": "edited", "new_value": "600 g"},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["status"] == "edited"
    assert edit_res.json()["new_value"] == "600 g"

    reject_res = client.patch(
        f"/sessions/{sid}/rows/{rows[1]['id']}",
        json={"status": "rejected"},
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["status"] == "rejected"

    defer_res = client.patch(
        f"/sessions/{sid}/rows/{rows[2]['id']}",
        json={"status": "deferred"},
    )
    assert defer_res.status_code == 200
    assert defer_res.json()["status"] == "deferred"

    for r in rows[3:]:
        acc_res = client.patch(f"/sessions/{sid}/rows/{r['id']}", json={"status": "accepted"})
        assert acc_res.status_code == 200
        assert acc_res.json()["status"] == "accepted"

    # Add a manual row
    manual_res = client.post(
        f"/sessions/{sid}/rows",
        json={
            "element": "Lot code",
            "current_value": "-",
            "new_value": "Check placement",
            "location": "Bottom flap",
            "reason": "Reviewer note",
        },
    )
    assert manual_res.status_code == 200
    manual_row = manual_res.json()
    assert manual_row["origin"] == "manual"
    assert manual_row["status"] == "accepted"

    # Finalize succeeds now that zero rows are pending
    fin_res = client.post(f"/sessions/{sid}/finalize")
    assert fin_res.status_code == 200
    assert fin_res.json() == {"final_version": 1}

    # Rejected row's elements moved into Do-Not-Change
    brief_after = client.post(f"/sessions/{sid}/brief").json()
    rejected_group = next(
        g for g in brief_after["do_not_change"] if g["group"] == "Rejected changes"
    )
    assert set(rows[1]["element_ids"]) <= set(rejected_group["element_ids"])

    # Further edits are blocked with 400 once final
    locked_res = client.patch(
        f"/sessions/{sid}/rows/{rows[0]['id']}",
        json={"status": "accepted"},
    )
    assert locked_res.status_code == 400


def test_changed_answer_during_review_rebuilds_brief() -> None:
    client = TestClient(app)
    sid, rows = _advance_to_review(client)

    assert client.patch(
        f"/sessions/{sid}/rows/{rows[0]['id']}",
        json={"status": "accepted"},
    ).status_code == 200

    ans_res = client.post(
        f"/sessions/{sid}/answers",
        json={"answers": {"Q-SERVING": "40 g"}},
    )
    assert ans_res.status_code == 200
    assert ans_res.json() == {"status": "analyzing"}

    rebuilt_events = _consume_sse(client, sid)
    assert rebuilt_events[0]["stage"] == "review"
    assert rebuilt_events[-1]["stage"] == "rows_ready"

    state = client.get(f"/sessions/{sid}/state").json()
    assert state["rows"][0]["status"] == "accepted"
    assert state["answers"]["Q-SERVING"] == "40 g"


def test_review_error_mapping() -> None:
    client = TestClient(app)
    sid, rows = _advance_to_review(client)

    # 404 on unknown session or row
    assert client.post("/sessions/missing/answers", json={"answers": {}}).status_code == 404
    assert client.post("/sessions/missing/brief").status_code == 404
    assert client.patch("/sessions/missing/rows/R1", json={"status": "accepted"}).status_code == 404
    assert client.patch(f"/sessions/{sid}/rows/R999", json={"status": "accepted"}).status_code == 404
    assert client.post(
        "/sessions/missing/rows",
        json={"element": "X", "current_value": "a", "new_value": "b", "location": "Front", "reason": "Why"},
    ).status_code == 404
    assert client.post("/sessions/missing/finalize").status_code == 404

    # 400 on invalid row decision
    assert client.patch(f"/sessions/{sid}/rows/{rows[0]['id']}", json={"status": "edited"}).status_code == 400
    assert client.patch(f"/sessions/{sid}/rows/{rows[0]['id']}", json={"status": "pending"}).status_code == 400

    # 400 when finalizing a fresh session before any rows exist
    fresh_sid = client.post("/sessions/sample").json()["session_id"]
    assert client.post(f"/sessions/{fresh_sid}/finalize").status_code == 400
