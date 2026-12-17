"""return check-in: return exceptions, inspect on return and check-in sessions

Adds the return_exceptions table (missing, damaged, consumed, returned to the
partner, or still out when the job was closed), products.inspect_on_return
(returned devices go to quarantine until checked) and packing_sessions.mode, so
the multi-scanner packing session can also scan gear back in.

Revision ID: 0120
Revises: 0119
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0120"
down_revision = "0119"
branch_labels = None
depends_on = None

KINDS = ("missing", "damaged", "consumed", "partner_return", "return_later")


def upgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("inspect_on_return", sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table("packing_sessions") as batch:
        batch.add_column(sa.Column("mode", sa.String(length=10), nullable=False, server_default="pack"))

    op.create_table(
        "return_exceptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column(
            "defect_report_id", sa.Integer(), sa.ForeignKey("defect_reports.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.String(length=20), nullable=True),
        sa.Column("resolved_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint(
            "kind IN (" + ", ".join(f"'{kind}'" for kind in KINDS) + ")", name="ck_return_exceptions_kind"
        ),
        sa.CheckConstraint("quantity > 0", name="ck_return_exceptions_quantity"),
    )
    for column in ("job_id", "device_id", "product_id", "kind", "created_at", "resolved_at"):
        op.create_index(f"ix_return_exceptions_{column}", "return_exceptions", [column])


def downgrade() -> None:
    for column in ("resolved_at", "created_at", "kind", "product_id", "device_id", "job_id"):
        op.drop_index(f"ix_return_exceptions_{column}", table_name="return_exceptions")
    op.drop_table("return_exceptions")
    with op.batch_alter_table("packing_sessions") as batch:
        batch.drop_column("mode")
    with op.batch_alter_table("products") as batch:
        batch.drop_column("inspect_on_return")
