"""Add transfer_items.lost_quantity: units written off when a transfer is closed short

Revision ID: 0137
Revises: 0136
Create Date: 2027-01-01
"""

import sqlalchemy as sa

from alembic import op

revision = "0137"
down_revision = "0136"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("transfer_items") as batch:
        batch.add_column(sa.Column("lost_quantity", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("transfer_items") as batch:
        batch.drop_column("lost_quantity")
