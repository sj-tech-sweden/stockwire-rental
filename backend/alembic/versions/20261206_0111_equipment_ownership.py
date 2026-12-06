"""add equipment ownership to products and devices

Owners are Crew Members (internal users or external partners). A device without
an explicit owner inherits its parent product's owner; the effective owner is
resolved as COALESCE(device.owner_crew_id, product.owner_crew_id). See the
inventory schemas for the resolution helper and the `owner_source` field.

`job_requirements.snapshot_owner_crew_id` preserves the effective owner of a
requirement's product at save time so historical jobs keep their original
ownership attribution.

Revision ID: 0111
Revises: 0110
Create Date: 2026-12-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0111"
down_revision = "0110"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "owner_crew_id",
            sa.Integer(),
            sa.ForeignKey("crew_members.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_products_owner_crew_id", "products", ["owner_crew_id"])

    op.add_column(
        "devices",
        sa.Column(
            "owner_crew_id",
            sa.Integer(),
            sa.ForeignKey("crew_members.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_devices_owner_crew_id", "devices", ["owner_crew_id"])

    op.add_column(
        "job_requirements",
        sa.Column(
            "snapshot_owner_crew_id",
            sa.Integer(),
            sa.ForeignKey("crew_members.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_job_requirements_snapshot_owner_crew_id",
        "job_requirements",
        ["snapshot_owner_crew_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_job_requirements_snapshot_owner_crew_id", table_name="job_requirements")
    op.drop_column("job_requirements", "snapshot_owner_crew_id")
    op.drop_index("ix_devices_owner_crew_id", table_name="devices")
    op.drop_column("devices", "owner_crew_id")
    op.drop_index("ix_products_owner_crew_id", table_name="products")
    op.drop_column("products", "owner_crew_id")
