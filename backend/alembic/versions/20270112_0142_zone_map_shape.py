"""Add zones.map_shape: the outline (and holes) of a room that is not a rectangle

Revision ID: 0142
Revises: 0141
Create Date: 2027-01-12
"""

import sqlalchemy as sa

from alembic import op

revision = "0142"
down_revision = "0141"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("zones") as batch:
        batch.add_column(sa.Column("map_shape", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("zones") as batch:
        batch.drop_column("map_shape")
