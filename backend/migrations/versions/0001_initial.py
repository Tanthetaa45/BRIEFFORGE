"""Initial schema: sessions + audit_log

Revision ID: 0001
Revises:
Create Date: 2026-12-02

WHAT THIS FILE IS FOR
  Creates BriefForge's two tables: `sessions` (one row per change request, with status checks and the
  JSON pending-resume value) and `audit_log` (append-only human decisions, cascade-deleted with
  their session). LangGraph's checkpoint tables are NOT here: they live in data/checkpoints.db.
WHERE IT SITS IN THE WORKFLOW
  First migration; applied by app.db.init_db() on start-up or by `make db-migrate`.
ON THE FRONTEND
  Nothing visible.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pdf_path", sa.Text(), nullable=False),
        sa.Column("pdf_hash", sa.String(32), nullable=False),
        sa.Column("sheet_path", sa.Text(), nullable=True),
        sa.Column("email_text", sa.Text(), nullable=False),
        sa.Column("is_sample", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("final_version", sa.Integer(), nullable=False),
        sa.Column("pending_resume", sa.JSON(), nullable=True),
        sa.CheckConstraint("status IN ('analyzing', 'needs_input', 'in_review', 'final')", name="ck_sessions_status"),
        sa.CheckConstraint("final_version >= 0", name="ck_sessions_final_version"),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(32), sa.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(32), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("target", sa.String(64), nullable=False),
        sa.Column("before", sa.Text(), nullable=True),
        sa.Column("after", sa.Text(), nullable=True),
    )
    op.create_index("ix_audit_log_session_id_id", "audit_log", ["session_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_session_id_id", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("sessions")
