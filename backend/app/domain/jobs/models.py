from datetime import date, datetime, UTC
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, event, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.clock import utcnow
from app.domain.integrations.link_props import PrimaryExternalLink

if TYPE_CHECKING:
    from app.domain.auth.models import User
    from app.domain.crew.models import CrewMember, JobCrewRequirement
    from app.domain.customers.models import Company, Person
    from app.domain.finance.models import FinancialTransaction
    from app.domain.integrations.models import ExternalLink
    from app.domain.inventory.models import Product, VendorProduct
    from app.domain.projects.models import Project
    from app.domain.venues.models import Venue



def _utc_now() -> datetime:
    return datetime.now(UTC)


# "quotation" is set when a quote is made for a draft job.
JOB_STATUSES = ("draft", "quotation", "confirmed", "in_progress", "completed", "cancelled")


class Job(PrimaryExternalLink, Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    location_in_venue: Mapped[str] = mapped_column(String(255), nullable=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id", ondelete="SET NULL"), nullable=True, index=True)
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True, name="customer_name")
    venue_name: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="draft", index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    # The site whose stock supplies this job. Empty: the default site.
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=True)
    sales_price: Mapped[float] = mapped_column(Numeric(10, 2), nullable=True)
    invoice_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    invoice_paid_at: Mapped[date] = mapped_column(Date, nullable=True)
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    external_origin: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)

    # Last time someone made a quote for the job; newer than quote_synced_at means Twenty has an old one.
    quote_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quote_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Bumped on every ORM update; the Twenty outbound sync reads only records changed since its last run.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, server_default=func.now()
    )

    # New Company/Person FKs (Phase 1 of entity split)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id", ondelete="SET NULL"), nullable=True, index=True)

    owner: Mapped["User"] = relationship(back_populates="jobs")
    project: Mapped["Project"] = relationship(back_populates="jobs")
    company: Mapped["Company | None"] = relationship("Company", back_populates="jobs")
    contact_person: Mapped["Person | None"] = relationship("Person", foreign_keys=[contact_person_id])
    venue: Mapped["Venue"] = relationship(back_populates="jobs")
    requirements: Mapped[list["JobRequirement"]] = relationship(back_populates="job", cascade="all,delete")
    crew_requirements: Mapped[list["JobCrewRequirement"]] = relationship(
        back_populates="job", cascade="all,delete"
    )
    transactions: Mapped[list["FinancialTransaction"]] = relationship(back_populates="job")
    external_links: Mapped[list["JobExternalLink"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobExternalLink.source"
    )
    links: Mapped[list["ExternalLink"]] = relationship(
        "ExternalLink",
        primaryjoin="and_(Job.id == foreign(ExternalLink.entity_id), ExternalLink.entity_type == 'job')",
        viewonly=True,
        order_by="ExternalLink.system",
        lazy="selectin",
    )

    @property
    def productionplanner_project_id(self) -> str | None:
        """The job's ProductionPlanner project, from its external link."""
        from app.domain.integrations.links import linked_id

        return linked_id(self, "productionplanner")

    @property
    def linked_records(self) -> list[dict]:
        """Every external id of this job in one list (see integrations/links.py)."""
        from app.domain.integrations.links import unified_job_links

        return unified_job_links(self)


# external_source/external_reference on Job belong to the integrations this app runs
# itself (Twenty sync, partner subrentals) and are never written through the API.
SYSTEM_EXTERNAL_SOURCES = frozenset({"twenty", "stockwire_subrental"})


class JobExternalLink(Base):
    """A job's id in another app (e.g. Stagewire), so that app can find the job again.

    One link per app per job, and an app's id points at one job at most. Kept apart
    from Job.external_source/external_reference so an app link and a Twenty link do
    not overwrite each other.
    """

    __tablename__ = "job_external_links"
    __table_args__ = (
        UniqueConstraint("source", "reference", name="uq_job_external_links_source_reference"),
        UniqueConstraint("job_id", "source", name="uq_job_external_links_job_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(80))
    reference: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[Job] = relationship(back_populates="external_links")


class JobRequirement(Base):
    __tablename__ = "job_requirements"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True)
    vendor_product_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("vendor_products.id", ondelete="SET NULL"), nullable=True, index=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    quantity_required: Mapped[int] = mapped_column(default=1)
    quantity_picked: Mapped[int] = mapped_column(default=0)
    is_scannable: Mapped[bool] = mapped_column(default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=True)
    # Free-form label for the requirement (e.g. Stagewire gear line label).
    label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Who owns the line. "manual" rows belong to an editor in this app; "external"
    # rows were pushed by an integration (Stagewire) through the API. Bulk saves from
    # a stale UI may omit external rows, so the server keeps them even when absent
    # from the submitted list (a human's rows still follow the submitted list).
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="manual", server_default="manual"
    )
    # Historical owner snapshot: the effective owner (crew member) of the linked
    # product at the time this requirement was last saved. Captured so completed
    # jobs keep their original ownership attribution even if ownership changes later.
    snapshot_owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )

    job: Mapped[Job] = relationship(back_populates="requirements")
    product: Mapped["Product"] = relationship(back_populates="requirements", overlaps="requirements")
    vendor_product: Mapped["VendorProduct | None"] = relationship("VendorProduct", back_populates="job_requirements")
    snapshot_owner: Mapped["CrewMember | None"] = relationship(
        "CrewMember", foreign_keys=[snapshot_owner_crew_id]
    )


