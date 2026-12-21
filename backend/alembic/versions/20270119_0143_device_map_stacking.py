"""Add devices.map_z and devices.map_on_device_id: how high a device stands and what it is stacked on in the 3D view

Revision ID: 0143
Revises: 0142
Create Date: 2027-01-19
"""

import sqlalchemy as sa

from alembic import op

revision = "0143"
down_revision = "0142"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.add_column(sa.Column("map_z", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("map_on_device_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_devices_map_on_device_id", "devices", ["map_on_device_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_devices_map_on_device_id", ["map_on_device_id"])


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.drop_index("ix_devices_map_on_device_id")
        batch.drop_constraint("fk_devices_map_on_device_id", type_="foreignkey")
        batch.drop_column("map_on_device_id")
        batch.drop_column("map_z")
