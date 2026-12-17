"""projects.productionplanner_create_progress: resume a ProductionPlanner create that failed part way

Revision ID: 0125
Revises: 0124
Create Date: 2026-12-20
"""

import sqlalchemy as sa

from alembic import op

revision = "0125"
down_revision = "0124"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("productionplanner_create_progress", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "productionplanner_create_progress")
