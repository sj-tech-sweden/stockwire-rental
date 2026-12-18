"""projects.updated_at and the per-project ProductionPlanner auto-sync switch

Adds updated_at to projects (backfilled from created_at) so the ProductionPlanner
outbound sync can read changes, and productionplanner_auto_sync, which is off for
every existing project: only projects a user switches on are pushed periodically.

Revision ID: 0124
Revises: 0123
Create Date: 2026-12-20
"""

import sqlalchemy as sa

from alembic import op

revision = "0124"
down_revision = "0123"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute("UPDATE projects SET updated_at = created_at WHERE created_at IS NOT NULL")
    op.add_column(
        "projects",
        sa.Column("productionplanner_auto_sync", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("projects", "productionplanner_auto_sync")
    op.drop_column("projects", "updated_at")
