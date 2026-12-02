"""
WHAT THIS FILE IS FOR
  Shared pytest fixtures. `isolated_db` gives a test its own clean SQLite database (sessions + audit
  log) and checkpoint file in the test's tmp folder, migrated with Alembic exactly as in production,
  and a freshly compiled agent pointed at them. The vision cache (data/cache/<pdf>/vision.json) is also
  redirected to the tmp folder, so a fake model in a test can never poison the real cache.
  Tests never touch data/briefforge.db or data/cache.

WHERE IT SITS IN THE WORKFLOW
  pytest loads this automatically for every test under backend/tests/. Anyone's test that touches
  sessions, the agent or the routes requests `isolated_db` (see tests/tanmay/test_graph.py, test_db.py).

ON THE FRONTEND
  Nothing.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app import config, db, graph


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """A clean SQLite database + checkpoint file for this test, and a fresh compiled agent."""
    engine = db.make_engine(f"sqlite:///{tmp_path / 'briefforge.db'}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(config, "CHECKPOINT_DB", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")          # vision results per PDF
    graph.reset_app()
    yield engine
    graph.reset_app()
    engine.dispose()
