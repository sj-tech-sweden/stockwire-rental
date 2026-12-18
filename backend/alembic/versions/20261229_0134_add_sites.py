"""Add sites: a physical warehouse that top-level zones belong to

Every existing top-level zone goes to one default site, so an installation with a single
warehouse sees no change. Users get a nullable default site (null: the default site).

Revision ID: 0134
Revises: 0133
Create Date: 2026-12-29
"""

import sqlalchemy as sa

from alembic import op

revision = "0134"
down_revision = "0133"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("mqtt_warehouse_id", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_sites_code", "sites", ["code"], unique=True)

    with op.batch_alter_table("zones") as batch:
        batch.add_column(sa.Column("site_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_zones_site_id", "sites", ["site_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_zones_site_id", ["site_id"])
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("default_site_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_users_default_site_id", "sites", ["default_site_id"], ["id"], ondelete="SET NULL")

    bind = op.get_bind()
    bind.execute(
        sa.text("INSERT INTO sites (code, name, is_default, is_active) VALUES ('MAIN', 'Main warehouse', :t, :t)"),
        {"t": True},
    )
    site_id = bind.execute(sa.text("SELECT id FROM sites WHERE code = 'MAIN'")).scalar_one()
    bind.execute(sa.text("UPDATE zones SET site_id = :site WHERE parent_id IS NULL"), {"site": site_id})


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("fk_users_default_site_id", type_="foreignkey")
        batch.drop_column("default_site_id")
    with op.batch_alter_table("zones") as batch:
        batch.drop_index("ix_zones_site_id")
        batch.drop_constraint("fk_zones_site_id", type_="foreignkey")
        batch.drop_column("site_id")
    op.drop_index("ix_sites_code", table_name="sites")
    op.drop_table("sites")
