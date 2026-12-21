"""Add devices.map_x / map_y: where a device stands in its location in the 3D view

Revision ID: 0140
Revises: 0139
Create Date: 2027-01-04
"""

import sqlalchemy as sa

from alembic import op

revision = "0140"
down_revision = "0139"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.add_column(sa.Column("map_x", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("map_y", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.drop_column("map_y")
        batch.drop_column("map_x")
