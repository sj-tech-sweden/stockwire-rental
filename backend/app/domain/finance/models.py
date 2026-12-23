from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.clock import utcnow

if TYPE_CHECKING:
    from app.domain.jobs.models import Job


class FinancialTransaction(Base):
    __tablename__ = "financial_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    transaction_type: Mapped[str] = mapped_column(String(50), default="payment", index=True)
    status: Mapped[str] = mapped_column(String(50), default="pending", index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    # The company's default currency, unless the exchange rate was missing when it was added.
    currency: Mapped[str] = mapped_column(String(10), default="SEK")
    # Still to be converted, when there is a rate for its currency.
    awaiting_rate: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # What was entered, when it was converted. Read through ``original_values``.
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    original_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 10), nullable=True)
    transaction_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    due_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped["Job"] = relationship(back_populates="transactions")
