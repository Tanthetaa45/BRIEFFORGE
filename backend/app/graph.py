"""LangGraph StateGraph: extract -> parse_email -> locate -> ripple -> reconcile -> [ask_user interrupt] ->
assemble -> verify -> [review interrupt] -> END. SQLite checkpointer. Until a stage is merged, its node
loads that stage's key from tests/fixtures/sample_state.json.

Owner: Tanmay. Contract: docs/CONTRACTS.md. Spec: section 4, 10 (M6).
"""
from __future__ import annotations

from typing import TypedDict


class AgentState(TypedDict, total=False):
    session_id: str
    email_text: str
    sentences: list
    elements: list
    sheet: dict | None
    changes: list
    locators: list
    implied: list
    conflicts: list
    questions: list
    answers: dict
    rows: list
    do_not_change: list
    status: str          # analyzing | needs_input | in_review | final


def build_graph():
    raise NotImplementedError


# ---- Session interface used by the API routes (Somya). Keep these signatures stable. ----
from typing import AsyncIterator


async def run_until_interrupt(session_id: str) -> AsyncIterator[dict]:
    """Run (or resume) the graph; yield {"stage": ..., "payload": ...} events (see CONTRACTS §4).
    Stops after emitting needs_input, rows_ready or done."""
    raise NotImplementedError
    yield {}


def submit_answers(session_id: str, answers: dict[str, str]) -> str:
    """Store answers / conflict resolutions; returns the new status."""
    raise NotImplementedError


def decide_row(session_id: str, row_id: str, status: str, new_value: str | None = None) -> dict:
    """Accept / edit / reject / defer one row (audit-logged); returns the updated BriefRow dict."""
    raise NotImplementedError


def add_manual_row(session_id: str, row: dict) -> dict:
    raise NotImplementedError


def finalize(session_id: str) -> dict:
    """Returns {"final_version": n} or raises ValueError(pending_row_ids) while rows are pending."""
    raise NotImplementedError


def get_state(session_id: str) -> dict:
    """Full state, same shape as tests/fixtures/sample_state.json."""
    raise NotImplementedError
