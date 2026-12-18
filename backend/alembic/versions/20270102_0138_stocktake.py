"""stocktake: count sessions and their lines

Adds stocktake_sessions (a count of a zone subtree or a list of products, open,
in review, applied or cancelled) and stocktake_lines (expected against counted,
per device or per bulk product and zone). Applying a count writes
stock_movements with reason "stocktake", which migration 0117 already allows.

Revision ID: 0138
Revises: 0137
Create Date: 2027-01-02
"""

import sqlalchemy as sa

from alembic import op

revision = "0138"
down_revision = "0137"
branch_labels = None
depends_on = None

STATUSES = ("open", "review", "applied", "cancelled")
VARIANCES = (
    "match",
    "missing",
    "found",
    "wrong_location",
    "unexpected",
    "quantity",
    "not_counted",
    "out_on_job",
    "in_transit",
    "other_site",
    "written_off",
)


def upgrade() -> None:
    op.create_table(
        "stocktake_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("scope_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("scope_product_ids", sa.JSON(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint(
            "status IN (" + ", ".join(f"'{value}'" for value in STATUSES) + ")",
            name="ck_stocktake_sessions_status",
        ),
    )
    for column in ("status", "scope_zone_id", "created_at", "applied_at"):
        op.create_index(f"ix_stocktake_sessions_{column}", "stocktake_sessions", [column])

    op.create_table(
        "stocktake_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id", sa.Integer(), sa.ForeignKey("stocktake_sessions.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("line_key", sa.String(length=64), nullable=False),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expected_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expected_quantity", sa.Integer(), nullable=True),
        sa.Column("counted_quantity", sa.Integer(), nullable=True),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("counted_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("variance", sa.String(length=20), nullable=True),
        sa.Column("accepted", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("outcome", sa.String(length=20), nullable=True),
        sa.UniqueConstraint("session_id", "line_key", name="uq_stocktake_lines_session_key"),
        sa.CheckConstraint(
            "variance IS NULL OR variance IN (" + ", ".join(f"'{value}'" for value in VARIANCES) + ")",
            name="ck_stocktake_lines_variance",
        ),
    )
    for column in ("session_id", "device_id", "product_id"):
        op.create_index(f"ix_stocktake_lines_{column}", "stocktake_lines", [column])


def downgrade() -> None:
    for column in ("product_id", "device_id", "session_id"):
        op.drop_index(f"ix_stocktake_lines_{column}", table_name="stocktake_lines")
    op.drop_table("stocktake_lines")
    for column in ("applied_at", "created_at", "scope_zone_id", "status"):
        op.drop_index(f"ix_stocktake_sessions_{column}", table_name="stocktake_sessions")
    op.drop_table("stocktake_sessions")
