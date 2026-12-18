"""Writes and reads the sync log of every connector (see IntegrationSyncLog)."""

from __future__ import annotations

import logging

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.domain.integrations.models import IntegrationSyncLog

logger = logging.getLogger(__name__)

SUCCESS = "success"
FAILED = "failed"


def record(
    db: Session,
    system: str,
    *,
    direction: str,
    entity_type: str,
    operation: str,
    status: str,
    entity_id: int | None = None,
    external_id: str | None = None,
    error_message: str | None = None,
    payload: str | None = None,
) -> IntegrationSyncLog:
    """Add a log row to the caller's transaction. The caller commits."""
    row = IntegrationSyncLog(
        system=system,
        direction=direction,
        entity_type=entity_type,
        entity_id=entity_id,
        external_id=external_id,
        operation=operation,
        status=status,
        error_message=error_message,
        payload=payload,
    )
    db.add(row)
    return row


def record_run(
    system: str,
    entity_type: str,
    *,
    ok: bool,
    external_id: str | None = None,
    operation: str = "update",
    error: str | None = None,
    payload: dict | None = None,
) -> None:
    """Log one whole run of a job that has no per-record rows (a catalog or rate sync).

    Written in its own session, so it never commits or rolls back the caller's work, and a
    failure to log is only logged.
    """
    import json

    from app.db import session as db_session_module  # looked up at call time so it can be rebound

    try:
        db = db_session_module.SessionLocal()
        try:
            record(
                db,
                system,
                direction="inbound",
                entity_type=entity_type,
                operation=operation,
                status=SUCCESS if ok else FAILED,
                external_id=external_id,
                error_message=None if ok else (error or "failed")[:500],
                payload=json.dumps(payload, default=str) if payload else None,
            )
            if system in RUN_LOG_SYSTEMS:
                _prune_runs(db, system)
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.exception("Could not write the %s sync log", system)


# Systems logged once per run (not per record). A catalog or rate run repeats all year, so
# their old rows are dropped to keep the log, and the screen's counts, small.
RUN_LOG_SYSTEMS = ("vendor_catalog", "fx")
RUN_LOG_KEEP_DAYS = 90


def _prune_runs(db: Session, system: str) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=RUN_LOG_KEEP_DAYS)
    db.execute(
        delete(IntegrationSyncLog).where(IntegrationSyncLog.system == system, IntegrationSyncLog.created_at < cutoff)
    )


def systems_summary(db: Session) -> list[dict]:
    """Per system: when it last succeeded and how many runs succeeded and failed."""
    rows = db.execute(
        select(
            IntegrationSyncLog.system,
            IntegrationSyncLog.status,
            func.count(),
            func.max(IntegrationSyncLog.created_at),
        ).group_by(IntegrationSyncLog.system, IntegrationSyncLog.status)
    ).all()
    summary: dict[str, dict] = {}
    for system, status, count_, latest in rows:
        item = summary.setdefault(
            system, {"system": system, "success": 0, "failed": 0, "last_success_at": None, "last_failure_at": None}
        )
        if status == SUCCESS:
            item["success"] = int(count_)
            item["last_success_at"] = latest
        elif status == FAILED:
            item["failed"] = int(count_)
            item["last_failure_at"] = latest
    return sorted(summary.values(), key=lambda item: item["system"])


def search(
    db: Session, *, system: str | None, status: str | None, skip: int, limit: int
) -> tuple[list[IntegrationSyncLog], int]:
    """Log rows of every system, newest first, optionally of one system and/or status."""
    conditions = []
    if system:
        conditions.append(IntegrationSyncLog.system == system)
    if status:
        conditions.append(IntegrationSyncLog.status == status)
    total = int(db.scalar(select(func.count()).select_from(IntegrationSyncLog).where(*conditions)) or 0)
    rows = db.scalars(
        select(IntegrationSyncLog)
        .where(*conditions)
        .order_by(IntegrationSyncLog.created_at.desc(), IntegrationSyncLog.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return list(rows), total


def recent(db: Session, system: str, limit: int = 20) -> list[IntegrationSyncLog]:
    return list(
        db.scalars(
            select(IntegrationSyncLog)
            .where(IntegrationSyncLog.system == system)
            .order_by(IntegrationSyncLog.created_at.desc(), IntegrationSyncLog.id.desc())
            .limit(limit)
        ).all()
    )


def last_success(db: Session, system: str) -> IntegrationSyncLog | None:
    return db.scalar(
        select(IntegrationSyncLog)
        .where(IntegrationSyncLog.system == system, IntegrationSyncLog.status == SUCCESS)
        .order_by(IntegrationSyncLog.created_at.desc(), IntegrationSyncLog.id.desc())
        .limit(1)
    )


def count(db: Session, system: str, status: str) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(IntegrationSyncLog)
            .where(IntegrationSyncLog.system == system, IntegrationSyncLog.status == status)
        )
        or 0
    )
