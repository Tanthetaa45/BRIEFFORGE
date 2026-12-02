"""
WHAT THIS FILE IS FOR
  The agent: a LangGraph state machine that runs the pipeline stages in order and PAUSES for the
  human twice — once for questions / conflicts, once for row-by-row review — then resumes, even
  after a server restart (state is checkpointed to SQLite after every step). It also exposes the
  session interface the API routes call, so routes never deal with LangGraph directly.

  Stages that a teammate has not merged yet (locator, sheet, reconcile, assemble, verify) raise
  NotImplementedError; for the bundled sample the graph then uses that stage's key from the golden
  fixture, so the whole flow works end to end today. For any other artwork it reports the stage as
  "not available yet" instead of inventing data. The same fallback covers the LLM being down.

WHERE IT SITS IN THE WORKFLOW
  routes/sessions.py, routes/review.py (Anirban)
      -> create_session / create_sample_session / run_until_interrupt / submit_answers /
         decide_row / add_manual_row / finalize / get_state          [this file]
  nodes (each calls ONE pipeline function):
      extract -> parse_email -> locate -> ripple -> reconcile ─┬─> ask_user (PAUSE: questions) ─> ripple ...
                                                               └─> assemble -> verify -> review (PAUSE: rows)
      review ─┬─ finalize ──> finalize -> END
              └─ reassemble (answer changed) ──> ripple -> reconcile -> assemble ...
  db.py stores the session, the pending user input and the audit log; checkpoints hold the state.

ON THE FRONTEND
  Step 2 "Check": each node emits one live progress event (extract, parse_email, locate, ripple,
  conflicts); the stream stops with `needs_input` when the Questions / Conflicts tabs must be answered.
  Step 3 "Review": `rows_ready` opens the brief table; accept / edit / reject call decide_row;
  "Finalize" calls finalize (refused while any row is pending).

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import AsyncIterator, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol, Required, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, interrupt

from . import config, db
from .llm import gateway
from .models import (ArtworkElement, BriefRow, Conflict, EmailChange, ImpliedChange, Locator, RowStatus)
from .pipeline import assemble as assemble_mod
from .pipeline import conflicts as conflicts_mod
from .pipeline import email_parser, locator, ripple, sheet, verify, vision
from .pipeline.extract import extract, pdf_hash

log = logging.getLogger("briefforge.graph")

# State is stored as plain JSON-able dicts (one per models.py object) so LangGraph's SQLite
# checkpointer can save it and the API can return it unchanged.
JSONDict = dict[str, Any]
SessionStatus = Literal["analyzing", "needs_input", "in_review", "final"]
ROW_STATUSES: tuple[str, ...] = ("pending", "accepted", "edited", "rejected", "deferred")


class _Progress(TypedDict, total=False):
    """Fields the nodes fill in as the run progresses (all optional)."""
    page_sizes: list[JSONDict]
    warnings: list[str]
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
    final_version: int
    fallbacks: list[str]             # stages served from the fixture (shown as a banner in the UI)


class AgentState(_Progress, total=False):
    """The shared whiteboard every graph node reads from (spec section 4.1). The session fields are
    set once when the run starts, so every node can rely on them (Required)."""
    session_id: Required[str]
    is_sample: Required[bool]
    pdf_path: Required[str]
    pdf_hash: Required[str]
    sheet_path: Required[str | None]
    email_text: Required[str]


class StateUpdate(_Progress, total=False):
    """What a node RETURNS: only the fields it changed. LangGraph merges it into AgentState."""
    pdf_hash: str


class StageUnavailable(RuntimeError):
    """A stage is not implemented yet (or its AI is down) and there is no fixture to stand in."""


# ---------------------------------------------------------------- fixture stand-in
@lru_cache
def _fixture() -> JSONDict:
    return cast(JSONDict, json.loads(Path(config.FIXTURE_PATH).read_text()))


def _stand_in(state: AgentState, stage: str, keys: list[str], why: str) -> JSONDict:
    """Use the golden fixture for `keys` — only for the bundled sample artwork."""
    if not state.get("is_sample") or state.get("pdf_hash") != _fixture().get("pdf_hash"):
        raise StageUnavailable(f"{stage}: {why}")
    log.warning("%s: %s — using the sample fixture", stage, why)
    out: JSONDict = {k: _fixture()[k] for k in keys}
    out["fallbacks"] = sorted(set(state.get("fallbacks", [])) | {stage})
    return out


def _models(items: list[JSONDict] | None, model: type[Any]) -> list[Any]:
    return [model(**x) for x in items or []]


def _dump(items: list[Any]) -> list[JSONDict]:
    return [x.model_dump() for x in items]


# ---------------------------------------------------------------- nodes
def n_extract(state: AgentState) -> StateUpdate:
    # Live text + geometry first (deterministic), then the vision pass for logos / marks / icons / OCR.
    ex = vision.enrich(extract(state["pdf_path"]), state["pdf_path"])
    out: StateUpdate = {"elements": ex["elements"], "page_sizes": ex["page_sizes"], "warnings": ex["warnings"],
                       "pdf_hash": ex["hash"], "sheet": None, "status": "analyzing"}
    if state.get("sheet_path"):
        try:
            out["sheet"] = sheet.read_sheet(state["sheet_path"] or "")
        except NotImplementedError:
            out["warnings"] = ex["warnings"] + ["Content sheet reading is not available yet; it was ignored."]
    return out


def n_parse_email(state: AgentState) -> StateUpdate:
    try:
        sentences, changes = email_parser.parse_email(state["email_text"])
        return {"sentences": _dump(sentences), "changes": _dump(changes)}
    except (gateway.LLMUnavailable, gateway.LLMBadOutput) as exc:
        return cast(StateUpdate, _stand_in(state, "parse_email", ["sentences", "changes"], f"AI unavailable ({exc})"))


def n_locate(state: AgentState) -> StateUpdate:
    try:
        locs = locator.locate(_models(state.get("changes", []), EmailChange), _models(state.get("elements", []), ArtworkElement))
        return {"locators": _dump(locs)}
    except NotImplementedError:
        return cast(StateUpdate, _stand_in(state, "locate", ["locators"], "locator not merged yet"))


def n_ripple(state: AgentState) -> StateUpdate:
    implied = ripple.ripple(_models(state.get("changes", []), EmailChange), _models(state.get("locators", []), Locator),
                            _models(state.get("elements", []), ArtworkElement), answers=state.get("answers", {}))
    return {"implied": _dump(implied)}


def n_reconcile(state: AgentState) -> StateUpdate:
    try:
        conflicts, questions = conflicts_mod.reconcile(
            _models(state.get("changes", []), EmailChange), _models(state.get("locators", []), Locator),
            _models(state.get("implied", []), ImpliedChange), _models(state.get("elements", []), ArtworkElement),
            state.get("sheet"), state.get("answers", {}))
        return {"conflicts": _dump(conflicts), "questions": _dump(questions)}
    except NotImplementedError:
        try:
            return cast(StateUpdate, _stand_in(state, "reconcile", ["conflicts", "questions"], "reconcile not merged yet"))
        except StageUnavailable:
            return {"conflicts": [], "questions": []}     # no questions is a safe default for other artwork


def _unanswered(state: AgentState) -> list[str]:
    answers = state.get("answers", {})
    ids = [q["id"] for q in state.get("questions", [])] + [k["id"] for k in state.get("conflicts", [])]
    return [i for i in ids if i not in answers]


def route_after_reconcile(state: AgentState) -> str:
    return "ask_user" if _unanswered(state) else "assemble"


def n_ask_user(state: AgentState) -> StateUpdate:
    """PAUSE: show conflicts + questions; resume with {"answers": {...}}. Anything left unanswered
    takes its default (spec: a skipped question never blocks the brief)."""
    db.set_status(state["session_id"], "needs_input")
    reply = cast(JSONDict, interrupt({"stage": "needs_input", "conflicts": state.get("conflicts", []),
                                      "questions": state.get("questions", [])}))
    answers = dict(state.get("answers", {}))
    answers.update({str(k): str(v) for k, v in (reply.get("answers") or {}).items()})
    for q in state.get("questions", []):
        answers.setdefault(q["id"], q["default"])
    for k in state.get("conflicts", []):
        answers.setdefault(k["id"], k["default_option"])
    db.set_status(state["session_id"], "analyzing")
    return {"answers": answers, "status": "analyzing"}


def n_assemble(state: AgentState) -> StateUpdate:
    try:
        rows, dnc = assemble_mod.assemble(
            _models(state.get("changes", []), EmailChange), _models(state.get("locators", []), Locator),
            _models(state.get("implied", []), ImpliedChange), _models(state.get("conflicts"), Conflict),
            state.get("answers", {}), _models(state.get("elements", []), ArtworkElement),
            question_defaults={q["id"]: q["default"] for q in state.get("questions", [])})
        new_rows = _dump(rows)
        out: StateUpdate = {"do_not_change": _dump(dnc)}
    except NotImplementedError:
        out = cast(StateUpdate, _stand_in(state, "assemble", ["rows", "do_not_change"], "assemble not merged yet"))
        new_rows = [dict(r) for r in out.get("rows", [])]
    # Keep the human's earlier decisions when the brief is rebuilt (same row id = same row).
    previous = {r["id"]: r for r in state.get("rows", [])}
    for r in new_rows:
        old = previous.get(r["id"])
        if old and old.get("status") != "pending" and old.get("element") == r.get("element"):
            r["status"], r["new_value"] = old["status"], old["new_value"]
    out["rows"] = new_rows
    return out


def n_verify(state: AgentState) -> StateUpdate:
    try:
        rows = verify.verify(_models(state.get("rows", []), BriefRow), _models(state.get("elements", []), ArtworkElement))
        return {"rows": _dump(rows)}
    except NotImplementedError:
        log.warning("verify not merged yet — rows passed through unchecked")
        return {}


def n_review(state: AgentState) -> StateUpdate:
    """PAUSE: the user accepts / edits / rejects rows (decide_row edits state while paused).
    Resume with {"finalize": true} or {"reassemble": true, "answers": {...}}."""
    db.set_status(state["session_id"], "in_review")
    reply = cast(JSONDict, interrupt({"stage": "rows_ready", "rows": state.get("rows", []),
                                      "do_not_change": state.get("do_not_change", [])}))
    if reply.get("reassemble"):
        answers = {**state.get("answers", {}), **{str(k): str(v) for k, v in (reply.get("answers") or {}).items()}}
        db.set_status(state["session_id"], "analyzing")
        return {"answers": answers, "status": "analyzing"}
    return {"status": "in_review"}


def route_after_review(state: AgentState) -> str:
    return "ripple" if state.get("status") == "analyzing" else "finalize"


def n_finalize(state: AgentState) -> StateUpdate:
    version = int(state.get("final_version", 0)) + 1
    db.set_status(state["session_id"], "final", final_version=version)
    return {"status": "final", "final_version": version}


class Node(Protocol):
    """A graph node. LangGraph requires the parameter to be called `state`."""
    def __call__(self, state: AgentState) -> StateUpdate: ...


NODES: dict[str, Node] = {
    "extract": n_extract, "parse_email": n_parse_email, "locate": n_locate, "ripple": n_ripple,
    "reconcile": n_reconcile, "ask_user": n_ask_user, "assemble": n_assemble, "verify": n_verify,
    "review": n_review, "finalize": n_finalize,
}

Graph = CompiledStateGraph[AgentState, None, AgentState, AgentState]


def build_graph(checkpointer: Any = None) -> Graph:
    """Wire the nodes into the state machine (pass a checkpointer to make pauses durable)."""
    g: StateGraph[AgentState, None, AgentState, AgentState] = StateGraph(AgentState)
    for name, fn in NODES.items():
        g.add_node(name, fn)
    g.add_edge(START, "extract")
    g.add_edge("extract", "parse_email")
    g.add_edge("parse_email", "locate")
    g.add_edge("locate", "ripple")
    g.add_edge("ripple", "reconcile")
    g.add_conditional_edges("reconcile", route_after_reconcile, ["ask_user", "assemble"])
    g.add_edge("ask_user", "ripple")          # answers (e.g. serving size) can change implied rows
    g.add_edge("assemble", "verify")
    g.add_edge("verify", "review")
    g.add_conditional_edges("review", route_after_review, ["ripple", "finalize"])
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


_app_lock = threading.Lock()
_app: Graph | None = None


def app() -> Graph:
    """The process-wide compiled graph with the SQLite checkpointer (built on first use)."""
    global _app
    with _app_lock:
        if _app is None:
            db.init_db()
            _app = build_graph(db.checkpointer())
        return _app


def reset_app() -> None:
    """Forget the compiled graph (tests switch databases; production never needs this)."""
    global _app
    with _app_lock:
        _app = None


def _cfg(session_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": session_id}}


# ---------------------------------------------------------------- session interface (used by routes)
def create_session(pdf_path: str | Path, email_text: str, sheet_path: str | Path | None = None,
                   is_sample: bool = False) -> str:
    """Register a change request. Files must already be on disk (routes save uploads first)."""
    db.init_db()
    return db.create_session(str(pdf_path), email_text, pdf_hash=pdf_hash(Path(pdf_path)),
                             sheet_path=str(sheet_path) if sheet_path else None, is_sample=is_sample)


def create_sample_session() -> str:
    """One-click demo: the bundled Dancing Fish carton, email and content sheet."""
    s = config.SAMPLES_DIR
    return create_session(s / "artwork.pdf", (s / "email.txt").read_text(), s / "content_sheet.xlsx", is_sample=True)


STAGE_EVENTS: dict[str, str] = {"reconcile": "conflicts"}   # node name -> SSE stage name where they differ


def _event_payload(node: str, update: StateUpdate) -> JSONDict:
    if node == "extract":
        return {"elements": len(update.get("elements", [])), "warnings": update.get("warnings", [])}
    keep = {"parse_email": ["sentences", "changes"], "locate": ["locators"], "ripple": ["implied"],
            "reconcile": ["conflicts", "questions"], "assemble": ["rows", "do_not_change"], "verify": ["rows"],
            "ask_user": ["answers"], "finalize": ["final_version"]}.get(node, [])
    out: JSONDict = {k: update.get(k) for k in keep if k in update}
    if update.get("fallbacks"):
        out["fallbacks"] = update.get("fallbacks")
    return out


def _pause_event(value: Any) -> JSONDict:
    v = cast(JSONDict, value)
    return {"stage": v["stage"], "payload": {k: x for k, x in v.items() if k != "stage"}}


def stream_events(session_id: str) -> Iterator[JSONDict]:
    """Run (or resume) the graph until its next pause, yielding {"stage", "payload"} events.
    Synchronous; run_until_interrupt() wraps it for async callers."""
    graph = app()
    cfg = _cfg(session_id)
    session = db.get_session(session_id)
    snap = graph.get_state(cfg)
    resume = db.take_pending_resume(session_id)

    graph_input: AgentState | Command[Any]
    if not snap.values:                                     # first run
        graph_input = {"session_id": session_id, "is_sample": bool(session["is_sample"]),
                       "pdf_path": session["pdf_path"], "pdf_hash": session["pdf_hash"],
                       "sheet_path": session["sheet_path"], "email_text": session["email_text"],
                       "answers": {}, "rows": [], "fallbacks": [], "final_version": 0}
    elif snap.next and resume is not None:                  # paused, and the user has replied
        graph_input = Command(resume=resume)
    elif snap.next:                                         # paused, nothing new: re-send the pause
        for intr in snap.interrupts:
            yield _pause_event(intr.value)
        return
    else:                                                   # already finished
        yield {"stage": "done", "payload": {"status": snap.values.get("status", "final")}}
        return

    try:
        for chunk in graph.stream(graph_input, cfg, stream_mode="updates"):
            for node, update in chunk.items():
                if node == "__interrupt__":
                    yield _pause_event(update[0].value)
                    return
                yield {"stage": STAGE_EVENTS.get(node, node),
                       "payload": _event_payload(node, cast(StateUpdate, update or {}))}
    except StageUnavailable as exc:
        yield {"stage": "error", "payload": {"message": f"This step is not available yet: {exc}"}}
        return
    yield {"stage": "done", "payload": {"status": graph.get_state(cfg).values.get("status", "final")}}


async def run_until_interrupt(session_id: str) -> AsyncIterator[JSONDict]:
    """Async version of stream_events for SSE routes: the graph runs in a worker thread so slow
    LLM calls never block the event loop."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[JSONDict | None] = asyncio.Queue()

    def pump() -> None:
        try:
            for ev in stream_events(session_id):
                loop.call_soon_threadsafe(queue.put_nowait, ev)
        except Exception as exc:  # noqa: BLE001 — surface any crash as a friendly event
            log.exception("graph run failed")
            loop.call_soon_threadsafe(queue.put_nowait, {"stage": "error", "payload": {"message": str(exc)}})
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=pump, daemon=True).start()
    while (ev := await queue.get()) is not None:
        yield ev


