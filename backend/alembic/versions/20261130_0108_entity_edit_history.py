"""add persisted per-entity edit history

Stores structured before/after changes for undo/redo, plus a per-entity
revision counter used to reject undo/redo when another client changed the
entity in the meantime.

Revision ID: 0108
Revises: 0107
Create Date: 2026-11-30
"""

import sqlalchemy as sa

from alembic import op

revision = "0108"
down_revision = "0107"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "entity_edit_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("entity_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_name", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("changes_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("before_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("after_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("client_edit_id", sa.String(length=64), nullable=True),
        sa.Column("coalesce_key", sa.String(length=128), nullable=True),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="ui"),
        sa.Column("action", sa.String(length=16), nullable=False, server_default="update"),
        sa.Column("state", sa.String(length=16), nullable=False, server_default="applied"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reversible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("side_effects_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column(
            "undo_of_id",
            sa.Integer(),
            sa.ForeignKey("entity_edit_history.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_entity_edit_history_entity_type", "entity_edit_history", ["entity_type"])
    op.create_index("ix_entity_edit_history_entity_id", "entity_edit_history", ["entity_id"])
    op.create_index("ix_entity_edit_history_created_at", "entity_edit_history", ["created_at"])
    op.create_index("ix_entity_edit_history_actor_user_id", "entity_edit_history", ["actor_user_id"])
    op.create_index("ix_entity_edit_history_client_edit_id", "entity_edit_history", ["client_edit_id"])
    op.create_index("ix_entity_edit_history_coalesce", "entity_edit_history", ["coalesce_key"])
    op.create_index(
        "ix_entity_edit_history_entity",
        "entity_edit_history",
        ["entity_type", "entity_id", "created_at"],
    )

    op.create_table(
        "entity_edit_state",
        sa.Column("entity_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_entry_id", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("entity_type", "entity_id"),
    )


def downgrade() -> None:
    op.drop_table("entity_edit_state")
    op.drop_index("ix_entity_edit_history_entity", table_name="entity_edit_history")
    op.drop_index("ix_entity_edit_history_coalesce", table_name="entity_edit_history")
    op.drop_index("ix_entity_edit_history_client_edit_id", table_name="entity_edit_history")
    op.drop_index("ix_entity_edit_history_actor_user_id", table_name="entity_edit_history")
    op.drop_index("ix_entity_edit_history_created_at", table_name="entity_edit_history")
    op.drop_index("ix_entity_edit_history_entity_id", table_name="entity_edit_history")
    op.drop_index("ix_entity_edit_history_entity_type", table_name="entity_edit_history")
    op.drop_table("entity_edit_history")
