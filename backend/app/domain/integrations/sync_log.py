"""Writes and reads the sync log of every connector (see IntegrationSyncLog)."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.integrations.models import IntegrationSyncLog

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