def submit_answers(session_id: str, answers: dict[str, str]) -> SessionStatus:
    """Store answers / conflict resolutions; the next /analyze resumes the agent with them.
    During review, a changed answer rebuilds the brief (keeping decisions on unchanged rows)."""
    state = get_state(session_id)
    known = {q["id"] for q in state.get("questions", [])} | {k["id"] for k in state.get("conflicts", [])}
    clean = {k: str(v) for k, v in answers.items() if k in known}
    for k in set(answers) - known:
        log.warning("ignoring answer for unknown id %s", k)
    for k, v in clean.items():
        db.audit(session_id, "answer", k, state.get("answers", {}).get(k), v)
    status = cast(SessionStatus, db.get_session(session_id)["status"])
    if status == "in_review":
        db.set_pending_resume(session_id, {"reassemble": True, "answers": clean})
        return "analyzing"
    db.set_pending_resume(session_id, {"answers": clean})
    return status


def _update_rows(session_id: str, rows: list[JSONDict], dnc: list[JSONDict] | None = None) -> None:
    values: StateUpdate = {"rows": rows}
    if dnc is not None:
        values["do_not_change"] = dnc
    app().update_state(_cfg(session_id), values)


def decide_row(session_id: str, row_id: str, status: RowStatus, new_value: str | None = None) -> JSONDict:
    """Accept / edit / reject / defer one row (audit-logged); returns the updated BriefRow dict.
    A rejected row's elements move into the Do-Not-Change list (spec 6.1)."""
    if status not in ROW_STATUSES or status == "pending":
        raise ValueError(f"status must be one of accepted, edited, rejected, deferred (got {status!r})")
    if status == "edited" and not (new_value or "").strip():
        raise ValueError("an edited row needs a new_value")
    state = get_state(session_id)
    if state.get("status") == "final":
        raise ValueError("the brief is final; it can no longer be changed")
    rows = [dict(r) for r in state.get("rows", [])]
    row = next((r for r in rows if r["id"] == row_id), None)
    if row is None:
        raise KeyError(row_id)
    before = f"{row['status']}: {row['new_value']}"
    row["status"] = status
    if status == "edited":
        row["new_value"] = cast(str, new_value).strip()
    dnc = [dict(g) for g in state.get("do_not_change", [])]
    if status == "rejected" and row["element_ids"]:
        group = next((g for g in dnc if g["group"] == "Rejected changes"), None)
        if group is None:
            group = {"group": "Rejected changes", "element_ids": [], "items": [],
                     "note": "Changes the reviewer rejected: leave these as they are."}
            dnc.append(group)
        group["element_ids"] = list(dict.fromkeys([*group["element_ids"], *row["element_ids"]]))
        group["items"] = [*group["items"], row["element"]]
    _update_rows(session_id, rows, dnc)
    db.audit(session_id, status, row_id, before, f"{row['status']}: {row['new_value']}")
    return row


