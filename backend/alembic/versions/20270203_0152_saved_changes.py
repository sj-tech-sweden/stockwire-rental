"""Remember which offline changes were saved

Revision ID: 0152
Revises: 0151
Create Date: 2027-02-03
"""

import sqlalchemy as sa

from alembic import op

revision = "0152"
down_revision = "0151"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_changes",
        sa.Column("change_id", sa.String(64), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("answer", sa.JSON(), nullable=True),
    )
    op.create_index("ix_saved_changes_created_at", "saved_changes", ["created_at"])


def downgrade() -> None:
    op.drop_table("saved_changes")
