"""A floor-plan image per address: kept on a top-level location

Revision ID: 0158
Revises: 0157
Create Date: 2027-02-09
"""

import sqlalchemy as sa

from alembic import op

revision = "0158"
down_revision = "0157"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("zones", sa.Column("floor_plan", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("zones", "floor_plan")
