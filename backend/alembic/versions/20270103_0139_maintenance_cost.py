"""Add device_maintenance.cost: what a maintenance job cost, for the warehouse reports

Revision ID: 0139
Revises: 0138
Create Date: 2027-01-03
"""

import sqlalchemy as sa

from alembic import op

revision = "0139"
down_revision = "0138"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("device_maintenance") as batch:
        batch.add_column(sa.Column("cost", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("device_maintenance") as batch:
        batch.drop_column("cost")
