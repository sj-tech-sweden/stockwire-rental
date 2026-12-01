"""add partner subrental request tracking

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-01
"""

import sqlalchemy as sa

from alembic import op

revision = "0109"
down_revision = "0108"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "partner_subrental_requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("request_key", sa.String(length=36), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("partner_instance_id", sa.String(length=100), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("remote_job_id", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("request_key", name="uq_partner_subrental_request_key"),
    )
    op.create_index(
        "ix_partner_subrental_requests_direction",
        "partner_subrental_requests",
        ["direction"],
    )
    op.create_index(
        "ix_partner_subrental_requests_partner_instance_id",
        "partner_subrental_requests",
        ["partner_instance_id"],
    )
    op.create_index(
        "ix_partner_subrental_requests_job_id",
        "partner_subrental_requests",
        ["job_id"],
    )
    op.create_index(
        "ix_partner_subrental_requests_status",
        "partner_subrental_requests",
        ["status"],
    )
    op.create_table(
        "partner_subrental_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("remote_product_sku", sa.String(length=64), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["request_id"], ["partner_subrental_requests.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "request_id", "product_id", name="uq_partner_subrental_item_product"
        ),
    )
    op.create_index(
        "ix_partner_subrental_items_request_id",
        "partner_subrental_items",
        ["request_id"],
    )
    op.create_index(
        "ix_partner_subrental_items_product_id",
        "partner_subrental_items",
        ["product_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_partner_subrental_items_product_id", table_name="partner_subrental_items")
    op.drop_index("ix_partner_subrental_items_request_id", table_name="partner_subrental_items")
    op.drop_table("partner_subrental_items")
    op.drop_index("ix_partner_subrental_requests_status", table_name="partner_subrental_requests")
    op.drop_index("ix_partner_subrental_requests_job_id", table_name="partner_subrental_requests")
    op.drop_index(
        "ix_partner_subrental_requests_partner_instance_id",
        table_name="partner_subrental_requests",
    )
    op.drop_index("ix_partner_subrental_requests_direction", table_name="partner_subrental_requests")
    op.drop_table("partner_subrental_requests")
