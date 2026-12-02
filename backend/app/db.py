"""
WHAT THIS FILE IS FOR
  Persistence: SQLAlchemy tables for sessions and the audit log (every answer, accept, edit,
  reject and override with a timestamp), plus the LangGraph SQLite checkpointer so a paused
  session survives a restart. SQLite now; one connection-string change for Postgres later.
  STUB: signatures only; implementation is Tanmay's task 5.

WHERE IT SITS IN THE WORKFLOW
  graph.py -> init_db() at startup; audit() on every human decision
  config.DB_URL -> data/briefforge.db (git-ignored)

ON THE FRONTEND
  Nothing visible directly. It is why the brief can say who changed what and when (audit trail),
  and why refreshing the browser does not lose the review in progress.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

def init_db() -> None:
    raise NotImplementedError


def audit(session_id: str, action: str, target: str, before: str | None, after: str | None) -> None:
    raise NotImplementedError
