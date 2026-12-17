"""one sync log for all integrations

Creates integration_sync_log, which every connector writes to, and copies the
existing twenty_sync_log rows into it with system = 'twenty'. twenty_sync_log is
kept for one release and no longer written.

Revision ID: 0123
Revises: 0122
Create Date: 2026-12-19
"""

import sqlalchemy as sa

from alembic import op

revision = "0123"
down_revision = "0122"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_sync_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("system", sa.String(length=40), nullable=False),
        sa.Column("direction", sa.String(length=20), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("operation", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("payload", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for column in ("system", "direction", "entity_type", "entity_id", "external_id", "status", "created_at"):
        op.create_index(f"ix_integration_sync_log_{column}", "integration_sync_log", [column])

    op.execute(
        """
        INSERT INTO integration_sync_log
            (system, direction, entity_type, entity_id, external_id, operation, status, error_message, payload, created_at)
        SELECT 'twenty', direction, entity_type, entity_id, twenty_id, operation, status, error_message, payload, created_at
        FROM twenty_sync_log
        """
    )


def downgrade() -> None:
    for column in ("created_at", "status", "external_id", "entity_id", "entity_type", "direction", "system"):
        op.drop_index(f"ix_integration_sync_log_{column}", table_name="integration_sync_log")
    op.drop_table("integration_sync_log")
