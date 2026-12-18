"""integration_outbox.next_attempt_at: back off retries of a failed push

Revision ID: 0128
Revises: 0127
Create Date: 2026-12-23
"""

import sqlalchemy as sa

from alembic import op

revision = "0128"
down_revision = "0127"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("integration_outbox", sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("integration_outbox", "next_attempt_at")
