"""Where units counted by quantity stand in their location, for the 3D map

Revision ID: 0162
Revises: 0159
Create Date: 2027-02-13
"""

import sqlalchemy as sa

from alembic import op

revision = "0162"
down_revision = "0159"
branch_labels = None
depends_on = None

COLUMNS = ("map_x", "map_y", "map_rotation")


def upgrade() -> None:
    with op.batch_alter_table("stock_levels") as batch:
        for name in COLUMNS:
            batch.add_column(sa.Column(name, sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("stock_levels") as batch:
        for name in reversed(COLUMNS):
            batch.drop_column(name)
