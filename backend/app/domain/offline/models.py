from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.clock import utcnow


class SavedChange(Base):
    """A change made offline that the server has saved. ``change_id`` is made by the app."""

    __tablename__ = "saved_changes"

    change_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # Empty until the request has answered.
    status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer: Mapped[Any | None] = mapped_column(JSON, nullable=True)
