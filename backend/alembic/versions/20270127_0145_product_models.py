"""Add product_models: the 3D model a product, category or product type is drawn with

Revision ID: 0145
Revises: 0144
Create Date: 2027-01-27
"""

import sqlalchemy as sa

from alembic import op

revision = "0145"
down_revision = "0144"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_models",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("ref", sa.String(50), nullable=False),
        sa.Column("base_model", sa.String(40), nullable=True),
        sa.Column("file_id", sa.Integer(), sa.ForeignKey("asset_files.id", ondelete="SET NULL"), nullable=True),
        sa.Column("triangles", sa.Integer(), nullable=True),
        sa.Column("fit", sa.String(10), nullable=False, server_default="contain"),
        sa.Column("turn", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("scope", "ref", name="uq_product_models_scope_ref"),
        sa.CheckConstraint("scope IN ('product', 'category', 'product_type')", name="ck_product_models_scope"),
    )
    op.create_index("ix_product_models_file_id", "product_models", ["file_id"])


def downgrade() -> None:
    op.drop_index("ix_product_models_file_id", table_name="product_models")
    op.drop_table("product_models")
