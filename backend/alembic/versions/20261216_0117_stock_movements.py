"""stock_movements: an append-only stock ledger, and current state stored on devices and products

Adds the stock_movements table, devices.current_job_id (the job a device is scanned
out to) and products.rental_on_hand (sub-rental units on hand). Both columns were
derived from inventory_audit_logs on every request until now; this migration fills
them once from the audit log, with the same rules the old queries used.

Revision ID: 0117
Revises: 0116
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0117"
down_revision = "0116"
branch_labels = None
depends_on = None

# Kept here, not imported from the app, so this migration does not change if the
# list in app/domain/inventory/models.py changes later.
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

# The latest successful job scan of each device; the device is out on that job
# when it was a job_out. Same rules as the old _current_job_by_device.
CURRENT_JOB_SQL = """
SELECT device_id, job_id FROM (
    SELECT
        device_id,
        action,
        job_id,
        ROW_NUMBER() OVER (PARTITION BY device_id ORDER BY created_at DESC, id DESC) AS rn
    FROM inventory_audit_logs
    WHERE source = 'scan'
      AND success = :success
      AND device_id IS NOT NULL
      AND action IN ('job_out', 'job_in')
) latest
WHERE rn = 1 AND action = 'job_out' AND job_id IS NOT NULL
"""

# Sub-rental units on hand: received + back from jobs - out on jobs - sent back,
# never below zero. Same rules as the old _rental_scan_balance.
RENTAL_ON_HAND_SQL = """
SELECT product_id, SUM(
    CASE action
        WHEN 'rental_receive' THEN 1
        WHEN 'rental_job_in' THEN 1
        WHEN 'rental_job_out' THEN -1
        WHEN 'rental_return_supplier' THEN -1
    END
) AS on_hand
FROM inventory_audit_logs
WHERE success = :success
  AND product_id IS NOT NULL
  AND action IN ('rental_receive', 'rental_job_in', 'rental_job_out', 'rental_return_supplier')
GROUP BY product_id
"""


def backfill(bind) -> None:
    """Fill devices.current_job_id and products.rental_on_hand from the audit log."""
    for device_id, job_id in bind.execute(sa.text(CURRENT_JOB_SQL), {"success": True}).fetchall():
        bind.execute(
            sa.text("UPDATE devices SET current_job_id = :job_id WHERE id = :device_id"),
            {"job_id": job_id, "device_id": device_id},
        )
    for product_id, on_hand in bind.execute(sa.text(RENTAL_ON_HAND_SQL), {"success": True}).fetchall():
        bind.execute(
            sa.text("UPDATE products SET rental_on_hand = :on_hand WHERE id = :product_id"),
            {"on_hand": max(int(on_hand or 0), 0), "product_id": product_id},
        )


def upgrade() -> None:
    allowed = ", ".join(f"'{value}'" for value in REASONS)
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("from_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("to_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("from_job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("to_job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("from_status", sa.String(length=50), nullable=True),
        sa.Column("to_status", sa.String(length=50), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "scan_id",
            sa.Integer(),
            sa.ForeignKey("inventory_audit_logs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(f"reason IN ({allowed})", name="ck_stock_movements_reason"),
    )
    for column in ("created_at", "device_id", "product_id", "reason", "from_job_id", "to_job_id", "user_id", "scan_id"):
        op.create_index(f"ix_stock_movements_{column}", "stock_movements", [column])

    with op.batch_alter_table("devices") as batch:
        batch.add_column(sa.Column("current_job_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_devices_current_job_id_jobs", "jobs", ["current_job_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_devices_current_job_id", ["current_job_id"])
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("rental_on_hand", sa.Integer(), nullable=False, server_default="0"))

    backfill(op.get_bind())


def downgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.drop_column("rental_on_hand")
    with op.batch_alter_table("devices") as batch:
        batch.drop_index("ix_devices_current_job_id")
        batch.drop_constraint("fk_devices_current_job_id_jobs", type_="foreignkey")
        batch.drop_column("current_job_id")
    for column in ("created_at", "device_id", "product_id", "reason", "from_job_id", "to_job_id", "user_id", "scan_id"):
        op.drop_index(f"ix_stock_movements_{column}", table_name="stock_movements")
    op.drop_table("stock_movements")
