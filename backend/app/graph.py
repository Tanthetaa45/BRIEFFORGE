"""
WHAT THIS FILE IS FOR
  The agent: a LangGraph state machine that runs the pipeline stages in order and can PAUSE for
  the human twice — once for questions/conflicts, once for row-by-row review — then resume, even
  after a server restart (SQLite checkpointer). Also exposes the session interface the API routes
  call. Until a stage is merged, its node loads that stage's key from tests/fixtures/sample_state.json.
  STUB: AgentState + signatures only; implementation is Tanmay's task 4.

WHERE IT SITS IN THE WORKFLOW
  routes/sessions.py, routes/review.py (Somya) -> run_until_interrupt / submit_answers / decide_row
      / finalize / get_state  [this file]
  nodes: extract -> parse_email -> locate -> ripple -> reconcile -> (ask_user interrupt) -> reconcile...
         -> assemble -> verify -> (review interrupt) -> assemble... -> END
  db.py stores sessions + audit log; each node calls one pipeline/*.py function.

ON THE FRONTEND
  The progress bar and live updates during analysis (each node emits an SSE event), the moment the
  Check step stops to show questions, and the Review step's accept / edit / reject behaviour.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Literal, TypedDict

from .models import RowStatus

# State is stored as plain JSON-able dicts (one per models.py object) so LangGraph's SQLite
# checkpointer can save it and the API can return it unchanged.
JSONDict = dict[str, Any]
SessionStatus = Literal["analyzing", "needs_input", "in_review", "final"]


class AgentState(TypedDict, total=False):
    """The shared whiteboard every graph node reads from and writes to (spec section 4.1)."""
    session_id: str
    email_text: str
    sentences: list[JSONDict]        # Sentence
    elements: list[JSONDict]         # ArtworkElement — the source of truth
    sheet: JSONDict | None           # parsed content sheet, optional
    changes: list[JSONDict]          # EmailChange C1..Cn
    locators: list[JSONDict]         # Locator per change
    implied: list[JSONDict]          # ImpliedChange from rules + LLM
    conflicts: list[JSONDict]        # Conflict
    questions: list[JSONDict]        # Question
    answers: dict[str, str]          # question/conflict id -> chosen value
    rows: list[JSONDict]             # BriefRow
    do_not_change: list[JSONDict]    # DoNotChange
    status: SessionStatus


def build_graph() -> Any:   # returns the compiled LangGraph app (type pinned once implemented)
    raise NotImplementedError


# ---- Session interface used by the API routes (Somya). Keep these signatures stable. ----

async def run_until_interrupt(session_id: str) -> AsyncIterator[JSONDict]:
    """Run (or resume) the graph; yield {"stage": ..., "payload": ...} events (see CONTRACTS §5).
    Stops after emitting needs_input, rows_ready or done."""
    raise NotImplementedError
    yield {}  # unreachable; makes this an async generator so the signature is right for callers


def submit_answers(session_id: str, answers: dict[str, str]) -> SessionStatus:
    """Store answers / conflict resolutions; returns the new status."""
    raise NotImplementedError


def decide_row(session_id: str, row_id: str, status: RowStatus, new_value: str | None = None) -> JSONDict:
    """Accept / edit / reject / defer one row (audit-logged); returns the updated BriefRow dict."""
    raise NotImplementedError


def add_manual_row(session_id: str, row: JSONDict) -> JSONDict:
    """Add a user-written row (origin "manual"); returns it with its new id."""
    raise NotImplementedError


def finalize(session_id: str) -> dict[str, int]:
    """Returns {"final_version": n} or raises ValueError(pending_row_ids) while rows are pending."""
    raise NotImplementedError


def get_state(session_id: str) -> AgentState:
    """Full state, same shape as tests/fixtures/sample_state.json."""
    raise NotImplementedError
