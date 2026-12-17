"""bulk stock: products.tracking_mode and stock_levels

Adds products.tracking_mode ("serialized" or "bulk") and the stock_levels table
(units of a bulk product on the shelf, per zone). Consumables that have no
device rows become bulk; consumables that already have devices stay serialized
until their devices are removed, so no stock is lost.

Revision ID: 0119
Revises: 0118
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0119"
down_revision = "0118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.add_column(
            sa.Column("tracking_mode", sa.String(length=20), nullable=False, server_default="serialized")
        )
        batch.create_check_constraint("ck_products_tracking_mode", "tracking_mode IN ('serialized', 'bulk')")
        batch.create_index("ix_products_tracking_mode", ["tracking_mode"])

    op.execute(
        sa.text(
            "UPDATE products SET tracking_mode = 'bulk' "
            "WHERE product_type = 'consumable' "
            "AND COALESCE(is_rental_product, false) = false "
            "AND NOT EXISTS (SELECT 1 FROM devices WHERE devices.product_id = products.id)"
        )
    )

    op.create_table(
        "stock_levels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("on_hand", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("product_id", "zone_id", name="uq_stock_levels_product_zone"),
        sa.CheckConstraint("on_hand >= 0", name="ck_stock_levels_on_hand"),
    )
    op.create_index("ix_stock_levels_product_id", "stock_levels", ["product_id"])
    op.create_index("ix_stock_levels_zone_id", "stock_levels", ["zone_id"])


def downgrade() -> None:
    op.drop_index("ix_stock_levels_zone_id", table_name="stock_levels")
    op.drop_index("ix_stock_levels_product_id", table_name="stock_levels")
    op.drop_table("stock_levels")
    with op.batch_alter_table("products") as batch:
        batch.drop_index("ix_products_tracking_mode")
        batch.drop_constraint("ck_products_tracking_mode", type_="check")
        batch.drop_column("tracking_mode")
