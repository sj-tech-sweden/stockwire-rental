from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TwentyConfig(Base):
    __tablename__ = "twenty_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    api_key: Mapped[str] = mapped_column(Text)
    base_url: Mapped[str] = mapped_column(String(500), default="https://api.twenty.com")
    workspace_id: Mapped[str] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    sync_interval_minutes: Mapped[int] = mapped_column(Integer, default=0)
    webhook_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    schema_provisioned: Mapped[bool] = mapped_column(Boolean, default=False)
    # When the last outbound run that finished without errors started. Only records
    # changed since then are read on the next run.
    outbound_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class TwentySyncLog(Base):
    __tablename__ = "twenty_sync_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    direction: Mapped[str] = mapped_column(String(20), index=True)  # "outbound" or "inbound"
    entity_type: Mapped[str] = mapped_column(String(50), index=True)  # "customer", "job", "company", "person", "opportunity"
    entity_id: Mapped[int] = mapped_column(Integer, nullable=True, index=True)
    twenty_id: Mapped[str] = mapped_column(String(100), nullable=True, index=True)
    operation: Mapped[str] = mapped_column(String(20))  # "create", "update", "delete"
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # "pending", "success", "failed"
    error_message: Mapped[str] = mapped_column(Text, nullable=True)
    payload: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class IntegrationSyncLog(Base):
    """One row per sync attempt, for every connector. ``system`` says which one:
    twenty, productionplanner, eventory, partner, vendor_catalog, fx. Replaces
    TwentySyncLog for new writes; that table keeps the rows written before."""

    __tablename__ = "integration_sync_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    system: Mapped[str] = mapped_column(String(40), index=True)
    direction: Mapped[str] = mapped_column(String(20), index=True)  # "outbound" or "inbound"
    entity_type: Mapped[str] = mapped_column(String(50), index=True)  # "company", "person", "job", "project", ...
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    operation: Mapped[str] = mapped_column(String(20))  # "create", "update", "delete"
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # "pending", "success", "failed"
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class ExternalLink(Base):
    """One record's id in an external system: a job's Twenty opportunity, a
    company's Twenty id, a project's ProductionPlanner project, and so on.

    One row per (entity, system, instance). ``instance_id`` is "" for systems with
    one instance, a sub-role such as "rental", or the instance id for multi-instance
    systems (Eventory). ``last_hash`` is the hash of the mapped fields as they were
    last synced, so an unchanged record is not pushed again.
    """

    __tablename__ = "external_links"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id", "system", "instance_id", name="uq_external_links_entity"),
        UniqueConstraint("system", "instance_id", "entity_type", "external_id", name="uq_external_links_external"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(40), index=True)  # job, company, person, product, project
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    system: Mapped[str] = mapped_column(String(40), index=True)  # twenty, productionplanner, eventory, ...
    instance_id: Mapped[str] = mapped_column(String(100), default="", server_default="")
    external_id: Mapped[str] = mapped_column(String(255))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # JSON of the shared fields as both sides last agreed on them (the base of a three-way
    # merge, see integrations/merge.py). None for links made before it was kept.
    last_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class IntegrationOutbox(Base):
    """A change waiting to be sent to one external system.

    A row is written in the same transaction as the change it describes (see
    ``integrations/outbox.py``), so a committed change is never missed and a rolled back
    one leaves nothing. There is at most one row per (system, entity_type, entity_id): a
    record changed again while a row is pending bumps ``version`` instead of adding a
    row. The sender deletes the row only if ``version`` is still the one it read, so a
    change made during a push is sent by the next run.
    """

    __tablename__ = "integration_outbox"
    __table_args__ = (
        UniqueConstraint("system", "entity_type", "entity_id", name="uq_integration_outbox_record"),
        Index("ix_integration_outbox_queue", "system", "entity_type", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    system: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # A failed push is not tried again before this time (None: try on the next run).
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