def add_manual_row(session_id: str, row: JSONDict) -> JSONDict:
    """Add a user-written row (origin "manual"); returns it with its new id."""
    state = get_state(session_id)
    rows = [dict(r) for r in state.get("rows", [])]
    next_id = 1 + max((int(r["id"][1:]) for r in rows if r["id"][1:].isdigit()), default=0)
    new = BriefRow(**{"element_ids": [], "source": "Added by reviewer", "status": "accepted", **row,
                      "id": f"R{next_id}", "origin": "manual"})
    rows.append(new.model_dump())
    _update_rows(session_id, rows)
    db.audit(session_id, "manual_row", new.id, None, f"{new.element}: {new.new_value}")
    return new.model_dump()


def finalize(session_id: str) -> dict[str, int]:
    """Lock the brief. Raises ValueError(pending_row_ids) while any row is still pending."""
    state = get_state(session_id)
    if state.get("status") == "final":
        return {"final_version": int(state.get("final_version", 1))}
    pending = [r["id"] for r in state.get("rows", []) if r["status"] == "pending"]
    if pending or not state.get("rows"):
        raise ValueError(pending)
    db.set_pending_resume(session_id, {"finalize": True})
    for _ in stream_events(session_id):
        pass
    db.audit(session_id, "finalize", session_id, None, None)
    return {"final_version": int(get_state(session_id).get("final_version", 1))}


def get_state(session_id: str) -> AgentState:
    """Full state, same shape as tests/fixtures/sample_state.json (+ status). KeyError if unknown."""
    session = db.get_session(session_id)
    values = cast(AgentState, dict(app().get_state(_cfg(session_id)).values))
    values["session_id"] = session_id
    values["status"] = cast(SessionStatus, session["status"])
    values["final_version"] = int(session["final_version"])
    return values


def get_pdf_path(session_id: str) -> Path:
    """Return the registered artwork PDF path for a session. KeyError if unknown."""
    return Path(db.get_session(session_id)["pdf_path"])


def audit_log(session_id: str) -> list[JSONDict]:
    """Every human decision for this session, oldest first."""
    db.get_session(session_id)
    return db.audit_log(session_id)
