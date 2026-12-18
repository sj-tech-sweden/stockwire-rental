"""The outbox: every committed change to a synced record leaves a row for its systems.

A session hook adds the rows while the change is flushed, so they are part of the same
transaction: a change that commits is queued, a change that rolls back is not. The
scheduler's outbound stage reads the rows instead of guessing from ``updated_at`` which
records changed (see ``auto_sync._outbox_stage``).

Changes that bypass the ORM (a bulk ``UPDATE`` statement) do not queue anything; the
stage's periodic sweep catches those.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, event, inspect, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# Columns whose change alone is no reason to send a record again: the timestamp, and what a
# push or an inbound sync itself writes (the link to the other system).
_LINK_COLUMNS = frozenset({"updated_at", "external_origin"})
_IGNORED_COLUMNS: dict[str, frozenset[str]] = {
    "company": _LINK_COLUMNS,
    "person": _LINK_COLUMNS,
    "job": _LINK_COLUMNS,
    "project": frozenset({"updated_at", "productionplanner_project_id", "productionplanner_create_progress"}),
}
# Columns of a company or venue that a project's ProductionPlanner payload shows.
_PROJECT_DEPENDENCY_COLUMNS = {
    "company": frozenset({"name"}),
    "venue": frozenset({"name", "address", "city", "country"}),
}


def retry_delay(attempts: int) -> timedelta:
    """How long to wait after the ``attempts``-th failed push of a record: a minute, doubling
    each time, up to six hours."""
    return min(timedelta(minutes=2 ** min(max(0, attempts - 1), 10)), timedelta(hours=6))


def queue_failure(db: Session, system: str, entity_type: str, entity_id: int, error: str | None) -> None:
    """Put a record whose push failed outside the outbox (in a sweep) into it, backing off,
    so its retries follow the same schedule as any other failed record. Commits."""
    from app.domain.integrations.models import IntegrationOutbox

    row = (
        db.query(IntegrationOutbox)
        .filter_by(system=system, entity_type=entity_type, entity_id=entity_id)
        .first()
    )
    if row is None:
        row = IntegrationOutbox(system=system, entity_type=entity_type, entity_id=entity_id, attempts=0)
        db.add(row)
    row.attempts += 1
    row.last_error = (error or "")[:500]
    row.next_attempt_at = datetime.now(UTC) + retry_delay(row.attempts)
    db.commit()


def _targets() -> dict[type, tuple[str, str]]:
    """Model -> (system, entity_type) it is queued for. Imported late: models import the db."""
    from app.domain.customers.models import Company, Person
    from app.domain.jobs.models import Job
    from app.domain.projects.models import Project

    return {
        Company: ("twenty", "company"),
        Person: ("twenty", "person"),
        Job: ("twenty", "job"),
        Project: ("productionplanner", "project"),
    }


def _changed_columns(obj: Any) -> set[str]:
    state = inspect(obj)
    return {attr.key for attr in state.mapper.column_attrs if state.attrs[attr.key].history.has_changes()}


def _upsert(conn, table, system: str, entity_type: str, entity_id: int) -> None:
    now = datetime.now(UTC)
    values = {
        "system": system,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "version": 1,
        "attempts": 0,
        "created_at": now,
        "updated_at": now,
    }
    if conn.dialect.name == "postgresql":
        stmt: Any = postgresql.insert(table).values(**values)
    elif conn.dialect.name == "sqlite":
        stmt = sqlite.insert(table).values(**values)
    else:  # pragma: no cover - the app runs on Postgres, tests on SQLite
        logger.warning("Outbox is not supported on the %s dialect", conn.dialect.name)
        return
    # One row per record: a change to an already queued record bumps its version, and an
    # earlier failure no longer counts against the new change.
    stmt = stmt.on_conflict_do_update(
        index_elements=["system", "entity_type", "entity_id"],
        set_={"version": table.c.version + 1, "attempts": 0, "last_error": None, "next_attempt_at": None, "updated_at": now},
    )
    conn.execute(stmt)


def _twenty_active(conn) -> bool:
    from app.domain.integrations.models import TwentyConfig

    row = conn.execute(select(TwentyConfig.is_active, TwentyConfig.api_key).limit(1)).first()
    return bool(row and row[0] and row[1])


_LINKED_TABLES = {
    "jobs": "job",
    "companies": "company",
    "persons": "person",
    "projects": "project",
    "products": "product",
}


def _drop_links(session: Session) -> None:
    """A deleted record takes its external links with it. Otherwise its ids would stay
    reserved and block the same external record from being linked to a new one."""
    from app.domain.integrations.models import ExternalLink

    doomed: dict[str, list[int]] = {}
    for obj in session.deleted:
        entity_type = _LINKED_TABLES.get(getattr(obj, "__tablename__", ""))
        if entity_type is not None and obj.id is not None:
            doomed.setdefault(entity_type, []).append(obj.id)
    if not doomed:
        return
    conn = session.connection()
    with conn.begin_nested():
        for entity_type, ids in doomed.items():
            conn.execute(
                delete(ExternalLink.__table__).where(
                    ExternalLink.__table__.c.entity_type == entity_type,
                    ExternalLink.__table__.c.entity_id.in_(ids),
                )
            )


def _after_flush(session: Session, flush_context: Any) -> None:
    try:
        _drop_links(session)
    except Exception:
        logger.exception("Could not remove the external links of deleted records")
    try:
        _queue_changes(session)
    except Exception:
        # Queueing must never break the user's own save; the sweep catches what this missed.
        logger.exception("Could not queue changes in the integration outbox")


def _queue_changes(session: Session) -> None:
    if not (session.new or session.dirty or session.deleted):
        return
    targets = _targets()
    from app.domain.customers.models import Company
    from app.domain.integrations.models import IntegrationOutbox
    from app.domain.projects.models import Project
    from app.domain.venues.models import Venue

    queued: set[tuple[str, str, int]] = set()
    removed: set[tuple[str, str, int]] = set()
    dependency_changes: list[tuple[str, int]] = []

    def queue_project(project: Any) -> None:
        if project.productionplanner_auto_sync:
            queued.add(("productionplanner", "project", project.id))

    for obj in session.new:
        target = targets.get(type(obj))
        if target is None:
            continue
        if isinstance(obj, Project):
            queue_project(obj)
        else:
            queued.add((*target, obj.id))
    for obj in session.dirty:
        kind = type(obj)
        if kind not in targets and kind not in (Venue,):
            continue
        if not session.is_modified(obj, include_collections=False):
            continue
        changed = _changed_columns(obj)
        if kind in targets:
            system, entity_type = targets[kind]
            if changed - _IGNORED_COLUMNS[entity_type]:
                if isinstance(obj, Project):
                    queue_project(obj)
                    if "productionplanner_auto_sync" in changed and not obj.productionplanner_auto_sync:
                        removed.add((system, entity_type, obj.id))
                else:
                    queued.add((system, entity_type, obj.id))
        if kind is Company and changed & _PROJECT_DEPENDENCY_COLUMNS["company"]:
            dependency_changes.append(("company", obj.id))
        if kind is Venue and changed & _PROJECT_DEPENDENCY_COLUMNS["venue"]:
            dependency_changes.append(("venue", obj.id))
    for obj in session.deleted:
        target = targets.get(type(obj))
        if target is not None and obj.id is not None:
            removed.add((*target, obj.id))

    conn = session.connection()
    table = IntegrationOutbox.__table__
    # A system that is not set up would never read its rows, so nothing is queued for it. The
    # sweep reads what changed while it was off when it is switched on.
    if not _twenty_active(conn):
        queued = {item for item in queued if item[0] != "twenty"}
    # In a savepoint: if the queue write fails (say the table is missing before a migration ran),
    # only it is undone and the user's own save goes through.
    with conn.begin_nested():
        # A project's payload shows its customer's and venue's name: queue the projects too.
        for kind, entity_id in dependency_changes:
            column = Project.company_id if kind == "company" else Project.venue_id
            rows = conn.execute(
                select(Project.id).where(column == entity_id, Project.productionplanner_auto_sync.is_(True))
            )
            queued.update(("productionplanner", "project", row[0]) for row in rows)
        for system, entity_type, entity_id in sorted(queued - removed):
            _upsert(conn, table, system, entity_type, entity_id)
        for system, entity_type, entity_id in removed:
            conn.execute(
                delete(table).where(
                    table.c.system == system, table.c.entity_type == entity_type, table.c.entity_id == entity_id
                )
            )


def register() -> None:
    """Start queueing changes for every session. Safe to call more than once."""
    if not event.contains(Session, "after_flush", _after_flush):
        event.listen(Session, "after_flush", _after_flush)
