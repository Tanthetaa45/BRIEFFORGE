"""
WHAT THIS FILE IS FOR
  Persistence for BriefForge:
    * `sessions`  — one row per change request: uploaded file paths, email text, status
                    (analyzing / needs_input / in_review / final), final version, and the user input
                    waiting to resume the agent (answers or a finalize request).
    * `audit_log` — every human decision with a timestamp: each answer, accept, edit, reject, manual
                    row and finalize. This is what makes the brief traceable ("who changed what, when").
    * the LangGraph checkpointer — the agent's full state after every step, in its own SQLite file,
                    so a session paused for questions or review survives a server restart.
  SQLite now; moving to Postgres is a DB_URL change plus LangGraph's Postgres checkpointer.

WHERE IT SITS IN THE WORKFLOW
  graph.py (session interface) -> create_session / get_session / set_status / set_pending_resume
                               -> audit() on every human decision
                               -> checkpointer() when compiling the LangGraph app
  routes/* never touch this file directly; they go through graph.py.
  Files: data/briefforge.db (sessions + audit) and data/checkpoints.db (agent state), both git-ignored.

ON THE FRONTEND
  Nothing directly visible. It is why refreshing the browser does not lose a review in progress, and
  the audit log can be shown as a "History" list in Step 4 Export ("10:42 accepted R3 …").

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from . import config

# check_same_thread=False: FastAPI serves requests from a thread pool, so the same SQLite
# connection pool is used from several threads (SQLite itself serialises the writes).
engine = create_engine(config.DB_URL, connect_args={"check_same_thread": False})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    """One change request (artwork + email [+ content sheet])."""
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(32), default=_now)
    pdf_path: Mapped[str] = mapped_column(Text)
    pdf_hash: Mapped[str] = mapped_column(String(32), default="")
    sheet_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_text: Mapped[str] = mapped_column(Text)
    is_sample: Mapped[int] = mapped_column(Integer, default=0)      # 1 = the bundled Dancing Fish sample
    status: Mapped[str] = mapped_column(String(16), default="analyzing")
    final_version: Mapped[int] = mapped_column(Integer, default=0)
    # JSON the agent should resume with on the next /analyze call (answers, reassemble, finalize).
    pending_resume: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditRow(Base):
    """One human decision. Append-only."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(32), ForeignKey("sessions.id"), index=True)
    at: Mapped[str] = mapped_column(String(32), default=_now)
    actor: Mapped[str] = mapped_column(String(32), default="user")
    action: Mapped[str] = mapped_column(String(32))          # answer | accepted | edited | rejected | manual_row | finalize ...
    target: Mapped[str] = mapped_column(String(64))          # question / conflict / row id
    before: Mapped[str | None] = mapped_column(Text, nullable=True)
    after: Mapped[str | None] = mapped_column(Text, nullable=True)


def init_db() -> None:
    """Create tables if missing. Safe to call on every start-up."""
    Base.metadata.create_all(engine)


# ---------------------------------------------------------------- sessions
def create_session(pdf_path: str, email_text: str, pdf_hash: str = "", sheet_path: str | None = None,
                   is_sample: bool = False, session_id: str | None = None) -> str:
    sid = session_id or uuid.uuid4().hex[:12]
    with Session(engine) as s:
        s.add(SessionRow(id=sid, pdf_path=pdf_path, pdf_hash=pdf_hash, sheet_path=sheet_path,
                         email_text=email_text, is_sample=int(is_sample)))
        s.commit()
    return sid


def get_session(session_id: str) -> dict[str, Any]:
    """Session as a plain dict. Raises KeyError if it does not exist (routes turn that into 404)."""
    with Session(engine) as s:
        row = s.get(SessionRow, session_id)
        if row is None:
            raise KeyError(session_id)
        return {c.name: getattr(row, c.name) for c in SessionRow.__table__.columns}


def set_status(session_id: str, status: str, final_version: int | None = None) -> None:
    with Session(engine) as s:
        row = s.get(SessionRow, session_id)
        if row is None:
            raise KeyError(session_id)
        row.status = status
        if final_version is not None:
            row.final_version = final_version
        s.commit()


def set_pending_resume(session_id: str, value: dict[str, Any] | None) -> None:
    """Store (or clear) what the agent should resume with on the next run."""
    with Session(engine) as s:
        row = s.get(SessionRow, session_id)
        if row is None:
            raise KeyError(session_id)
        row.pending_resume = json.dumps(value) if value is not None else None
        s.commit()


def take_pending_resume(session_id: str) -> dict[str, Any] | None:
    """Read and clear the pending resume value (so it is applied exactly once)."""
    with Session(engine) as s:
        row = s.get(SessionRow, session_id)
        if row is None:
            raise KeyError(session_id)
        raw = row.pending_resume
        row.pending_resume = None
        s.commit()
    return json.loads(raw) if raw else None


# ---------------------------------------------------------------- audit log
def audit(session_id: str, action: str, target: str, before: str | None, after: str | None,
          actor: str = "user") -> None:
    with Session(engine) as s:
        s.add(AuditRow(session_id=session_id, action=action, target=target, before=before, after=after, actor=actor))
        s.commit()


def audit_log(session_id: str) -> list[dict[str, Any]]:
    """Oldest first, for the History list and for tests."""
    with Session(engine) as s:
        rows = s.scalars(select(AuditRow).where(AuditRow.session_id == session_id).order_by(AuditRow.id)).all()
        return [{c.name: getattr(r, c.name) for c in AuditRow.__table__.columns} for r in rows]


# ---------------------------------------------------------------- LangGraph checkpointer
def checkpointer() -> SqliteSaver:
    """LangGraph's own tables, in a separate file so its schema never clashes with ours."""
    conn = sqlite3.connect(config.CHECKPOINT_DB, check_same_thread=False)
    return SqliteSaver(conn)
