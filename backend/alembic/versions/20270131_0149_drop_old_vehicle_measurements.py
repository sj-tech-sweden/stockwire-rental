"""Drop the old measurements of vehicles

length_cm, width_cm and height_cm were replaced by interior_length_cm, interior_width_cm and
interior_height_cm the same day as they were added, and the app never shows them. A column that
still holds a value is kept, so that nothing is lost.

Revision ID: 0149
Revises: 0148
Create Date: 2027-01-31
"""

import logging

import sqlalchemy as sa

from alembic import op

revision = "0149"
down_revision = "0148"
branch_labels = None
depends_on = None

COLUMNS = ("length_cm", "width_cm", "height_cm")

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    for column in COLUMNS:
        if op.get_bind().scalar(sa.text(f"SELECT count({column}) FROM vehicles")):
            logger.warning("vehicles.%s still holds values, so it is kept. The app doesn't use it.", column)
        else:
            op.drop_column("vehicles", column)


def downgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("vehicles")}
    for column in COLUMNS:
        if column not in existing:
            op.add_column("vehicles", sa.Column(column, sa.Numeric(10, 2), nullable=True))
