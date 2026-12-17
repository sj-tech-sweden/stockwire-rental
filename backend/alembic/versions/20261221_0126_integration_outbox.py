"""integration_outbox: changes waiting to be sent to an external system

Revision ID: 0126
Revises: 0125
Create Date: 2026-12-21
"""

import sqlalchemy as sa

from alembic import op

revision = "0126"
down_revision = "0125"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("system", sa.String(40), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("system", "entity_type", "entity_id", name="uq_integration_outbox_record"),
    )
    op.create_index("ix_integration_outbox_queue", "integration_outbox", ["system", "entity_type", "id"])


def downgrade() -> None:
    op.drop_index("ix_integration_outbox_queue", table_name="integration_outbox")
    op.drop_table("integration_outbox")
