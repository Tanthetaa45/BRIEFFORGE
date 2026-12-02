"""SQLAlchemy: sessions, rows, audit_log tables + LangGraph SQLite checkpointer.

Owner: Tanmay. Contract: docs/CONTRACTS.md. Spec: section 2.1 (Layer 5).
"""
from __future__ import annotations

def init_db() -> None:
    raise NotImplementedError


def audit(session_id: str, action: str, target: str, before: str | None, after: str | None) -> None:
    raise NotImplementedError
