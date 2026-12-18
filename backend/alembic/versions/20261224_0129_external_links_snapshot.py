"""external_links.last_snapshot: the shared fields as both sides last agreed on them

Revision ID: 0129
Revises: 0128
Create Date: 2026-12-24
"""

import sqlalchemy as sa

from alembic import op

revision = "0129"
down_revision = "0128"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("external_links", sa.Column("last_snapshot", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("external_links", "last_snapshot")
