"""add per-user warehouse dashboard preferences

Stores each user's dashboard layout (widget visibility, order and span) and
saved filters as JSON, one row per user.

Revision ID: 0112
Revises: 0111
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0112"
down_revision = "0111"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_warehouse_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("layout", sa.JSON(), nullable=False),
        sa.Column("saved_filters", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_user_warehouse_preferences_user_id",
        "user_warehouse_preferences",
        ["user_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_user_warehouse_preferences_user_id", table_name="user_warehouse_preferences")
    op.drop_table("user_warehouse_preferences")
