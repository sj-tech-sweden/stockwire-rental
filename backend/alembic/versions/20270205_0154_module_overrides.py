"""Modules on or off for one role or one user

Revision ID: 0154
Revises: 0153
Create Date: 2027-02-05
"""

import sqlalchemy as sa

from alembic import op

revision = "0154"
down_revision = "0153"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "module_overrides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role", sa.String(50), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("module", sa.String(50), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("role", "module", name="uq_module_overrides_role"),
        sa.UniqueConstraint("user_id", "module", name="uq_module_overrides_user"),
        sa.CheckConstraint("(role IS NULL) <> (user_id IS NULL)", name="ck_module_overrides_one_target"),
    )


def downgrade() -> None:
    op.drop_table("module_overrides")
