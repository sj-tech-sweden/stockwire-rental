"""The colour of the cloth or lacquer of a 3D model

Revision ID: 0155
Revises: 0154
Create Date: 2027-02-06
"""

import sqlalchemy as sa

from alembic import op

revision = "0155"
down_revision = "0154"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("product_models", sa.Column("color", sa.String(7), nullable=True))


def downgrade() -> None:
    op.drop_column("product_models", "color")