class PartnerSubrentalRequest(Base):
    __tablename__ = "partner_subrental_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(36), unique=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    partner_instance_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    remote_job_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    items: Mapped[list["PartnerSubrentalItem"]] = relationship(
        back_populates="request", cascade="all,delete-orphan"
    )
    job: Mapped["Job"] = relationship()


class PartnerSubrentalItem(Base):
    __tablename__ = "partner_subrental_items"
    __table_args__ = (
        UniqueConstraint("request_id", "product_id", name="uq_partner_subrental_item_product"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("partner_subrental_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    remote_product_sku: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)

    request: Mapped["PartnerSubrentalRequest"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()


# What can go wrong with a line when gear comes back from a job.
RETURN_EXCEPTION_KINDS: tuple[str, ...] = (
    "missing",  # did not come back; a follow-up until found or written off
    "damaged",  # came back with a defect (a defect report holds the details)
    "consumed",  # bulk consumable used up on the job
    "partner_return",  # sub-rented units handed back to the supplier from the job
    "return_later",  # still out when the job was closed; expected back later
)
# Kinds that stay on the follow-up list until resolved.
FOLLOW_UP_KINDS = frozenset({"missing", "return_later"})
RETURN_EXCEPTION_RESOLUTIONS: tuple[str, ...] = ("found", "returned", "written_off", "missing")


class ReturnException(Base):
    """One exception noted while checking a job's gear back in.

    ``missing`` and ``return_later`` rows are open follow-ups until
    ``resolved_at`` is set; the other kinds are a record and are created resolved.
    """

    __tablename__ = "return_exceptions"
    __table_args__ = (
        CheckConstraint(
            "kind IN (" + ", ".join(f"'{value}'" for value in RETURN_EXCEPTION_KINDS) + ")",
            name="ck_return_exceptions_kind",
        ),
        CheckConstraint("quantity > 0", name="ck_return_exceptions_quantity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Bulk units: whose they are, null for the product owner's.
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    defect_report_id: Mapped[int | None] = mapped_column(
        ForeignKey("defect_reports.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    resolution: Mapped[str | None] = mapped_column(String(20), nullable=True)
    resolved_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # When the overdue reminder went out (sent once per follow-up).
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The optional charge-back to the customer (a job transaction) for a lost or damaged item.
    charge_transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("financial_transactions.id", ondelete="SET NULL"), nullable=True
    )

    job: Mapped["Job"] = relationship()


class JobCaseItem(Base):
    """Which case something was packed in for a job (see jobs/case_packing.py).

    One row for each device scanned out on the job; an empty ``case_device_id`` means that it
    is packed loose. Units without device rows (bulk and sub-rental) have a row for each case
    they are in, with a quantity. What a case normally holds is ``Device.case_device_id``, and
    packing for a job never changes that.
    """

    __tablename__ = "job_case_items"
    __table_args__ = (
        UniqueConstraint("job_id", "device_id", name="uq_job_case_items_job_device"),
        Index(
            "uq_job_case_items_job_case_product",
            "job_id",
            "case_device_id",
            "product_id",
            unique=True,
            postgresql_where=text("device_id IS NULL"),
            sqlite_where=text("device_id IS NULL"),
        ),
        CheckConstraint("quantity > 0", name="ck_job_case_items_quantity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    case_device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), nullable=True, index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    packed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    packed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


@event.listens_for(Session, "before_flush")
def _capture_requirement_owner_snapshot(session, flush_context, instances):
    """Snapshot the linked product's owner onto each requirement at save time.

    JobRequirement is product-scoped (not device-scoped), so the historical owner
    recorded here is the product's effective owner. Capturing it at flush time keeps
    completed jobs' ownership attribution accurate even after product ownership
    changes later.
    """

    from app.domain.inventory.models import Product

    for obj in session.new | session.dirty:
        if not isinstance(obj, JobRequirement) or obj.product_id is None:
            continue
        product = session.get(Product, obj.product_id)
        snapshot = product.owner_crew_id if product is not None else None
        if obj.snapshot_owner_crew_id != snapshot:
            obj.snapshot_owner_crew_id = snapshot


class PackedItem(Base):
    """Gear that lies in a case, or is set aside, in the warehouse for a job (see jobs/prepacking.py).

    What is out on a job is never here: see :class:`JobCaseItem` for that. ``state`` is

    * ``prepacked``: packed for the job and not loaded yet. When the job is closed or deleted,
      it is to be unpacked.
    * ``unloaded``: came back from the job in a case, and is not unpacked yet.
    * ``taken``: a note for the job that somebody took this for ``taken_by_job_id``.

    A device has at most one row, notes aside. Counted units have left their shelf
    (``from_zone_id``), and are in no stock level while they are here.
    """

    __tablename__ = "packed_items"
    __table_args__ = (
        Index(
            "uq_packed_items_device",
            "device_id",
            unique=True,
            postgresql_where=text("state <> 'taken'"),
            sqlite_where=text("state <> 'taken'"),
        ),
        CheckConstraint("quantity > 0", name="ck_packed_items_quantity"),
        CheckConstraint("state IN ('prepacked', 'unloaded', 'taken')", name="ck_packed_items_state"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Kept when the job is deleted: the units in the case still have to go back to a shelf.
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    # The case it is in. Null is loose.
    case_device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Null for units without device rows (counted stock and sub-rentals).
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), nullable=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # Counted units: whose they are, as on a stock level, and the shelf they belong on.
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    from_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Where it stands until it is loaded. Not where it belongs: that is the device's location.
    waiting_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True
    )
    taken_by_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    packed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    packed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobVehicleLoad(Base):
    """In which vehicle something of a job was loaded (see jobs/vehicle_loads.py).

    ``direction`` is ``out`` (from the warehouse) or ``home`` (at the venue). What is in a case goes
    with the outermost case, so only that one's row counts. Without a vehicle, an ``out`` row says
    nothing, and a ``home`` row says that it is no longer left at the venue.
    """

    __tablename__ = "job_vehicle_loads"
    __table_args__ = (
        UniqueConstraint("job_id", "direction", "device_id", name="uq_job_vehicle_loads_device"),
        CheckConstraint("quantity > 0", name="ck_job_vehicle_loads_quantity"),
        CheckConstraint("direction IN ('out', 'home')", name="ck_job_vehicle_loads_direction"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    vehicle_id: Mapped[int | None] = mapped_column(
        ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), nullable=True, index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    loaded_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
