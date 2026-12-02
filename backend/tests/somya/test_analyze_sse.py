"""
WHAT THIS FILE IS FOR
  HTTP/SSE tests for GET /sessions/{session_id}/analyze in backend/app/routes/sessions.py:
  validates SSE wire framing, headers, offline sample & uploaded flows, pause/resume/done
  reconnects, error sanitization, keep-alive comments, per-session lock serialization,
  cross-session concurrency, and cancellation cleanup.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> TestClient / async _event_stream -> routes/sessions.py -> graph.py.

ON THE FRONTEND
  Guards the EventSource stream that drives Step 2 ("Check") live progress and interrupts.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, graph
from app.llm import gateway
from app.main import app
from app.pipeline import extract as extract_mod
from app.routes import sessions as sessions_mod


@pytest.fixture
def isolated_env(
    isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Path]:
    """Clean SQLite DB, upload dir, extraction cache, and empty offline LLM cache."""
    _ = isolated_db
    sessions_dir = tmp_path / "sessions"
    cache_dir = tmp_path / "cache"
    llm_dir = tmp_path / "llm"
    for d in (sessions_dir, cache_dir, llm_dir):
        d.mkdir()
    monkeypatch.setattr(config, "SESSIONS_DIR", sessions_dir)
    monkeypatch.setattr(config, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(extract_mod, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(config, "LLM_CACHE_DIR", llm_dir)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    return {"sessions": sessions_dir, "cache": cache_dir, "llm": llm_dir}


@pytest.fixture
def client(isolated_env: dict[str, Path]) -> TestClient:
    _ = isolated_env
    return TestClient(app)


def _parse_sse(raw_text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse raw SSE text into (data_events, comment_frames), asserting valid framing."""
    events: list[dict[str, Any]] = []
    comments: list[str] = []
    assert raw_text.endswith("\n\n"), f"SSE stream must end with blank line: {raw_text!r}"
    for chunk in raw_text.split("\n\n"):
        if not chunk:
            continue
        assert not chunk.startswith("event:"), f"Unexpected 'event:' line in SSE frame: {chunk!r}"
        if chunk.startswith(":"):
            comments.append(chunk)
        else:
            assert chunk.startswith("data: "), f"Invalid SSE frame: {chunk!r}"
            parsed = json.loads(chunk[len("data: "):])
            assert "stage" in parsed and "payload" in parsed
            events.append(parsed)
    return events, comments


def _sample_pdf_bytes() -> bytes:
    return (config.SAMPLES_DIR / "artwork.pdf").read_bytes()


