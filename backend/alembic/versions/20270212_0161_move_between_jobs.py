"""Gear can go straight from one job to the next

A stock movement can now go from a job to a job, without a visit to the warehouse. A packing scan
remembers which job the gear came from.

Revision ID: 0161
Revises: 0162
Create Date: 2027-02-12
"""

import sqlalchemy as sa

from alembic import op

revision = "0161"
down_revision = "0162"
branch_labels = None
depends_on = None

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
    "change_owner",
)

COLUMNS = (
    "created_at, device_id, product_id, owner_crew_id, quantity, from_status, to_status, user_id, scan_id"
)


def _set_reasons(reasons: tuple[str, ...]) -> None:
    allowed = "reason IN (" + ", ".join(f"'{reason}'" for reason in reasons) + ")"
    with op.batch_alter_table("stock_movements") as batch:
        batch.drop_constraint("ck_stock_movements_reason", type_="check")
        batch.create_check_constraint("ck_stock_movements_reason", allowed)


def upgrade() -> None:
    _set_reasons((*REASONS, "job_move"))
    op.add_column("packing_scans", sa.Column("from_job_code", sa.String(length=50), nullable=True))


def downgrade() -> None:
    op.drop_column("packing_scans", "from_job_code")
    # The older version knows a move between jobs as a return and a scan out, so what is out stays right.
    op.execute(
        f"INSERT INTO stock_movements ({COLUMNS}, reason, to_job_id) "
        f"SELECT {COLUMNS}, 'scan_out', to_job_id FROM stock_movements WHERE reason = 'job_move' ORDER BY id"
    )
    op.execute("UPDATE stock_movements SET reason = 'scan_in', to_job_id = NULL WHERE reason = 'job_move'")
    _set_reasons(REASONS)
