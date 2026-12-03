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
import copy
import json
import logging
import threading
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol, Required, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, interrupt

from . import config, db
from .llm import gateway
from .models import (ArtworkElement, BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator, RowStatus)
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
    final_snapshot: JSONDict | None  # immutable deep-copied snapshot written once on finalization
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
            state.get("sheet"), state.get("answers", {}), state.get("email_text", ""))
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
    existing_snapshot = state.get("final_snapshot")
    if isinstance(existing_snapshot, dict) and state.get("status") == "final":
        # Never overwrite an already-persisted final snapshot.
        version = int(existing_snapshot.get("final_version", state.get("final_version", 1)))
        return {"status": "final", "final_version": version, "final_snapshot": copy.deepcopy(existing_snapshot)}

    version = int(state.get("final_version", 0)) + 1
    snapshot: JSONDict = {
        "final_version": version,
        "finalized_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "rows": copy.deepcopy(state.get("rows", [])),
        "do_not_change": copy.deepcopy(state.get("do_not_change", [])),
    }
    db.set_status(state["session_id"], "final", final_version=version)
    return {"status": "final", "final_version": version, "final_snapshot": snapshot}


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


SESSION_MUTATION_LOCKS_GUARD = threading.Lock()
_session_mutation_locks: dict[str, threading.Lock] = {}
RESERVED_DNC_GROUP = "Rejected changes"


class ConflictError(ValueError):
    """Raised when a mutation violates uniqueness or group-membership constraints (maps to HTTP 409)."""


def _session_lock(session_id: str) -> threading.Lock:
    with SESSION_MUTATION_LOCKS_GUARD:
        lock = _session_mutation_locks.get(session_id)
        if lock is None:
            lock = threading.Lock()
            _session_mutation_locks[session_id] = lock
        return lock


def _dnc_item_label(element: JSONDict) -> str:
    """Derive a concise display label for a Do-Not-Change item strictly from extracted artwork data."""
    text = str(element.get("text") or "").strip()
    if text:
        return text if len(text) <= 80 else text[:79] + "…"
    kind = str(element.get("kind") or "element")
    panel = str(element.get("panel") or "unknown")
    page = element.get("page", 1)
    return f"[{kind}] ({panel}, p.{page})"


def _validate_element_ids(state: AgentState, element_ids: list[str], *, require_non_empty: bool) -> list[str]:
    cleaned = list(dict.fromkeys(eid.strip() for eid in element_ids if eid.strip()))
    if require_non_empty and not cleaned:
        raise ValueError("At least one artwork element ID is required.")
    known_ids = {str(el.get("id")) for el in state.get("elements", []) if el.get("id")}
    unknown = [eid for eid in cleaned if eid not in known_ids]
    if unknown:
        raise ValueError(f"Unknown artwork element ID(s): {', '.join(unknown)}.")
    return cleaned


def _check_dnc_element_conflicts(
    dnc: list[JSONDict],
    element_ids: list[str],
    *,
    exclude_group: str | None = None,
) -> None:
    exclude_lower = exclude_group.lower() if exclude_group else None
    requested = set(element_ids)
    for existing in dnc:
        existing_name = str(existing.get("group") or "")
        if exclude_lower is not None and existing_name.lower() == exclude_lower:
            continue
        overlap = [eid for eid in existing.get("element_ids", []) if eid in requested]
        if overlap:
            raise ConflictError(
                f"Artwork element(s) {', '.join(overlap)} already belong to protected group '{existing_name}'."
            )


def _update_rows(session_id: str, rows: list[JSONDict], dnc: list[JSONDict] | None = None) -> None:
    values: StateUpdate = {"rows": rows}
    if dnc is not None:
        values["do_not_change"] = dnc
    app().update_state(_cfg(session_id), values)


def _update_do_not_change(session_id: str, dnc: list[JSONDict]) -> None:
    app().update_state(_cfg(session_id), {"do_not_change": dnc})


