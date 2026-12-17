"""return follow-ups: overdue reminder and charge-back

Adds return_exceptions.notified_at (when the overdue reminder went out, so it
is sent once) and return_exceptions.charge_transaction_id (the optional
charge-back to the customer for a lost or damaged item, a job transaction).

Revision ID: 0121
Revises: 0120
Create Date: 2026-12-17
"""

import sqlalchemy as sa

from alembic import op

revision = "0121"
down_revision = "0120"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("return_exceptions") as batch:
        batch.add_column(sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("charge_transaction_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_return_exceptions_charge_transaction_id",
            "financial_transactions",
            ["charge_transaction_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("return_exceptions") as batch:
        batch.drop_constraint("fk_return_exceptions_charge_transaction_id", type_="foreignkey")
        batch.drop_column("charge_transaction_id")
        batch.drop_column("notified_at")
