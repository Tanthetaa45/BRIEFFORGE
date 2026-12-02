"""
WHAT THIS FILE IS FOR
  Persistence for BriefForge, on SQLite (no server, no setup):
    * `sessions`  — one row per change request: uploaded file paths, email text, status
                    (analyzing / needs_input / in_review / final, enforced by a CHECK constraint),
                    final version, and the user input waiting to resume the agent (JSON).
    * `audit_log` — every human decision with a UTC timestamp: each answer, accept, edit, reject,
                    manual row and finalize. Append-only; deleted with its session (foreign keys ON).
                    This is what makes the brief traceable.
    * agent checkpoints — LangGraph's full state after every step (SqliteSaver, separate file), so a
                    session paused for questions or review survives a server restart.
  The schema is owned by Alembic migrations (backend/migrations); init_db() upgrades to the latest.
  Everything goes through SQLAlchemy, so moving to another database later is a DB_URL change.

WHERE IT SITS IN THE WORKFLOW
  data/briefforge.db   <- sessions + audit_log   (DB_URL; default sqlite:///data/briefforge.db)
  data/checkpoints.db  <- agent checkpoints      (config.CHECKPOINT_DB)
  graph.py (session interface) -> create_session / get_session / set_status / set_pending_resume /
                                  take_pending_resume / audit / audit_log
                               -> checkpointer() when compiling the LangGraph app
  routes/* never touch this file directly; they go through graph.py.

ON THE FRONTEND
  Nothing directly visible. It is why refreshing the browser does not lose a review in progress, and
  the audit log can be shown as a "History" list in Step 4 Export ("10:42 accepted R3 …").

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config as AlembicConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Engine, ForeignKey, Index, Integer, String, Text,
                        create_engine, event, select)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from . import config

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
SESSION_STATUSES = ("analyzing", "needs_input", "in_review", "final")


def make_engine(url: str) -> Engine:
    """SQLite engine. check_same_thread=False because FastAPI serves requests from a thread pool;
    foreign keys are switched on per connection (SQLite ignores them by default), so deleting a
    session also deletes its audit entries."""
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return engine


engine = make_engine(config.DB_URL)


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    """One change request (artwork + email [+ content sheet])."""
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(f"status IN {SESSION_STATUSES}", name="ck_sessions_status"),
        CheckConstraint("final_version >= 0", name="ck_sessions_final_version"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    pdf_path: Mapped[str] = mapped_column(Text)
    pdf_hash: Mapped[str] = mapped_column(String(32), default="")
    sheet_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_text: Mapped[str] = mapped_column(Text)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)    # the bundled Dancing Fish sample
    status: Mapped[str] = mapped_column(String(16), default="analyzing")
    final_version: Mapped[int] = mapped_column(Integer, default=0)
    # What the agent should resume with on the next /analyze call (answers, reassemble, finalize).
    pending_resume: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class AuditRow(Base):
    """One human decision. Append-only; read back in id order."""
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_session_id_id", "session_id", "id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(32), ForeignKey("sessions.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    actor: Mapped[str] = mapped_column(String(32), default="user")
    action: Mapped[str] = mapped_column(String(32))          # answer | accepted | edited | rejected | manual_row | finalize
    target: Mapped[str] = mapped_column(String(64))          # question / conflict / row / session id
    before: Mapped[str | None] = mapped_column(Text, nullable=True)
    after: Mapped[str | None] = mapped_column(Text, nullable=True)


# ---------------------------------------------------------------- schema (Alembic)
_migrated: set[str] = set()
_migrate_lock = threading.Lock()


def alembic_config() -> AlembicConfig:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return cfg


def init_db() -> None:
    """Upgrade the schema to the latest migration (once per process per database file)."""
    key = str(engine.url)
    with _migrate_lock:
        if key in _migrated:
            return
        cfg = alembic_config()
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn       # migrations/env.py runs on this exact connection
            command.upgrade(cfg, "head")
        _migrated.add(key)


def _iso(value: Any) -> Any:
    """Timestamps leave this module as ISO-8601 strings with an explicit UTC offset.
    (We always store UTC; SQLite drops the tzinfo on read, so it is put back here.)"""
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _as_dict(row: Base) -> dict[str, Any]:
    return {c.name: _iso(getattr(row, c.name)) for c in row.__table__.columns}


# ---------------------------------------------------------------- sessions
def create_session(pdf_path: str, email_text: str, pdf_hash: str = "", sheet_path: str | None = None,
                   is_sample: bool = False, session_id: str | None = None) -> str:
    init_db()
    sid = session_id or uuid.uuid4().hex[:12]
    with Session(engine) as s:
        s.add(SessionRow(id=sid, pdf_path=pdf_path, pdf_hash=pdf_hash, sheet_path=sheet_path,
                         email_text=email_text, is_sample=is_sample))
        s.commit()
    return sid


def _get(s: Session, session_id: str) -> SessionRow:
    row = s.get(SessionRow, session_id)
    if row is None:
        raise KeyError(session_id)
    return row


def get_session(session_id: str) -> dict[str, Any]:
    """Session as a plain JSON-able dict. Raises KeyError if it does not exist (routes -> 404)."""
    init_db()
    with Session(engine) as s:
        return _as_dict(_get(s, session_id))


def set_status(session_id: str, status: str, final_version: int | None = None) -> None:
    if status not in SESSION_STATUSES:
        raise ValueError(f"unknown status {status!r}")
    with Session(engine) as s:
        row = _get(s, session_id)
        row.status = status
        if final_version is not None:
            row.final_version = final_version
        s.commit()


def set_pending_resume(session_id: str, value: dict[str, Any] | None) -> None:
    """Store (or clear) what the agent should resume with on the next run."""
    with Session(engine) as s:
        _get(s, session_id).pending_resume = value
        s.commit()


def take_pending_resume(session_id: str) -> dict[str, Any] | None:
    """Read and clear the pending resume value in one transaction (applied exactly once)."""
    with Session(engine) as s:
        row = _get(s, session_id)
        value = row.pending_resume
        row.pending_resume = None
        s.commit()
    return value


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
        return [_as_dict(r) for r in rows]


# ---------------------------------------------------------------- LangGraph checkpointer
def checkpointer() -> SqliteSaver:
    """LangGraph's own tables, in a separate SQLite file so its schema never clashes with ours."""
    return SqliteSaver(sqlite3.connect(config.CHECKPOINT_DB, check_same_thread=False))
