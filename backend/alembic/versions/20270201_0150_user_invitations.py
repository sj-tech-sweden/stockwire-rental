"""Add user invitations

Revision ID: 0150
Revises: 0149
Create Date: 2027-02-01
"""

import sqlalchemy as sa

from alembic import op

revision = "0150"
down_revision = "0149"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("email_status", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_user_invitations_email", "user_invitations", ["email"], unique=True)
    op.create_index("ix_user_invitations_token_hash", "user_invitations", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_table("user_invitations")
