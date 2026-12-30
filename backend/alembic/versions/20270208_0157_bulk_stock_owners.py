"""Bulk stock can have its own owner per location

The units of a product in one location have one owner. Existing units keep an empty owner, which
means the owner of their product.

Revision ID: 0157
Revises: 0156
Create Date: 2027-02-08
"""

import sqlalchemy as sa

from alembic import op

revision = "0157"
down_revision = "0156"
branch_labels = None
depends_on = None

TABLES = ("stock_levels", "stock_movements", "transfer_items", "return_exceptions", "stocktake_lines")

REASONS = (
    "scan_out",
    "scan_in",
    "move",
    "receive",
    "return_supplier",
    "status_change",
    "write_off",
    "adjust",
    "stocktake",
    "transfer",
    "consume",
)


def _set_reasons(reasons: tuple[str, ...]) -> None:
    allowed = "reason IN (" + ", ".join(f"'{reason}'" for reason in reasons) + ")"
    with op.batch_alter_table("stock_movements") as batch:
        batch.drop_constraint("ck_stock_movements_reason", type_="check")
        batch.create_check_constraint("ck_stock_movements_reason", allowed)


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("owner_crew_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                f"fk_{table}_owner_crew_id", "crew_members", ["owner_crew_id"], ["id"], ondelete="SET NULL"
            )
        op.create_index(f"ix_{table}_owner_crew_id", table, ["owner_crew_id"])
    _set_reasons((*REASONS, "change_owner"))


def downgrade() -> None:
    op.execute("DELETE FROM stock_movements WHERE reason = 'change_owner'")
    _set_reasons(REASONS)
    for table in TABLES:
        op.drop_index(f"ix_{table}_owner_crew_id", table_name=table)
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_owner_crew_id", type_="foreignkey")
            batch.drop_column("owner_crew_id")
