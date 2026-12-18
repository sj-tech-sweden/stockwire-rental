"""Background scheduler for periodic Twenty CRM auto-sync."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import or_

from app.domain.integrations.job_runner import run_job
from app.domain.integrations.links import linked_to

logger = logging.getLogger(__name__)

_scheduler_thread: threading.Thread | None = None
_stop_event: threading.Event = threading.Event()
_lock = threading.Lock()

# How often the scheduler wakes up to check whether a sync is due (seconds)
_CHECK_INTERVAL_SECONDS = 60


def _run_twenty_sync_now(*, raise_errors: bool = False) -> None:
    """Execute a full Two-way Twenty CRM sync in the current thread.

    The scheduler passes raise_errors=True so the job runner can count the failure.
    """
    from app.db.session import SessionLocal
    from app.domain.integrations.models import TwentyConfig
    from app.domain.integrations.twenty_client import TwentyClient

    db = SessionLocal()
    try:
        config = db.query(TwentyConfig).first()
        if not config or not config.is_active or not config.api_key:
            return

        client = TwentyClient(api_key=config.api_key, base_url=config.base_url)

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_do_sync(db, client))
        finally:
            loop.close()
    except Exception:
        logger.exception("Twenty auto-sync failed")
        if raise_errors:
            raise
    finally:
        db.close()


async def _drain_twenty_outbox(db, client) -> tuple[int, int]:
    from app.domain.integrations.connectors.twenty import TwentyConnector

    connector = TwentyConnector(client)
    pushed = failed = 0
    for entity_type in connector.entity_types:
        stage_pushed, stage_failed = await _outbox_stage(db, connector, entity_type)
        pushed += stage_pushed
        failed += stage_failed
    return pushed, failed


def _run_twenty_outbox() -> None:
    """Push what changed in Stockwire to Twenty, every scheduler tick while Twenty is active.

    Request handlers only write the change (the outbox row is part of that transaction);
    this job sends it. It does not depend on ``sync_interval_minutes``, which only paces
    the full two-way sync. Raises when a push failed so the job runner backs off.
    """
    from app.db.session import SessionLocal
    from app.domain.integrations.models import IntegrationOutbox, TwentyConfig
    from app.domain.integrations.twenty_client import TwentyClient

    db = SessionLocal()
    try:
        config = db.query(TwentyConfig).first()
        if not config or not config.is_active or not config.api_key:
            return
        if not db.query(IntegrationOutbox.id).filter(IntegrationOutbox.system == "twenty").first():
            return
        client = TwentyClient(api_key=config.api_key, base_url=config.base_url)
        loop = asyncio.new_event_loop()
        try:
            _, failed = loop.run_until_complete(_drain_twenty_outbox(db, client))
        finally:
            loop.close()
        if failed:
            raise RuntimeError(f"Twenty outbox: {failed} record(s) failed")
    finally:
        db.close()


# How often the outbound sweep runs next to the outbox, and how far before the last one it reads.
_OUTBOUND_SWEEP_INTERVAL = timedelta(hours=24)
_OUTBOUND_SWEEP_OVERLAP = timedelta(hours=1)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


STAGE_LABELS = {"company": "companies", "person": "persons", "job": "jobs"}


def _log_outbound(db, system, entity_type, entity_id, operation, external_id, error=None) -> None:
    """One outbound row in the shared sync log. The caller commits."""
    from app.domain.integrations import sync_log

    ok = error is None and bool(external_id)
    sync_log.record(
        db,
        system,
        direction="outbound",
        entity_type=entity_type,
        entity_id=entity_id,
        external_id=external_id,
        operation=operation,
        status=sync_log.SUCCESS if ok else sync_log.FAILED,
        error_message=None if ok else (error or f"{system} returned no id")[:500],
    )


def _log_failure_once(db, system, entity_type, entity_id, operation, error) -> None:
    """Log a failed push unless the latest row for this record is the same failure, so a
    record that keeps failing every run does not grow the log. Never raises: a broken
    log write must not stop the other records."""
    from app.domain.integrations.models import IntegrationSyncLog

    try:
        last = (
            db.query(IntegrationSyncLog)
            .filter_by(system=system, entity_type=entity_type, entity_id=entity_id)
            .order_by(IntegrationSyncLog.id.desc())
            .first()
        )
        if last is not None and last.status == "failed" and last.error_message == error[:500]:
            return
        _log_outbound(db, system, entity_type, entity_id, operation, None, error=error)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Auto-sync: could not write the failure log for %s %s", entity_type, entity_id)


_PUSHED, _SKIPPED, _BUSY, _FAILED = "pushed", "skipped", "busy", "failed"


async def _sync_record(db, connector, entity_type: str, record) -> tuple[str, str | None]:
    """Push one record unless its payload is unchanged since the last successful push.

    Commits its own writes on success and rolls them back on failure, so the other
    records keep theirs. Returns (outcome, error): outcome is pushed, skipped (nothing
    changed), busy (another sync of the record is running) or failed.
    """
    from app.domain.integrations.connectors.base import SyncBusy
    from app.domain.integrations.links import get_link, payload_hash, record_sync, set_link

    system = connector.system
    stage_logs = not getattr(connector, "logs_itself", False)
    # record_id, not record.id: a rollback expires the record, and reloading it afterwards
    # could raise (the row deleted mid-run) and abort the whole stage.
    record_id = record.id
    operation = "create"
    try:
        current = payload_hash(connector.payload(entity_type, record))
        link = get_link(db, entity_type, record_id, system)
        if link is not None and link.last_hash == current:
            return _SKIPPED, None
        operation = "update" if link is not None else "create"
        external_id = await connector.push(db, entity_type, record)
        if external_id:
            link = set_link(db, entity_type, record_id, system, external_id)
            record_sync(link, payload_hash(connector.payload(entity_type, record)))
        if stage_logs and not external_id:
            # A connector that logs here must return an id; without one nothing is
            # linked, so this is a failure, not a push.
            raise RuntimeError(f"{system} returned no id")
        if stage_logs:
            _log_outbound(db, system, entity_type, record_id, operation, external_id)
        db.commit()
        return _PUSHED, None
    except SyncBusy:
        # Another sync of this record is running; the next run picks it up.
        db.rollback()
        return _BUSY, None
    except Exception as exc:
        db.rollback()
        error = getattr(exc, "message", str(exc))
        logger.exception("Auto-sync: failed to sync %s %s", entity_type, record_id)
        if stage_logs:
            _log_failure_once(db, system, entity_type, record_id, operation, error)
        return _FAILED, error


async def _outbound_stage(db, connector, entity_type: str, since, *, queue_failures: bool = False) -> tuple[int, int]:
    """Push the records of one type through ``connector`` that changed since ``since``
    (all of them when None). This reads ``updated_at``, so it is the sweep that backs up
    the outbox, not the way changes are normally found.

    A record is skipped when its payload hashes to the value stored after its last
    successful push. With ``queue_failures`` a record that fails is put in the outbox, so
    its retries back off like any other and the sweep does not have to be repeated.
    Returns (pushed, failed).
    """
    from app.domain.integrations.outbox import queue_failure
    from app.domain.integrations.sync_engine import SYNC_PAGE_SIZE

    model = connector.model(entity_type)
    scope = getattr(connector, "scope", None)

    pushed = 0
    failed = 0
    last_id = 0
    while True:
        query = db.query(model).filter(model.id > last_id)
        if scope is not None:
            query = scope(entity_type, query)
        if since is not None:
            query = query.filter(model.updated_at >= since)
        batch = query.order_by(model.id).limit(SYNC_PAGE_SIZE).all()
        if not batch:
            break
        waiting = _backing_off(db, connector.system, entity_type, [record.id for record in batch]) if queue_failures else set()
        for record in batch:
            last_id = record.id
            if last_id in waiting:
                continue  # failed lately: the outbox retries it when its backoff is over
            outcome, error = await _sync_record(db, connector, entity_type, record)
            if outcome == _PUSHED:
                pushed += 1
            elif outcome == _FAILED:
                failed += 1
                if queue_failures:
                    queue_failure(db, connector.system, entity_type, last_id, error)
        if len(batch) < SYNC_PAGE_SIZE:
            break
    return pushed, failed


def _backing_off(db, system: str, entity_type: str, entity_ids: list[int]) -> set[int]:
    """Which of these records have a failed push waiting out its backoff in the outbox."""
    from app.domain.integrations.models import IntegrationOutbox

    rows = db.query(IntegrationOutbox.entity_id).filter(
        IntegrationOutbox.system == system,
        IntegrationOutbox.entity_type == entity_type,
        IntegrationOutbox.entity_id.in_(entity_ids),
        IntegrationOutbox.next_attempt_at > datetime.now(UTC),
    )
    return {row[0] for row in rows}


def _record_failure(db, row_id: int, version: int, error: str | None) -> None:
    """Count a failed push and set when it may be tried again (see outbox.retry_delay)."""
    from app.domain.integrations.models import IntegrationOutbox
    from app.domain.integrations.outbox import retry_delay

    row = db.query(IntegrationOutbox).filter(
        IntegrationOutbox.id == row_id, IntegrationOutbox.version == version
    ).first()
    if row is None:  # changed or removed meanwhile: the new change is tried at once
        return
    row.attempts += 1
    row.last_error = (error or "")[:500]
    row.next_attempt_at = datetime.now(UTC) + retry_delay(row.attempts)
    db.commit()


async def _outbox_stage(db, connector, entity_type: str) -> tuple[int, int]:
    """Push the records of one type that have a row in the outbox for this connector.

    A row is removed once its record was pushed, found unchanged, or is gone or out of
    the connector's scope, but only if the record was not changed again meanwhile (the
    row's version). A failed push keeps the row, with the error, for the next run; a busy
    record keeps it untouched. Returns (pushed, failed).
    """
    from app.domain.integrations.models import IntegrationOutbox
    from app.domain.integrations.sync_engine import SYNC_PAGE_SIZE

    model = connector.model(entity_type)
    scope = getattr(connector, "scope", None)
    system = connector.system

    def finish(row_id: int, version: int) -> None:
        db.query(IntegrationOutbox).filter(
            IntegrationOutbox.id == row_id, IntegrationOutbox.version == version
        ).delete(synchronize_session=False)
        db.commit()

    now = datetime.now(UTC)
    pushed = 0
    failed = 0
    last_id = 0
    while True:
        rows = (
            db.query(IntegrationOutbox.id, IntegrationOutbox.entity_id, IntegrationOutbox.version)
            .filter(
                IntegrationOutbox.system == system,
                IntegrationOutbox.entity_type == entity_type,
                IntegrationOutbox.id > last_id,
                # A record that failed waits out its backoff; a new change clears it.
                or_(IntegrationOutbox.next_attempt_at.is_(None), IntegrationOutbox.next_attempt_at <= now),
            )
            .order_by(IntegrationOutbox.id)
            .limit(SYNC_PAGE_SIZE)
            .all()
        )
        if not rows:
            break
        for row_id, entity_id, version in rows:
            last_id = row_id
            query = db.query(model).filter(model.id == entity_id)
            if scope is not None:
                query = scope(entity_type, query)
            record = query.first()
            if record is None:
                finish(row_id, version)  # deleted, or no longer one this system syncs
                continue
            outcome, error = await _sync_record(db, connector, entity_type, record)
            if outcome == _FAILED:
                failed += 1
                _record_failure(db, row_id, version, error)
            elif outcome == _PUSHED or outcome == _SKIPPED:
                if outcome == _PUSHED:
                    pushed += 1
                finish(row_id, version)
        db.expire_all()
        if len(rows) < SYNC_PAGE_SIZE:
            break
    return pushed, failed


async def _do_sync(db, client) -> None:
    from app.domain.customers.models import Company, Person
    from app.domain.integrations.connectors.twenty import TwentyConnector
    from app.domain.integrations.models import TwentyConfig
    from app.domain.integrations.sync_engine import (
        SYNC_PAGE_SIZE,
        sync_company_inbound,
        sync_company_outbound,
        sync_job_inbound,
        sync_person_inbound,
        sync_person_outbound,
        sync_quotes_to_twenty,
    )

    run_started = datetime.now(UTC)
    config = db.query(TwentyConfig).first()
    swept_at = config.outbound_synced_at if config else None

    connector = TwentyConnector(client)
    # The outbox says what changed; the sweep (the first run, then daily) also reads what
    # changed outside the ORM, with an hour of overlap for transactions that commit late.
    sweep_due = swept_at is None or run_started - _aware(swept_at) >= _OUTBOUND_SWEEP_INTERVAL
    since = None if swept_at is None else _aware(swept_at) - _OUTBOUND_SWEEP_OVERLAP
    for entity_type in connector.entity_types:
        stage = STAGE_LABELS[entity_type]
        logger.info("Auto-sync stage: outbound %s (outbox%s)", stage, ", sweep" if sweep_due else "")
        pushed, failed = await _outbox_stage(db, connector, entity_type)
        if sweep_due:
            sweep_pushed, sweep_failed = await _outbound_stage(
                db, connector, entity_type, since, queue_failures=True
            )
            pushed += sweep_pushed
            failed += sweep_failed
        logger.info("Auto-sync stage complete: outbound %s (%d pushed, %d failed)", stage, pushed, failed)

    # A record that failed in the sweep is in the outbox now, retried with backoff, so the
    # sweep itself is done.
    if sweep_due and config is not None:
        config.outbound_synced_at = run_started
        db.commit()

    # Inbound: companies → Company entities
    logger.info("Auto-sync stage: inbound companies")
    offset = 0
    processed = 0
    while True:
        companies_data = await client.list_objects("companies", limit=SYNC_PAGE_SIZE, offset=offset)
        data_val = companies_data.get("data", [])
        if isinstance(data_val, list):
            companies = data_val
        else:
            companies = data_val.get("companies", {}).get("edges", [])
        if not companies:
            break
        for edge in companies:
            company = edge.get("node", edge)
            processed += 1
            try:
                created = await sync_company_inbound(db, client, company)
                if created:
                    try:
                        company_entity = db.query(Company).filter(
                            linked_to(Company, "company", "twenty", str(company.get("id"))),
                        ).first()
                        if company_entity:
                            await sync_company_outbound(db, client, company_entity, force=True)
                    except Exception:
                        logger.exception(
                            "Auto-sync: failed to write back stockwire fields for company %s",
                            company.get("id"),
                        )
                if processed % 10 == 0:
                    logger.info("Auto-sync inbound-company: %d processed", processed)
                    db.expire_all()
            except Exception:
                logger.exception("Auto-sync: failed inbound company %s", company.get("id"))
        if len(companies) < SYNC_PAGE_SIZE:
            break
        offset += SYNC_PAGE_SIZE
    db.commit()
    logger.info("Auto-sync stage complete: inbound companies (%d processed)", processed)

    # Inbound: people → Person entities
    logger.info("Auto-sync stage: inbound persons")
    offset = 0
    processed = 0
    while True:
        people_data = await client.list_objects("people", limit=SYNC_PAGE_SIZE, offset=offset)
        data_val = people_data.get("data", [])
        if isinstance(data_val, list):
            people = data_val
        else:
            people = data_val.get("people", {}).get("edges", [])
        if not people:
            break
        for edge in people:
            person = edge.get("node", edge)
            processed += 1
            try:
                created = await sync_person_inbound(db, client, person)
                if created:
                    try:
                        person_entity = db.query(Person).filter(
                            linked_to(Person, "person", "twenty", str(person.get("id"))),
                        ).first()
                        if person_entity:
                            await sync_person_outbound(db, client, person_entity, force=True)
                    except Exception:
                        logger.exception(
                            "Auto-sync: failed to write back stockwire fields for person %s",
                            person.get("id"),
                        )
                if processed % 10 == 0:
                    logger.info("Auto-sync inbound-person: %d processed", processed)
                    db.expire_all()
            except Exception:
                logger.exception("Auto-sync: failed inbound person %s", person.get("id"))
        if len(people) < SYNC_PAGE_SIZE:
            break
        offset += SYNC_PAGE_SIZE
    db.commit()
    logger.info("Auto-sync stage complete: inbound persons (%d processed)", processed)

    # Inbound: opportunities → jobs (only update existing Stockwire jobs)
    logger.info("Auto-sync stage: inbound jobs")
    offset = 0
    processed = 0
    while True:
        opps_data = await client.list_objects("opportunities", limit=SYNC_PAGE_SIZE, offset=offset)
        data_val = opps_data.get("data", [])
        if isinstance(data_val, list):
            opps = data_val
        else:
            opps = data_val.get("opportunities", {}).get("edges", [])
        if not opps:
            break
        for edge in opps:
            opp = edge.get("node", edge)
            processed += 1
            try:
                updated = await sync_job_inbound(db, client, opp)
                if processed % 10 == 0:
                    logger.info("Auto-sync inbound-job: %d processed (updated=%s)", processed, updated)
                    db.expire_all()
            except Exception:
                logger.exception("Auto-sync: failed inbound opportunity %s", opp.get("id"))
        if len(opps) < SYNC_PAGE_SIZE:
            break
        offset += SYNC_PAGE_SIZE
    db.commit()
    logger.info("Auto-sync stage complete: inbound jobs (%d processed)", processed)

    # Outbound: quotes → Twenty opportunity notes
    logger.info("Auto-sync stage: outbound quotes")
    try:
        quote_results = await sync_quotes_to_twenty(db, client)
        synced = sum(1 for r in quote_results if r.get("synced"))
        logger.info("Auto-sync stage complete: outbound quotes (%d synced of %d)", synced, len(quote_results))
    except Exception:
        logger.exception("Auto-sync: failed to sync quotes")


def _run_partner_catalog_syncs() -> None:
    from app.domain.partners.sync import run_due_catalog_syncs

    run_due_catalog_syncs()


def _run_eventory_syncs() -> None:
    """Start the Eventory instances whose automatic sync is due.

    A sync can take minutes (one request per rental), so each runs in its own thread and
    this returns at once; the scheduler loop keeps serving the other jobs. An instance is
    claimed before its thread starts, so a manual sync or another worker's run is not
    doubled.
    """
    from app.db.session import SessionLocal
    from app.domain.integrations.eventory.sync import claim_sync, due_instance_ids, run_sync_in_background

    db = SessionLocal()
    try:
        for instance_id in due_instance_ids(db):
            try:
                if not claim_sync(db, instance_id, respect_stored_flag=True):
                    continue
            except Exception:
                logger.exception("Eventory auto-sync: could not start %s", instance_id)
                db.rollback()
                continue
            logger.info("Eventory auto-sync: starting %s", instance_id)
            threading.Thread(
                target=run_sync_in_background, args=(instance_id,), name=f"eventory-sync-{instance_id}", daemon=True
            ).start()
    finally:
        db.close()


def _run_fx_refresh() -> None:
    from app.domain.purchasing.fx_sync import run_fx_refresh_if_due

    run_fx_refresh_if_due()


def _run_return_reminders() -> None:
    from app.domain.jobs.returns import run_overdue_reminders

    run_overdue_reminders()


def _scheduler_loop() -> None:
    """Every worker runs this loop; job_runner makes each job run on one worker at a time."""
    logger.info("Periodic integration scheduler started")
    while not _stop_event.is_set():
        for name, job in (
            ("twenty-outbox", _run_twenty_outbox),
            ("twenty-sync", _check_and_sync),
            ("productionplanner-sync", _run_productionplanner_sync),
            ("vendor-catalog", _run_vendor_catalog_sync),
            ("partner-catalog", _run_partner_catalog_syncs),
            ("eventory-sync", _run_eventory_syncs),
            ("fx-rates", _run_fx_refresh),
            ("return-reminders", _run_return_reminders),
        ):
            run_job(name, job)
        _stop_event.wait(timeout=_CHECK_INTERVAL_SECONDS)
    logger.info("Periodic integration scheduler stopped")


_PRODUCTIONPLANNER_SYNC_INTERVAL_SECONDS = 300
# When the job last finished a run; a holder instead of a module global that is rebound.
_productionplanner_state: dict[str, float | None] = {"last_run": None, "last_sweep": None}


async def _push_productionplanner_projects(db, client) -> tuple[int, int]:
    import time

    from app.domain.integrations.connectors.productionplanner import ProductionPlannerConnector

    connector = ProductionPlannerConnector(client)
    pushed = failed = 0
    for entity_type in connector.entity_types:
        # The outbox names the projects that changed, including those whose customer or
        # venue name changed. Once a day every opted-in project is read too, the payload
        # hash deciding what is pushed, to catch changes made outside the ORM and the
        # projects that were opted in before the outbox existed.
        stage_pushed, stage_failed = await _outbox_stage(db, connector, entity_type)
        pushed += stage_pushed
        failed += stage_failed
        now = time.monotonic()
        last_sweep = _productionplanner_state["last_sweep"]
        if last_sweep is None or now - last_sweep >= _OUTBOUND_SWEEP_INTERVAL.total_seconds():
            stage_pushed, stage_failed = await _outbound_stage(db, connector, entity_type, None, queue_failures=True)
            pushed += stage_pushed
            failed += stage_failed
            # Failures are in the outbox now, retried with backoff: the sweep is done.
            _productionplanner_state["last_sweep"] = now
    return pushed, failed


def _run_productionplanner_sync() -> None:
    """Push the projects that have ProductionPlanner auto-sync on, when the integration
    is enabled. Runs at most every few minutes; raises when a push failed so the job
    runner backs off."""
    import time

    from app.db.session import SessionLocal
    from app.domain.projects.models import Project
    from app.domain.projects.router import _get_productionplanner_client
    from app.domain.realtime.events import emit_realtime_event

    last_run = _productionplanner_state["last_run"]
    if last_run is not None and time.monotonic() - last_run < _PRODUCTIONPLANNER_SYNC_INTERVAL_SECONDS:
        return
    db = SessionLocal()
    try:
        if not db.query(Project.id).filter(Project.productionplanner_auto_sync.is_(True)).first():
            _productionplanner_state["last_run"] = time.monotonic()
            return
        loop = asyncio.new_event_loop()
        try:
            client = loop.run_until_complete(_get_productionplanner_client(db))
            if client is None or not client.api_key:
                _productionplanner_state["last_run"] = time.monotonic()
                return
            pushed, failed = loop.run_until_complete(_push_productionplanner_projects(db, client))
        finally:
            loop.close()
        if pushed:
            emit_realtime_event("projects.updated", {"entity": "project", "action": "sync"})
        if failed:
            # Leave the timestamp alone so the job runner's backoff decides the retry.
            raise RuntimeError(f"ProductionPlanner auto-sync: {failed} project(s) failed")
        _productionplanner_state["last_run"] = time.monotonic()
    finally:
        db.close()


def _run_vendor_catalog_sync() -> None:
    """Sync each enabled vendor-catalog source whose auto-sync interval elapsed.

    A source auto-syncs when ``enabled`` is true and ``auto_sync_interval`` (minutes)
    is greater than zero. On success the source's ``last_synced_at`` is refreshed; on
    failure the error is recorded on the source and staff are notified.
    """
    from app.db.session import SessionLocal
    from app.domain.inventory.vendor_catalog import get_plugin, upsert_vendor_products
    from app.domain.inventory.vendor_router import _read_sources, _update_source_synced_at

    db = SessionLocal()
    try:
        sources = _read_sources(db)
        now = datetime.now(UTC)
        for source in sources:
            if not source.get("enabled", True):
                continue
            interval = source.get("auto_sync_interval") or 0
            if interval <= 0:
                continue

            last = source.get("last_synced_at")
            last_dt = None
            if last:
                try:
                    last_dt = datetime.fromisoformat(last)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=UTC)
                except (ValueError, TypeError):
                    last_dt = None
            if last_dt is not None and (now - last_dt) < timedelta(minutes=interval):
                continue

            try:
                plugin = get_plugin(
                    source["plugin_id"],
                    source.get("field_map") or {},
                    source.get("config") or {},
                )
                records = plugin.run()
                result = upsert_vendor_products(
                    db,
                    records,
                    source.get("vendor_id"),
                    source_plugin=source.get("plugin_id"),
                )
                _update_source_synced_at(db, source["id"], records=result)
                logger.info(
                    "Vendor catalog auto-sync: source %s synced (%d created, %d updated)",
                    source.get("name"),
                    result.get("created", 0),
                    result.get("updated", 0),
                )
            except Exception as exc:
                logger.exception(
                    "Vendor catalog auto-sync failed for source %s (%s)",
                    source.get("id"),
                    source.get("name"),
                )
                _notify_vendor_sync_failure(db, source, exc)
    finally:
        db.close()


def _notify_vendor_sync_failure(db, source: dict, exc: Exception) -> None:
    """Record the failure on the source and notify staff via the notification system."""
    from app.domain.auth.models import User
    from app.domain.integrations import sync_log
    from app.domain.inventory.vendor_router import _read_sources, _write_sources
    from app.domain.notifications.service import send_notification

    error_msg = str(exc)
    now_iso = datetime.now(UTC).isoformat()
    sync_log.record_run("vendor_catalog", "catalog", ok=False, external_id=str(source.get("id")), error=error_msg)

    # Throttle retries by touching last_synced_at and surface the error on the source.
    sources = _read_sources(db)
    for s in sources:
        if s.get("id") == source.get("id"):
            s["last_synced_at"] = now_iso
            s["last_auto_sync_error"] = error_msg
            s["last_auto_sync_failed_at"] = now_iso
            break
    else:
        sources.append(
            {
                "id": source.get("id"),
                "last_synced_at": now_iso,
                "last_auto_sync_error": error_msg,
                "last_auto_sync_failed_at": now_iso,
            }
        )
    _write_sources(db, sources)

    admin = db.query(User).filter(User.is_admin.is_(True)).order_by(User.id).first()
    if admin is None:
        return
    try:
        send_notification(
            db,
            {
                "template_key": "vendor_catalog_sync_failed",
                "recipient_type": "staff",
                "recipient_id": admin.id,
                "channel": "both",
                "event_type": "vendor_catalog_sync_failed",
                "context": {
                    "source_name": source.get("name", "Unknown source"),
                    "error": error_msg,
                },
            },
        )
    except Exception:
        logger.exception("Failed to send vendor sync failure notification")


def _check_and_sync() -> None:
    """Check whether a periodic sync is due and run it if so."""
    from app.db.session import SessionLocal
    from app.domain.integrations import sync_log
    from app.domain.integrations.models import TwentyConfig

    db = SessionLocal()
    try:
        config = db.query(TwentyConfig).first()
        if not config or not config.is_active:
            return
        interval = config.sync_interval_minutes or 0
        if interval <= 0:
            return

        last_log = sync_log.last_success(db, "twenty")

        now = datetime.now(timezone.utc)
        if last_log is None:
            # No successful sync yet – use config creation time as reference
            reference = config.created_at
        else:
            reference = last_log.created_at

        # Ensure reference is timezone-aware
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)

        next_sync = reference + timedelta(minutes=interval)
        if now >= next_sync:
            logger.info("Twenty CRM auto-sync: interval elapsed, running sync now")
            _run_twenty_sync_now(raise_errors=True)
    finally:
        db.close()


def start_twenty_auto_sync() -> None:
    """Start the background periodic-sync scheduler thread."""
    global _scheduler_thread

    with _lock:
        if _scheduler_thread is not None and _scheduler_thread.is_alive():
            return
        _stop_event.clear()
        _scheduler_thread = threading.Thread(
            target=_scheduler_loop,
            name="twenty-auto-sync",
            daemon=True,
        )
        _scheduler_thread.start()


def stop_twenty_auto_sync() -> None:
    """Signal the scheduler to stop and wait for it to finish."""
    global _scheduler_thread

    with _lock:
        _stop_event.set()
        thread = _scheduler_thread
        _scheduler_thread = None

    if thread is not None:
        thread.join(timeout=5)
