"""
WHAT THIS FILE IS FOR
  Isolated SQLite store (`data/auth.db`) for authenticated Google users. Kept completely separate
  from `db.py` (`data/briefforge.db` + Alembic) so existing session/audit schemas remain untouched.

WHERE IT SITS IN THE WORKFLOW
  routes/google_auth.py -> find_or_create_google_user() / get_user_by_id() -> data/auth.db.

ON THE FRONTEND
  Backs the signed-in user profile returned by POST /api/auth/google and GET /api/auth/me.
"""
from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import config

AUTH_DB_PATH: Path = config.DATA_DIR / "auth.db"
_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    AUTH_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(AUTH_DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_auth_db() -> None:
    """Create the auth_users table in data/auth.db if it does not exist yet."""
    with _lock, _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_users (
                id TEXT PRIMARY KEY,
                google_sub TEXT UNIQUE NOT NULL,
                email TEXT NOT NULL,
                name TEXT NOT NULL,
                picture TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                last_login_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "google_sub": row["google_sub"],
        "email": row["email"],
        "name": row["name"],
        "picture": row["picture"],
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
    }


def find_or_create_google_user(
    google_sub: str,
    email: str,
    name: str,
    picture: str = "",
) -> dict[str, Any]:
    """Return existing user for `google_sub` (updating profile/login time) or insert a new one."""
    init_auth_db()
    now = _now_iso()
    with _lock, _connect() as conn:
        existing = conn.execute(
            "SELECT * FROM auth_users WHERE google_sub = ?",
            (google_sub,),
        ).fetchone()
        if existing is not None:
            conn.execute(
                """
                UPDATE auth_users
                   SET email = ?, name = ?, picture = ?, last_login_at = ?
                 WHERE google_sub = ?
                """,
                (email, name, picture, now, google_sub),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM auth_users WHERE google_sub = ?",
                (google_sub,),
            ).fetchone()
            assert updated is not None
            return _row_to_dict(updated)

        user_id = f"usr_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO auth_users (id, google_sub, email, name, picture, created_at, last_login_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, google_sub, email, name, picture, now, now),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM auth_users WHERE id = ?", (user_id,)).fetchone()
        assert created is not None
        return _row_to_dict(created)


def get_user_by_id(user_id: str) -> dict[str, Any] | None:
    """Look up a user by internal ID; returns None if not found."""
    init_auth_db()
    with _lock, _connect() as conn:
        row = conn.execute("SELECT * FROM auth_users WHERE id = ?", (user_id,)).fetchone()
        return _row_to_dict(row) if row is not None else None
