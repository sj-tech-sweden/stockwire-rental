"""Add sites.floor_plan: the reference image (and where it sits) to trace over in the 3D layout editor

Revision ID: 0144
Revises: 0143
Create Date: 2027-01-26
"""

import sqlalchemy as sa

from alembic import op

revision = "0144"
down_revision = "0143"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.add_column(sa.Column("floor_plan", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sites") as batch:
        batch.drop_column("floor_plan")
