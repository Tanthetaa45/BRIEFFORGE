"""
WHAT THIS FILE IS FOR
  Alembic's entry point: tells Alembic which database to migrate and which tables the models
  define (app.db.Base.metadata), so `alembic upgrade head` and autogenerate work.

WHERE IT SITS IN THE WORKFLOW
  app.db.init_db()  -> command.upgrade(cfg, "head") with cfg.attributes["connection"] set  -> this file
  make db-migrate   -> alembic -c backend/alembic.ini upgrade head (no connection passed: uses config.DB_URL)
  make db-revision m="add x" -> alembic revision --autogenerate (compares models with data/briefforge.db)
  Migrations live in backend/migrations/versions/.

ON THE FRONTEND
  Nothing.

Owner: Tanmay.
"""
from __future__ import annotations

from alembic import context
from sqlalchemy import Connection

from app import config, db

target_metadata = db.Base.metadata


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      render_as_batch=True,      # SQLite can't ALTER columns in place: Alembic rebuilds the table
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it."""
    context.configure(url=config.DB_URL, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:                 # called from app.db.init_db()
        _run(connection)
        return
    with db.make_engine(config.DB_URL).connect() as conn:   # called from the alembic CLI
        _run(conn)
        conn.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
