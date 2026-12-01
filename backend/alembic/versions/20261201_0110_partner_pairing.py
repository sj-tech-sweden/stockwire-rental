"""add partner pairing invites and scoped api keys

Revision ID: 0110
Revises: 0109
Create Date: 2026-12-01
"""

import sqlalchemy as sa

from alembic import op

revision = "0110"
down_revision = "0109"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "api_keys",
        sa.Column("scope", sa.String(length=20), nullable=False, server_default="full"),
    )
    op.create_table(
        "partner_invites",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("token_hash", name="uq_partner_invites_token_hash"),
    )


def downgrade() -> None:
    op.drop_table("partner_invites")
    op.drop_column("api_keys", "scope")