def test_sample_session_sse_stream_headers_framing_and_order(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/analyze")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["cache-control"] == "no-cache"
    assert res.headers["connection"] == "keep-alive"
    assert res.headers["x-accel-buffering"] == "no"

    events, _ = _parse_sse(res.text)
    stages = [e["stage"] for e in events]
    assert stages == ["extract", "parse_email", "locate", "ripple", "conflicts", "needs_input"]
    assert len(events[-1]["payload"]["questions"]) == 5
    assert sessions_mod._analyze_locks._locks == {}


def test_uploaded_session_sse_stream_with_fake_llm(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    email_text = "Hi team, we are moving Berry Crunch from 480 g to 600 g."
    reply = {
        "changes": [
            {
                "theme": "weight",
                "action": "replace",
                "target_description": "Net weight",
                "old_value": "480 g",
                "new_value": "600 g",
                "source_sentence_ids": ["S1"],
                "source_quote": "from 480 g to 600 g",
            }
        ]
    }

    def fake_llm(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        _ = model, temperature
        return json.dumps(reply if "EMAIL (verbatim)" in messages[-1]["content"] else {"proposals": []})

    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    gateway.set_client(fake_llm)
    try:
        session_id = client.post(
            "/sessions",
            files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
            data={"email": email_text},
        ).json()["session_id"]

        res = client.get(f"/sessions/{session_id}/analyze")
        assert res.status_code == 200
        events, _ = _parse_sse(res.text)
        stages = [e["stage"] for e in events]
        assert stages == ["extract", "parse_email", "locate", "ripple", "conflicts", "needs_input"]
        assert events[1]["payload"]["changes"][0]["new_value"] == "600 g"
    finally:
        gateway.set_client(None)


def test_analyze_unknown_session_returns_404_json(client: TestClient) -> None:
    res = client.get("/sessions/nonexistent-id/analyze")
    assert res.status_code == 404
    assert res.headers["content-type"].startswith("application/json")
    assert res.json() == {"detail": "Session 'nonexistent-id' not found."}


def test_reconnect_while_paused_resume_and_completed_done(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    # First run pauses at needs_input.
    res1 = client.get(f"/sessions/{session_id}/analyze")
    events1, _ = _parse_sse(res1.text)
    assert events1[-1]["stage"] == "needs_input"

    # Reconnecting without submitting answers re-emits only needs_input.
    res2 = client.get(f"/sessions/{session_id}/analyze")
    events2, _ = _parse_sse(res2.text)
    assert [e["stage"] for e in events2] == ["needs_input"]

    # Submitting answers resumes from checkpoint to rows_ready.
    graph.submit_answers(session_id, {})
    res3 = client.get(f"/sessions/{session_id}/analyze")
    events3, _ = _parse_sse(res3.text)
    stages3 = [e["stage"] for e in events3]
    assert stages3[0] == "ask_user"
    assert stages3[-1] == "rows_ready"
    rows = events3[-1]["payload"]["rows"]
    assert len(rows) > 0

    # Accept all rows, finalize, then reconnect -> emits done.
    for row in rows:
        graph.decide_row(session_id, row["id"], "accepted")
    graph.finalize(session_id)

    res4 = client.get(f"/sessions/{session_id}/analyze")
    events4, _ = _parse_sse(res4.text)
    assert [e["stage"] for e in events4] == ["done"]
    assert events4[0]["payload"]["status"] == "final"


def test_pipeline_failure_emits_terminal_error_without_path_or_traceback(
    client: TestClient, isolated_env: dict[str, Path]
) -> None:
    # Uploaded non-sample session with DEMO_OFFLINE=True and empty LLM cache hits StageUnavailable.
    session_id = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change 480 g to 600 g."},
    ).json()["session_id"]

    res = client.get(f"/sessions/{session_id}/analyze")
    assert res.status_code == 200
    events, _ = _parse_sse(res.text)
    assert events[-1]["stage"] == "error"
    msg = events[-1]["payload"]["message"]
    assert isinstance(msg, str) and msg
    assert str(isolated_env["sessions"]) not in msg
    assert "Traceback" not in msg


def test_error_event_sanitizes_internal_paths(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    async def leaky_stream(_sid: str) -> AsyncIterator[dict[str, Any]]:
        yield {
            "stage": "error",
            "payload": {"message": f"OSError at {config.SESSIONS_DIR}/secret.pdf\nTraceback (most recent call last)"},
        }

    monkeypatch.setattr(graph, "run_until_interrupt", leaky_stream)

    res = client.get(f"/sessions/{session_id}/analyze")
    assert res.status_code == 200
    events, _ = _parse_sse(res.text)
    assert len(events) == 1 and events[0]["stage"] == "error"
    msg = events[0]["payload"]["message"]
    assert str(config.SESSIONS_DIR) not in msg
    assert "Traceback" not in msg


def test_keepalive_emits_sse_comments_without_blocking_events(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    monkeypatch.setattr(sessions_mod, "SSE_KEEPALIVE_SECONDS", 0.02)

    async def slow_stream(_sid: str) -> AsyncIterator[dict[str, Any]]:
        await asyncio.sleep(0.06)
        yield {"stage": "extract", "payload": {"elements": 1, "warnings": []}}
        yield {"stage": "done", "payload": {"status": "final"}}

    monkeypatch.setattr(graph, "run_until_interrupt", slow_stream)

    res = client.get(f"/sessions/{session_id}/analyze")
    assert res.status_code == 200
    events, comments = _parse_sse(res.text)
    assert len(comments) >= 1
    assert all(c == ": keep-alive" for c in comments)
    assert [e["stage"] for e in events] == ["extract", "done"]


def test_concurrent_same_session_serializes_and_cleans_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    active = 0
    max_active = 0
    calls = 0

    async def controlled_stream(_sid: str) -> AsyncIterator[dict[str, Any]]:
        nonlocal active, max_active, calls
        calls += 1
        active += 1
        max_active = max(max_active, active)
        try:
            if calls == 1:
                await asyncio.sleep(0.05)
                yield {"stage": "extract", "payload": {"elements": 1, "warnings": []}}
                yield {"stage": "needs_input", "payload": {"conflicts": [], "questions": []}}
            else:
                yield {"stage": "needs_input", "payload": {"conflicts": [], "questions": []}}
        finally:
            active -= 1

    monkeypatch.setattr(graph, "run_until_interrupt", controlled_stream)

    async def run_both() -> tuple[list[str], list[str]]:
        async def collect() -> list[str]:
            return [chunk async for chunk in sessions_mod._event_stream("same-session")]

        t1 = asyncio.create_task(collect())
        t2 = asyncio.create_task(collect())
        return await asyncio.gather(t1, t2)

    out1, out2 = asyncio.run(run_both())
    assert max_active == 1, "Same-session streams must never overlap"
    ev1, _ = _parse_sse("".join(out1))
    ev2, _ = _parse_sse("".join(out2))
    assert [e["stage"] for e in ev1] == ["extract", "needs_input"]
    assert [e["stage"] for e in ev2] == ["needs_input"]
    assert sessions_mod._analyze_locks._locks == {}
    assert sessions_mod._analyze_locks._refs == {}


def test_different_sessions_stream_concurrently(monkeypatch: pytest.MonkeyPatch) -> None:
    started: set[str] = set()
    both_started = asyncio.Event()

    async def barrier_stream(sid: str) -> AsyncIterator[dict[str, Any]]:
        started.add(sid)
        if len(started) == 2:
            both_started.set()
        await asyncio.wait_for(both_started.wait(), timeout=1.0)
        yield {"stage": "done", "payload": {"status": "final"}}

    monkeypatch.setattr(graph, "run_until_interrupt", barrier_stream)

    async def run_parallel() -> tuple[list[str], list[str]]:
        async def collect(sid: str) -> list[str]:
            return [chunk async for chunk in sessions_mod._event_stream(sid)]

        return await asyncio.gather(collect("sess-a"), collect("sess-b"))

    out_a, out_b = asyncio.run(run_parallel())
    assert both_started.is_set()
    assert _parse_sse("".join(out_a))[0][0]["stage"] == "done"
    assert _parse_sse("".join(out_b))[0][0]["stage"] == "done"
    assert sessions_mod._analyze_locks._locks == {}


def test_cancellation_releases_lock_and_cleans_up_pending_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = asyncio.Event()
    closed = asyncio.Event()

    async def hanging_stream(_sid: str) -> AsyncIterator[dict[str, Any]]:
        entered.set()
        try:
            await asyncio.sleep(10)
            yield {"stage": "done", "payload": {"status": "final"}}
        finally:
            closed.set()

    monkeypatch.setattr(graph, "run_until_interrupt", hanging_stream)

    async def run_and_cancel() -> int:
        async def consume() -> None:
            async for _ in sessions_mod._event_stream("cancel-sess"):
                pass

        task = asyncio.create_task(consume())
        await asyncio.wait_for(entered.wait(), timeout=1.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(closed.wait(), timeout=1.0)
        # Allow any cancelled child tasks to finish unwinding.
        await asyncio.sleep(0)
        current = asyncio.current_task()
        return len([t for t in asyncio.all_tasks() if t is not current and not t.done()])

    lingering_tasks = asyncio.run(run_and_cancel())
    assert lingering_tasks == 0
    assert sessions_mod._analyze_locks._locks == {}
    assert sessions_mod._analyze_locks._refs == {}