def decide_row(session_id: str, row_id: str, status: RowStatus, new_value: str | None = None) -> JSONDict:
    """Accept / edit / reject / defer one row (audit-logged); returns the updated BriefRow dict.
    A rejected row's elements move into the Do-Not-Change list (spec 6.1)."""
    if status not in ROW_STATUSES or status == "pending":
        raise ValueError(f"status must be one of accepted, edited, rejected, deferred (got {status!r})")
    if status == "edited" and not (new_value or "").strip():
        raise ValueError("an edited row needs a new_value")
    with _session_lock(session_id):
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
            rejected_set = set(row["element_ids"])
            el_by_id = {str(el["id"]): el for el in state.get("elements", []) if el.get("id")}
            for existing in dnc:
                if str(existing.get("group") or "").lower() == RESERVED_DNC_GROUP.lower():
                    continue
                existing_eids = list(existing.get("element_ids", []))
                if any(eid in rejected_set for eid in existing_eids):
                    remaining_eids = [eid for eid in existing_eids if eid not in rejected_set]
                    existing["element_ids"] = remaining_eids
                    existing["items"] = [
                        _dnc_item_label(el_by_id[eid]) for eid in remaining_eids if eid in el_by_id
                    ]
            group = next((g for g in dnc if g["group"] == RESERVED_DNC_GROUP), None)
            if group is None:
                group = {"group": RESERVED_DNC_GROUP, "element_ids": [], "items": [],
                         "note": "Changes the reviewer rejected: leave these as they are."}
                dnc.append(group)
            group["element_ids"] = list(dict.fromkeys([*group["element_ids"], *row["element_ids"]]))
            group["items"] = [*group["items"], row["element"]]
        _update_rows(session_id, rows, dnc)
        db.audit(session_id, status, row_id, before, f"{row['status']}: {row['new_value']}")
        return row


def add_manual_row(session_id: str, row: JSONDict) -> JSONDict:
    """Add a user-written row (origin "manual"); returns it with its new id."""
    with _session_lock(session_id):
        state = get_state(session_id)
        if state.get("status") != "in_review":
            raise ValueError("Manual rows can only be added while the session is in review.")
        raw_eids = list(row.get("element_ids") or [])
        validated_eids = _validate_element_ids(state, raw_eids, require_non_empty=False)
        rows = [dict(r) for r in state.get("rows", [])]
        next_id = 1 + max((int(r["id"][1:]) for r in rows if r["id"][1:].isdigit()), default=0)
        new = BriefRow(**{"source": "Added by reviewer", "status": "accepted", **row,
                          "element_ids": validated_eids, "id": f"R{next_id}", "origin": "manual"})
        rows.append(new.model_dump())
        _update_rows(session_id, rows)
        db.audit(session_id, "manual_row", new.id, None, f"{new.element}: {new.new_value}")
        return new.model_dump()


def add_do_not_change_group(
    session_id: str,
    group_name: str,
    element_ids: list[str],
    note: str = "",
) -> tuple[JSONDict, list[JSONDict]]:
    """Create a custom Do-Not-Change group during in_review; returns (created_group, all_groups)."""
    name = group_name.strip()
    if not name:
        raise ValueError("Group name must not be empty.")
    if name.lower() == RESERVED_DNC_GROUP.lower():
        raise ValueError(f"Group name '{RESERVED_DNC_GROUP}' is reserved for rejected brief rows.")

    with _session_lock(session_id):
        state = get_state(session_id)
        if state.get("status") != "in_review":
            raise ValueError("Do-Not-Change groups can only be modified while the session is in review.")

        validated_eids = _validate_element_ids(state, element_ids, require_non_empty=True)
        dnc = [dict(g) for g in state.get("do_not_change", [])]
        if any(str(g.get("group") or "").lower() == name.lower() for g in dnc):
            raise ConflictError(f"Do-Not-Change group '{name}' already exists.")
        _check_dnc_element_conflicts(dnc, validated_eids)

        el_by_id = {str(el["id"]): el for el in state.get("elements", []) if el.get("id")}
        items = [_dnc_item_label(el_by_id[eid]) for eid in validated_eids]
        created = DoNotChange(
            group=name,
            element_ids=validated_eids,
            items=items,
            note=note.strip(),
        ).model_dump()
        dnc.append(created)
        _update_do_not_change(session_id, dnc)
        db.audit(session_id, "dnc_add", name, None, f"{len(validated_eids)} element(s)")
        return created, dnc


