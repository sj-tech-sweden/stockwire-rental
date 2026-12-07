"""add shared dashboard presets and assign them to displays

Revision ID: 0114
Revises: 0113
Create Date: 2026-12-08
"""

import sqlalchemy as sa

from alembic import op

revision = "0114"
down_revision = "0113"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dashboard_presets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False, unique=True),
        sa.Column("layout", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column(
        "displays",
        sa.Column(
            "preset_id",
            sa.Integer(),
            sa.ForeignKey("dashboard_presets.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_displays_preset_id", "displays", ["preset_id"])


def downgrade() -> None:
    op.drop_index("ix_displays_preset_id", table_name="displays")
    op.drop_column("displays", "preset_id")
    op.drop_table("dashboard_presets")
