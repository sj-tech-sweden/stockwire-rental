from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.clock import utcnow

if TYPE_CHECKING:
    from app.domain.customers.models import Company
    from app.domain.integrations.models import ExternalLink
    from app.domain.jobs.models import Job
    from app.domain.venues.models import Venue


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id", ondelete="SET NULL"), nullable=True, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Bumped on every ORM update. The ProductionPlanner sync does not filter on it: a
    # project's payload also depends on its customer and venue, so it compares payload hashes.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, server_default=func.now()
    )

    # Only projects with this on are pushed by the periodic ProductionPlanner sync.
    productionplanner_auto_sync: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    # Progress of a ProductionPlanner create, a JSON list of the follow-up steps already
    # done (location, task batches) and "done" once all are. NULL for projects whose create
    # needs no resuming, including every project synced before this column existed.
    productionplanner_create_progress: Mapped[str | None] = mapped_column(Text, nullable=True)

    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)

    company: Mapped["Company | None"] = relationship("Company", back_populates="projects")
    venue: Mapped["Venue"] = relationship(back_populates="projects")
    jobs: Mapped[list["Job"]] = relationship(back_populates="project")
    links: Mapped[list["ExternalLink"]] = relationship(
        "ExternalLink",
        primaryjoin="and_(Project.id == foreign(ExternalLink.entity_id), ExternalLink.entity_type == 'project')",
        viewonly=True,
        order_by="ExternalLink.system",
        lazy="selectin",
    )

    @property
    def productionplanner_project_id(self) -> str | None:
        """The project's ProductionPlanner project, from its external link."""
        from app.domain.integrations.links import linked_id

        return linked_id(self, "productionplanner")
