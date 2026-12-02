"""
WHAT THIS FILE IS FOR
  Tests Anirban's session and SSE routes (routes/sessions.py):
    * one-click sample session creation + SSE /analyze stream;
    * /state, /elements, /issues, and /pages/{n}.png rendering;
    * multipart upload POST /sessions (with optional content sheet) and validation;
    * clean 400/404 HTTP error responses for unknown sessions, bad page numbers, and empty inputs.

WHERE IT SITS IN THE WORKFLOW
  pytest -> FastAPI TestClient(app) -> routes/sessions.py -> graph.py / extract.py.

ON THE FRONTEND
  Nothing visible; guarantees Step 1 Upload and Step 2 live SSE progress work over HTTP.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, db
from app.main import app
from app.pipeline import extract


@pytest.fixture(autouse=True)
def isolated_routes(isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate DB, uploaded session files, extraction cache, and offline LLM cache per test."""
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


def _parse_sse(body: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in body.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def test_sample_session_sse_state_elements_issues_and_page_png() -> None:
    client = TestClient(app)

    res = client.post("/sessions/sample")
    assert res.status_code == 200
    sid = res.json()["session_id"]
    assert sid

    with client.stream("GET", f"/sessions/{sid}/analyze") as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        raw = "".join(stream.iter_text())

    evs = _parse_sse(raw)
    assert [e["stage"] for e in evs] == ["extract", "parse_email", "locate", "ripple", "conflicts", "needs_input"]

    state_res = client.get(f"/sessions/{sid}/state")
    assert state_res.status_code == 200
    state = state_res.json()
    assert state["session_id"] == sid
    assert state["status"] == "needs_input"

    elem_res = client.get(f"/sessions/{sid}/elements")
    assert elem_res.status_code == 200
    elem_data = elem_res.json()
    assert len(elem_data["elements"]) > 0
    assert len(elem_data["page_sizes"]) == 1
    assert isinstance(elem_data["warnings"], list)

    issues_res = client.get(f"/sessions/{sid}/issues")
    assert issues_res.status_code == 200
    issues_data = issues_res.json()
    assert len(issues_data["questions"]) > 0
    assert isinstance(issues_data["conflicts"], list)

    page_res = client.get(f"/sessions/{sid}/pages/1.png?dpi=72")
    assert page_res.status_code == 200
    assert page_res.headers["content-type"] == "image/png"
    assert page_res.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_multipart_upload_creates_session_and_persists_files() -> None:
    client = TestClient(app)
    pdf_bytes = (config.SAMPLES_DIR / "artwork.pdf").read_bytes()
    sheet_bytes = (config.SAMPLES_DIR / "content_sheet.xlsx").read_bytes()
    email_text = (config.SAMPLES_DIR / "email.txt").read_text()

    res = client.post(
        "/sessions",
        data={"email": email_text},
        files={
            "artwork": ("artwork.pdf", pdf_bytes, "application/pdf"),
            "sheet": ("content_sheet.xlsx", sheet_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert res.status_code == 200
    sid = res.json()["session_id"]
    state = client.get(f"/sessions/{sid}/state").json()
    assert state["session_id"] == sid
    row = db.get_session(sid)
    assert Path(row["pdf_path"]).exists()
    assert Path(row["sheet_path"]).exists()
    assert client.get(f"/sessions/{sid}/pages/1.png?dpi=72").status_code == 200


def test_upload_validation_and_404_errors() -> None:
    client = TestClient(app)

    empty_email = client.post(
        "/sessions",
        data={"email": "   "},
        files={"artwork": ("artwork.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert empty_email.status_code == 400

    empty_pdf = client.post(
        "/sessions",
        data={"email": "Change 480g to 600g."},
        files={"artwork": ("artwork.pdf", b"", "application/pdf")},
    )
    assert empty_pdf.status_code == 400

    for path in (
        "/sessions/unknown-id/state",
        "/sessions/unknown-id/elements",
        "/sessions/unknown-id/issues",
        "/sessions/unknown-id/pages/1.png",
        "/sessions/unknown-id/analyze",
    ):
        r = client.get(path)
        assert r.status_code == 404
        assert "detail" in r.json()

    sid = client.post("/sessions/sample").json()["session_id"]
    assert client.get(f"/sessions/{sid}/pages/0.png").status_code == 400
    assert client.get(f"/sessions/{sid}/pages/99.png").status_code == 404
