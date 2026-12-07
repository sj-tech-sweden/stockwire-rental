"""add packing sessions, packing scan idempotency records and paired displays

Revision ID: 0113
Revises: 0112
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0113"
down_revision = "0112"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "packing_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_packing_sessions_job_id", "packing_sessions", ["job_id"])
    op.create_index("ix_packing_sessions_status", "packing_sessions", ["status"])

    op.create_table(
        "packing_scans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scan_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("packing_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("scan_code", sa.String(length=255), nullable=False),
        sa.Column("result", sa.String(length=20), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_packing_scans_session_id", "packing_scans", ["session_id"])

    op.create_table(
        "displays",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("layout", sa.JSON(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_displays_token_hash", "displays", ["token_hash"], unique=True)
    op.create_index("ix_displays_job_id", "displays", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_displays_job_id", table_name="displays")
    op.drop_index("ix_displays_token_hash", table_name="displays")
    op.drop_table("displays")
    op.drop_index("ix_packing_scans_session_id", table_name="packing_scans")
    op.drop_table("packing_scans")
    op.drop_index("ix_packing_sessions_status", table_name="packing_sessions")
    op.drop_index("ix_packing_sessions_job_id", table_name="packing_sessions")
    op.drop_table("packing_sessions")
