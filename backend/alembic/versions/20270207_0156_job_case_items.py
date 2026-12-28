"""Which case things are packed in for a job

Revision ID: 0156
Revises: 0155
Create Date: 2027-02-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0156"
down_revision = "0155"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_case_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Integer(), server_default="1", nullable=False),
        sa.Column("packed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("packed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("job_id", "device_id", name="uq_job_case_items_job_device"),
        sa.CheckConstraint("quantity > 0", name="ck_job_case_items_quantity"),
    )
    op.create_index("ix_job_case_items_case_device_id", "job_case_items", ["case_device_id"])
    op.create_index("ix_job_case_items_device_id", "job_case_items", ["device_id"])
    op.create_index("ix_job_case_items_product_id", "job_case_items", ["product_id"])
    op.create_index(
        "uq_job_case_items_job_case_product",
        "job_case_items",
        ["job_id", "case_device_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("device_id IS NULL"),
        sqlite_where=sa.text("device_id IS NULL"),
    )
    op.add_column("packing_scans", sa.Column("into_case", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("packing_scans", "into_case")
    op.drop_table("job_case_items")
