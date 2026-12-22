"""Remember when a quote was last made for a job

Making a quote no longer sets a confirmed job back to quotation, so the Twenty sync needs
another way to see that there is a new quote to send.

Revision ID: 0147
Revises: 0146
Create Date: 2027-01-29
"""

import sqlalchemy as sa

from alembic import op

revision = "0147"
down_revision = "0146"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs", sa.Column("quote_generated_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("jobs", "quote_generated_at")
