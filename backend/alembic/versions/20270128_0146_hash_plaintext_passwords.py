"""Hash passwords that were stored as plain text

Old demo data stored the password itself, and login accepted a password equal to the
stored value. That made a leaked hash usable as a password, so login no longer does it.
Hashing what is left keeps those users able to sign in.

Revision ID: 0146
Revises: 0145
Create Date: 2027-01-28
"""

import secrets

import sqlalchemy as sa

from alembic import op

revision = "0146"
down_revision = "0145"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.domain.auth.security import hash_password

    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, password_hash FROM users WHERE password_hash NOT LIKE '$2%'")
    ).all()
    for user_id, stored in rows:
        # An empty value must not become a working empty password.
        conn.execute(
            sa.text("UPDATE users SET password_hash = :hash WHERE id = :id"),
            {"hash": hash_password(stored or secrets.token_urlsafe(48)), "id": user_id},
        )


def downgrade() -> None:
    # Hashing cannot be undone, and the older release can read the hashes.
    pass
