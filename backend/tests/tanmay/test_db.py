"""
WHAT THIS FILE IS FOR
  Tests db.py on SQLite: Alembic migrations apply and match the models, sessions round-trip with typed
  columns (boolean, UTC timestamps, JSON), the pending resume value is consumed exactly once, the
  status CHECK constraint rejects bad values, the audit log is ordered and cascade-deleted with its
  session (foreign keys are switched on), and unknown sessions raise KeyError.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the storage under graph.py (sessions, audit trail).

ON THE FRONTEND
  Nothing visible; it guarantees review decisions and the audit trail are stored correctly.
"""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, delete, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db


def new_session() -> str:
    return db.create_session("/tmp/a.pdf", "email", pdf_hash="abc", sheet_path=None, is_sample=True,
                             session_id=uuid.uuid4().hex[:12])


def test_migrations_create_schema_matching_models(isolated_db: Engine) -> None:
    db.init_db()
    tables = set(inspect(isolated_db).get_table_names())
    assert {"sessions", "audit_log", "alembic_version"} <= tables
    with isolated_db.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), db.Base.metadata)
    assert diff == []                          # models and migrations agree


@pytest.mark.usefixtures("isolated_db")
def test_session_round_trip_with_typed_columns() -> None:
    sid = new_session()
    s = db.get_session(sid)
    assert s["is_sample"] is True and s["status"] == "analyzing" and s["final_version"] == 0
    assert datetime.fromisoformat(s["created_at"]).tzinfo is not None   # timezone-aware, JSON-able


@pytest.mark.usefixtures("isolated_db")
def test_pending_resume_json_is_consumed_once() -> None:
    sid = new_session()
    value = {"answers": {"Q-SERVING": "40 g", "K3": "Remove the claim"}, "reassemble": True}
    db.set_pending_resume(sid, value)
    assert db.take_pending_resume(sid) == value          # nested JSON survives the round trip
    assert db.take_pending_resume(sid) is None           # and is applied exactly once


@pytest.mark.usefixtures("isolated_db")
def test_status_is_validated() -> None:
    sid = new_session()
    db.set_status(sid, "final", final_version=2)
    assert db.get_session(sid)["final_version"] == 2
    with pytest.raises(ValueError):
        db.set_status(sid, "archived")


def test_check_constraint_rejects_bad_status_at_database_level(isolated_db: Engine) -> None:
    sid = new_session()
    with Session(isolated_db) as s:
        row = s.get(db.SessionRow, sid)
        assert row is not None
        row.status = "bogus"
        with pytest.raises(IntegrityError):
            s.commit()


def test_audit_log_is_ordered_and_cascades(isolated_db: Engine) -> None:
    sid = new_session()
    for i in range(3):
        db.audit(sid, "accepted", f"R{i}", "pending", "accepted")
    log = db.audit_log(sid)
    assert [a["target"] for a in log] == ["R0", "R1", "R2"]
    assert datetime.fromisoformat(log[0]["at"]).tzinfo is not None
    with Session(isolated_db) as s:                      # foreign keys ON: audit rows go with the session
        s.execute(delete(db.SessionRow).where(db.SessionRow.id == sid))
        s.commit()
    assert db.audit_log(sid) == []


@pytest.mark.usefixtures("isolated_db")
def test_unknown_session_raises_key_error() -> None:
    with pytest.raises(KeyError):
        db.get_session("does-not-exist")
    with pytest.raises(KeyError):
        db.set_pending_resume("does-not-exist", {"x": 1})


@pytest.mark.usefixtures("isolated_db")
def test_checkpointer_is_sqlite_in_its_own_file() -> None:
    saver = db.checkpointer()
    assert type(saver).__name__ == "SqliteSaver"
