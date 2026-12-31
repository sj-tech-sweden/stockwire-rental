"""Prepack a job in cases, and say which vehicle gear is loaded in

Revision ID: 0160
Revises: 0159
Create Date: 2027-02-11
"""

import sqlalchemy as sa

from alembic import op

revision = "0160"
down_revision = "0159"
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


def _set_reasons(reasons: tuple[str, ...]) -> None:
    allowed = "reason IN (" + ", ".join(f"'{reason}'" for reason in reasons) + ")"
    with op.batch_alter_table("stock_movements") as batch:
        batch.drop_constraint("ck_stock_movements_reason", type_="check")
        batch.create_check_constraint("ck_stock_movements_reason", allowed)


def upgrade() -> None:
    op.create_table(
        "packed_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("case_device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("owner_crew_id", sa.Integer(), sa.ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True),
        sa.Column("from_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("waiting_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("taken_by_job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("packed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("packed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity > 0", name="ck_packed_items_quantity"),
        sa.CheckConstraint("state IN ('prepacked', 'unloaded', 'taken')", name="ck_packed_items_state"),
    )
    for column in (
        "job_id", "case_device_id", "product_id", "owner_crew_id", "from_zone_id", "waiting_zone_id", "taken_by_job_id"
    ):
        op.create_index(f"ix_packed_items_{column}", "packed_items", [column])
    op.create_index(
        "uq_packed_items_device",
        "packed_items",
        ["device_id"],
        unique=True,
        postgresql_where=sa.text("state <> 'taken'"),
        sqlite_where=sa.text("state <> 'taken'"),
    )
    op.create_table(
        "job_vehicle_loads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("loaded_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("job_id", "direction", "device_id", name="uq_job_vehicle_loads_device"),
        sa.CheckConstraint("quantity > 0", name="ck_job_vehicle_loads_quantity"),
        sa.CheckConstraint("direction IN ('out', 'home')", name="ck_job_vehicle_loads_direction"),
    )
    for column in ("vehicle_id", "device_id", "product_id"):
        op.create_index(f"ix_job_vehicle_loads_{column}", "job_vehicle_loads", [column])
    with op.batch_alter_table("packing_scans") as batch:
        batch.add_column(sa.Column("vehicle_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_packing_scans_vehicle_id", "vehicles", ["vehicle_id"], ["id"], ondelete="SET NULL"
        )
    _set_reasons((*REASONS, "prepack", "unpack"))


def downgrade() -> None:
    # Counted units that are in a case go back to their shelf. The next stocktake finds the rest.
    op.execute(
        """
        UPDATE stock_levels SET on_hand = on_hand + (
            SELECT SUM(packed_items.quantity) FROM packed_items
            WHERE packed_items.product_id = stock_levels.product_id
              AND packed_items.from_zone_id = stock_levels.zone_id
              AND packed_items.state <> 'taken'
        )
        WHERE EXISTS (
            SELECT 1 FROM packed_items
            WHERE packed_items.product_id = stock_levels.product_id
              AND packed_items.from_zone_id = stock_levels.zone_id
              AND packed_items.state <> 'taken'
        )
        """
    )
    op.execute("DELETE FROM stock_movements WHERE reason IN ('prepack', 'unpack')")
    op.execute("DELETE FROM packing_scans WHERE session_id IN "
               "(SELECT id FROM packing_sessions WHERE mode IN ('prepack', 'load_home'))")
    op.execute("DELETE FROM packing_sessions WHERE mode IN ('prepack', 'load_home')")
    _set_reasons(REASONS)
    with op.batch_alter_table("packing_scans") as batch:
        batch.drop_constraint("fk_packing_scans_vehicle_id", type_="foreignkey")
        batch.drop_column("vehicle_id")
    op.drop_table("job_vehicle_loads")
    op.drop_table("packed_items")
