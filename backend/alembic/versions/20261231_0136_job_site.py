"""Add jobs.site_id: the site whose stock supplies a job

Empty means the default site, so existing jobs need no backfill.

Revision ID: 0136
Revises: 0135
Create Date: 2026-12-31
"""

import sqlalchemy as sa

from alembic import op

revision = "0136"
down_revision = "0135"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("site_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_jobs_site_id", "sites", ["site_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_jobs_site_id", ["site_id"])


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.drop_index("ix_jobs_site_id")
        batch.drop_constraint("fk_jobs_site_id", type_="foreignkey")
        batch.drop_column("site_id")
