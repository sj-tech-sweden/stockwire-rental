"""Add devices.map_rotation: how a device is turned in its location in the 3D view

Revision ID: 0141
Revises: 0140
Create Date: 2027-01-05
"""

import sqlalchemy as sa

from alembic import op

revision = "0141"
down_revision = "0140"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.add_column(sa.Column("map_rotation", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.drop_column("map_rotation")
