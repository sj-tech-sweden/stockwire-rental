"""Add transfer orders and the in_transit device status

Revision ID: 0135
Revises: 0134
Create Date: 2026-12-30
"""

import sqlalchemy as sa

from alembic import op

revision = "0135"
down_revision = "0134"
branch_labels = None
depends_on = None

OLD_STATUSES = ("available", "reserved", "in_use", "maintenance", "quarantine", "missing", "retired", "sold")
NEW_STATUSES = ("available", "reserved", "in_use", "in_transit", "maintenance", "quarantine", "missing", "retired", "sold")
TRANSFER_STATUSES = ("draft", "packing", "in_transit", "received", "cancelled")


def _in(values) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.drop_constraint("ck_devices_status", type_="check")
        batch.create_check_constraint("ck_devices_status", f"status IN ({_in(NEW_STATUSES)})")

    op.create_table(
        "transfer_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=True),
        sa.Column("from_site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("to_site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"status IN ({_in(TRANSFER_STATUSES)})", name="ck_transfer_orders_status"),
        sa.CheckConstraint("from_site_id != to_site_id", name="ck_transfer_orders_distinct_sites"),
    )
    op.create_index("ix_transfer_orders_code", "transfer_orders", ["code"], unique=True)
    op.create_index("ix_transfer_orders_from_site_id", "transfer_orders", ["from_site_id"])
    op.create_index("ix_transfer_orders_to_site_id", "transfer_orders", ["to_site_id"])
    op.create_index("ix_transfer_orders_status", "transfer_orders", ["status"])

    op.create_table(
        "transfer_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transfer_id", sa.Integer(), sa.ForeignKey("transfer_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("transfer_id", "product_id", name="uq_transfer_line_product"),
    )
    op.create_index("ix_transfer_lines_transfer_id", "transfer_lines", ["transfer_id"])
    op.create_index("ix_transfer_lines_product_id", "transfer_lines", ["product_id"])

    op.create_table(
        "transfer_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transfer_id", sa.Integer(), sa.ForeignKey("transfer_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("received_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("from_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("to_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("packed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_transfer_items_transfer_id", "transfer_items", ["transfer_id"])
    op.create_index("ix_transfer_items_product_id", "transfer_items", ["product_id"])
    op.create_index("ix_transfer_items_device_id", "transfer_items", ["device_id"])


def downgrade() -> None:
    op.drop_table("transfer_items")
    op.drop_table("transfer_lines")
    op.drop_table("transfer_orders")
    bind = op.get_bind()
    # A device still in transit goes back to quarantine: nobody has checked it since it left.
    bind.execute(sa.text("UPDATE devices SET status = 'quarantine' WHERE status = 'in_transit'"))
    with op.batch_alter_table("devices") as batch:
        batch.drop_constraint("ck_devices_status", type_="check")
        batch.create_check_constraint("ck_devices_status", f"status IN ({_in(OLD_STATUSES)})")
