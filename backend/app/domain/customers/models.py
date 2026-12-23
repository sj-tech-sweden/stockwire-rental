from datetime import datetime, UTC
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.clock import utcnow
from app.domain.integrations.link_props import PrimaryExternalLink

if TYPE_CHECKING:
    from app.domain.crew.models import CrewMember
    from app.domain.integrations.models import ExternalLink
    from app.domain.inventory.models import ProductSupplier
    from app.domain.jobs.models import Job
    from app.domain.projects.models import Project



def _utc_now() -> datetime:
    return datetime.now(UTC)

class Company(PrimaryExternalLink, Base):
    """Company entity for B2B customers and suppliers."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Twenty CRM sync fields
    external_origin: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)

    # Business classification
    is_customer: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_product_supplier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_rental_supplier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_crew_supplier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Default shipping/freight cost charged when ordering from this supplier
    freight_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    freight_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)

    # Notification preferences
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferred_language: Mapped[str | None] = mapped_column(String(10), nullable=True, default="en")

    # Denormalized primary contact details (kept in sync with the primary contact Person).
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, server_default=func.now()
    )

    # Relationships
    persons: Mapped[list["Person"]] = relationship(back_populates="company", cascade="all, delete-orphan")
    jobs: Mapped[list["Job"]] = relationship("Job", back_populates="company")
    projects: Mapped[list["Project"]] = relationship("Project", back_populates="company")
    links: Mapped[list["ExternalLink"]] = relationship(
        "ExternalLink",
        primaryjoin="and_(Company.id == foreign(ExternalLink.entity_id), ExternalLink.entity_type == 'company')",
        viewonly=True,
        order_by="ExternalLink.system",
        lazy="selectin",
    )
    supplied_products: Mapped[list["ProductSupplier"]] = relationship(
        "ProductSupplier", back_populates="supplier"
    )


class Person(PrimaryExternalLink, Base):
    """Person entity for contacts and individual customers."""

    __tablename__ = "persons"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(150), index=True)
    last_name: Mapped[str] = mapped_column(String(150), index=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Foreign key to Company (nullable for B2C standalone persons)
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Twenty CRM sync fields
    external_origin: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)

    # Notification preferences
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferred_language: Mapped[str | None] = mapped_column(String(10), nullable=True, default="en")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, server_default=func.now()
    )

    # Relationships
    company: Mapped[Company | None] = relationship(back_populates="persons")
    links: Mapped[list["ExternalLink"]] = relationship(
        "ExternalLink",
        primaryjoin="and_(Person.id == foreign(ExternalLink.entity_id), ExternalLink.entity_type == 'person')",
        viewonly=True,
        order_by="ExternalLink.system",
        lazy="selectin",
    )
    crew_member: Mapped["CrewMember | None"] = relationship("CrewMember", back_populates="person", uselist=False)

    @property
    def full_name(self) -> str:
        """Return the person's full name."""
        return f"{self.first_name} {self.last_name}".strip()