def update_do_not_change_group(
    session_id: str,
    group_name: str,
    *,
    element_ids: list[str] | None = None,
    note: str | None = None,
) -> tuple[JSONDict, list[JSONDict]]:
    """Update a custom Do-Not-Change group's note and/or element_ids during in_review."""
    target = group_name.strip()
    if not target:
        raise ValueError("Group name must not be empty.")
    if target.lower() == RESERVED_DNC_GROUP.lower():
        raise ValueError(f"Group '{RESERVED_DNC_GROUP}' is managed automatically and cannot be modified.")
    if element_ids is None and note is None:
        raise ValueError("Provide at least one of 'element_ids' or 'note' to update.")

    with _session_lock(session_id):
        state = get_state(session_id)
        if state.get("status") != "in_review":
            raise ValueError("Do-Not-Change groups can only be modified while the session is in review.")

        dnc = [dict(g) for g in state.get("do_not_change", [])]
        idx = next(
            (i for i, g in enumerate(dnc) if str(g.get("group") or "").lower() == target.lower()),
            None,
        )
        if idx is None:
            raise KeyError(target)

        existing = dnc[idx]
        canonical_name = str(existing["group"])
        if canonical_name.lower() == RESERVED_DNC_GROUP.lower():
            raise ValueError(f"Group '{RESERVED_DNC_GROUP}' is managed automatically and cannot be modified.")

        el_by_id = {str(el["id"]): el for el in state.get("elements", []) if el.get("id")}
        if element_ids is not None:
            validated_eids = _validate_element_ids(state, element_ids, require_non_empty=True)
            _check_dnc_element_conflicts(dnc, validated_eids, exclude_group=canonical_name)
            next_items = [_dnc_item_label(el_by_id[eid]) for eid in validated_eids]
        else:
            validated_eids = list(existing.get("element_ids", []))
            next_items = list(existing.get("items", []))

        next_note = note.strip() if note is not None else str(existing.get("note") or "")
        updated = DoNotChange(
            group=canonical_name,
            element_ids=validated_eids,
            items=next_items,
            note=next_note,
        ).model_dump()
        dnc[idx] = updated
        _update_do_not_change(session_id, dnc)
        db.audit(session_id, "dnc_update", canonical_name, str(existing.get("element_ids", [])), str(validated_eids))
        return updated, dnc


def delete_do_not_change_group(session_id: str, group_name: str) -> tuple[str, list[JSONDict]]:
    """Remove a non-reserved Do-Not-Change group during in_review; returns (deleted_name, remaining_groups)."""
    target = group_name.strip()
    if not target:
        raise ValueError("Group name must not be empty.")
    if target.lower() == RESERVED_DNC_GROUP.lower():
        raise ValueError(f"Group '{RESERVED_DNC_GROUP}' is managed automatically and cannot be deleted.")

    with _session_lock(session_id):
        state = get_state(session_id)
        if state.get("status") != "in_review":
            raise ValueError("Do-Not-Change groups can only be modified while the session is in review.")

        dnc = [dict(g) for g in state.get("do_not_change", [])]
        idx = next(
            (i for i, g in enumerate(dnc) if str(g.get("group") or "").lower() == target.lower()),
            None,
        )
        if idx is None:
            raise KeyError(target)

        canonical_name = str(dnc[idx]["group"])
        if canonical_name.lower() == RESERVED_DNC_GROUP.lower():
            raise ValueError(f"Group '{RESERVED_DNC_GROUP}' is managed automatically and cannot be deleted.")

        removed = dnc.pop(idx)
        _update_do_not_change(session_id, dnc)
        db.audit(session_id, "dnc_delete", canonical_name, str(removed.get("element_ids", [])), None)
        return canonical_name, dnc


def finalize(session_id: str) -> dict[str, int]:
    """Lock the brief. Raises ValueError(pending_row_ids) while any row is still pending."""
    with _session_lock(session_id):
        state = get_state(session_id)
        if state.get("status") == "final":
            return {"final_version": int(state.get("final_version", 1))}
        if state.get("status") != "in_review":
            raise ValueError("The brief can only be finalized while the session is in review.")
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
    snapshot = values.get("final_snapshot")
    if snapshot is not None:
        values["final_snapshot"] = copy.deepcopy(snapshot)
    return values


def get_pdf_path(session_id: str) -> Path:
    """Return the registered artwork PDF path for a session. KeyError if unknown."""
    return Path(db.get_session(session_id)["pdf_path"])


def audit_log(session_id: str) -> list[JSONDict]:
    """Every human decision for this session, oldest first."""
    db.get_session(session_id)
    return db.audit_log(session_id)
