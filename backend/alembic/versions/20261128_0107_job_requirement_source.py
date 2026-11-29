"""add source to job requirements

Records whether a requirement line was entered by an editor here (``manual``) or
pushed by an integration such as Stagewire (``external``). Existing rows are all
backfilled as ``manual``: the bulk upsert endpoint now preserves ``external`` rows
that a stale UI omits, so a save in an older tab cannot delete gear pushed by
another client.

Revision ID: 0107
Revises: 7c9e1f2a3b4c
Create Date: 2026-11-28
"""

import sqlalchemy as sa

from alembic import op

revision = "0107"
down_revision = "7c9e1f2a3b4c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "job_requirements",
        sa.Column("source", sa.String(length=32), nullable=False, server_default="manual"),
    )


def downgrade() -> None:
    op.drop_column("job_requirements", "source")
