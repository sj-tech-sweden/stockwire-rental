from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EntityEditHistory(Base):
    """A structured, undoable change to one entity.

    Distinct from ``ActivityLog``: this records the actual before/after values
    so an editing view can undo, redo and show a per-entity change history.
    """

    __tablename__ = "entity_edit_history"
    __table_args__ = (
        Index("ix_entity_edit_history_entity", "entity_type", "entity_id", "created_at"),
        Index("ix_entity_edit_history_coalesce", "coalesce_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Denormalised because API-key actors are synthetic User(id=0) rows.
    actor_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )
    summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")

    changes_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    before_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    after_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    client_edit_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    coalesce_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="ui", index=True)
    action: Mapped[str] = mapped_column(String(16), nullable=False, default="update")
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="applied", index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reversible: Mapped[bool] = mapped_column(nullable=False, default=True)
    side_effects_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    undo_of_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("entity_edit_history.id", ondelete="SET NULL"), nullable=True
    )


class EntityEditState(Base):
    """Current edit revision for an entity, used for optimistic undo/redo."""

    __tablename__ = "entity_edit_state"

    entity_type: Mapped[str] = mapped_column(String(80), primary_key=True)
    entity_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_entry_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
