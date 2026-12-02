"""
WHAT THIS FILE IS FOR
  Tests graph.py (the LangGraph agent) and db.py (sessions + audit log) end to end on the sample:
    * the run pauses for questions/conflicts, unanswered ones take their defaults, then pauses for review;
    * a paused session survives a "server restart" (graph rebuilt from the SQLite checkpoint);
    * Finalize is refused while rows are pending; accept / edit / reject / manual rows work; a rejected
      row's elements move to Do-Not-Change; every decision is audit-logged; a final brief is locked;
    * changing an answer during review rebuilds the brief and keeps earlier row decisions;
    * an artwork whose stages are not merged yet (assemble) gets a friendly error instead of invented data;
  * spec acceptance test: an email saying "from 454 g" (pack says 480g) pauses with a blocking
    value_mismatch, end to end through the real parser, locator and reconcile;
    * the async SSE wrapper yields the same events.
  Runs offline (DEMO_OFFLINE=1, empty LLM cache): the parser falls back to the fixture and ripple
  skips AI suggestions, so the test is fast and never touches the network or real databases.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the agent that routes/sessions.py and routes/review.py drive.

ON THE FRONTEND
  Nothing visible; it guarantees Check -> Review -> Finalize behaves as the UI expects.
"""
from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from app import config, graph
from app.llm import gateway


@pytest.fixture(autouse=True)
def isolated(isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Clean SQLite database, empty LLM cache, offline mode."""
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path / "llm")
    (tmp_path / "llm").mkdir()
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    yield


def events(sid: str) -> list[dict[str, Any]]:
    return list(graph.stream_events(sid))


def stages(evs: list[dict[str, Any]]) -> list[str]:
    return [e["stage"] for e in evs]


def to_review(sid: str) -> dict[str, Any]:
    """Run to the questions pause, accept all defaults, run to the review pause."""
    assert stages(events(sid))[-1] == "needs_input"
    graph.submit_answers(sid, {})
    evs = events(sid)
    assert evs[-1]["stage"] == "rows_ready"
    return evs[-1]["payload"]


# ---------------------------------------------------------------- happy path
def test_pauses_for_questions_then_review() -> None:
    sid = graph.create_sample_session()
    evs = events(sid)
    assert stages(evs) == ["extract", "parse_email", "locate", "ripple", "conflicts", "needs_input"]
    assert len(evs[-1]["payload"]["questions"]) == 5
    assert graph.get_state(sid).get("status") == "needs_input"

    graph.submit_answers(sid, {"Q-SERVING": "85 g, round to 'about 7'"})
    evs = events(sid)
    assert stages(evs) == ["ask_user", "ripple", "conflicts", "assemble", "verify", "rows_ready"]
    state = graph.get_state(sid)
    assert state.get("status") == "in_review" and len(state.get("rows", [])) == 15
    assert len(state.get("answers", {})) == 8                            # 1 given + 7 defaults (5 questions + 3 conflicts)
    # locate / reconcile are real now (Shivang); assemble still uses the fixture until it is merged.
    assert "assemble" in set(state.get("fallbacks", [])) and "locate" not in set(state.get("fallbacks", []))


def test_paused_session_survives_restart() -> None:
    sid = graph.create_sample_session()
    events(sid)
    graph.submit_answers(sid, {})
    graph.reset_app()                                            # new process, same SQLite checkpoint
    assert stages(events(sid))[-1] == "rows_ready"


def test_reopening_a_paused_stream_resends_the_pause() -> None:
    sid = graph.create_sample_session()
    events(sid)
    assert stages(events(sid)) == ["needs_input"]                # no answers yet: same pause, no re-run


# ---------------------------------------------------------------- review + finalize
def test_review_decisions_finalize_and_audit() -> None:
    sid = graph.create_sample_session()
    payload = to_review(sid)
    rows = payload["rows"]

    with pytest.raises(ValueError) as pending:
        graph.finalize(sid)
    assert len(pending.value.args[0]) == len(rows)

    graph.decide_row(sid, rows[0]["id"], "edited", "600 g")
    rejected = graph.decide_row(sid, rows[1]["id"], "rejected")
    for r in rows[2:]:
        graph.decide_row(sid, r["id"], "accepted")
    manual = graph.add_manual_row(sid, {"element": "Lot code", "current_value": "-", "new_value": "Check",
                                        "location": "Bottom flap", "reason": "Reviewer note"})
    assert manual["id"] == f"R{len(rows) + 1}" and manual["origin"] == "manual"

    assert graph.finalize(sid) == {"final_version": 1}
    state = graph.get_state(sid)
    assert state.get("status") == "final"
    assert state.get("rows", [])[0]["new_value"] == "600 g"
    rejected_group = next(g for g in state.get("do_not_change", []) if g["group"] == "Rejected changes")
    assert set(rejected["element_ids"]) <= set(rejected_group["element_ids"])

    actions = [a["action"] for a in graph.audit_log(sid)]
    assert actions.count("accepted") == len(rows) - 2
    assert {"edited", "rejected", "manual_row", "finalize"} <= set(actions)

    with pytest.raises(ValueError):
        graph.decide_row(sid, rows[0]["id"], "accepted")         # final brief is locked
    assert stages(events(sid)) == ["done"]


def test_changed_answer_during_review_rebuilds_and_keeps_decisions() -> None:
    sid = graph.create_sample_session()
    rows = to_review(sid)["rows"]
    graph.decide_row(sid, rows[0]["id"], "accepted")
    assert graph.submit_answers(sid, {"Q-SERVING": "40 g"}) == "analyzing"
    evs = events(sid)
    assert stages(evs)[:2] == ["review", "ripple"] and stages(evs)[-1] == "rows_ready"   # review resumes, then rebuilds
    state = graph.get_state(sid)
    assert state.get("answers", {})["Q-SERVING"] == "40 g"
    serving = next(i for i in state.get("implied", []) if i["rule_id"] == "R-WEIGHT-03")
    assert serving["new_value"] == "15 servings per container"   # ripple recomputed with the answer
    assert state.get("rows", [])[0]["status"] == "accepted"              # earlier decision kept


def test_decide_row_validation() -> None:
    sid = graph.create_sample_session()
    rows = to_review(sid)["rows"]
    with pytest.raises(ValueError):
        graph.decide_row(sid, rows[0]["id"], "edited")           # edit without a value
    with pytest.raises(ValueError):
        graph.decide_row(sid, rows[0]["id"], "pending")          # cannot set back to pending
    with pytest.raises(KeyError):
        graph.decide_row(sid, "R999", "accepted")
    with pytest.raises(KeyError):
        graph.get_state("no-such-session")


# ---------------------------------------------------------------- other artwork, async
def test_other_artwork_gets_friendly_error_not_fixture_data(tmp_path: Path) -> None:
    pdf = tmp_path / "other.pdf"
    shutil.copy(config.SAMPLES_DIR / "artwork.pdf", pdf)
    sid = graph.create_session(pdf, (config.SAMPLES_DIR / "email.txt").read_text(), is_sample=False)
    evs = events(sid)
    assert evs[-1]["stage"] == "error"
    assert "not available yet" in evs[-1]["payload"]["message"]


def test_async_wrapper_yields_same_events() -> None:
    sid = graph.create_sample_session()

    async def collect() -> list[str]:
        return [e["stage"] async for e in graph.run_until_interrupt(sid)]
    assert asyncio.run(collect()) == ["extract", "parse_email", "locate", "ripple", "conflicts", "needs_input"]


def test_454g_email_pauses_with_value_mismatch_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec acceptance test: the whole agent, with the real locator and reconcile, on an email whose
    old weight disagrees with the artwork. A fake model stands in for Gemini's parse of that email."""
    email = (config.SAMPLES_DIR / "email.txt").read_text().replace("from 480 g to 600 g", "from 454 g to 600 g")
    reply = {"changes": [{"theme": "weight", "action": "replace", "target_description": "Net weight",
                          "old_value": "454 g", "new_value": "600 g", "source_sentence_ids": ["S1"],
                          "source_quote": "from 454 g to 600 g"}]}

    def fake(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        return json.dumps(reply if "EMAIL (verbatim)" in messages[-1]["content"] else {"proposals": []})
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    gateway.set_client(fake)
    try:
        sid = graph.create_session(config.SAMPLES_DIR / "artwork.pdf", email,
                                   config.SAMPLES_DIR / "content_sheet.xlsx", is_sample=True)
        evs = events(sid)
    finally:
        gateway.set_client(None)
    assert stages(evs)[-1] == "needs_input"
    assert "locate" not in (graph.get_state(sid).get("fallbacks") or [])      # real locator ran
    mismatch = [k for k in evs[-1]["payload"]["conflicts"] if k["kind"] == "value_mismatch"]
    assert len(mismatch) == 1 and mismatch[0]["blocking"]
    assert "454 g" in mismatch[0]["description"] and "480g" in mismatch[0]["description"]
    assert mismatch[0]["default_option"] == "Use artwork value (480g)"
