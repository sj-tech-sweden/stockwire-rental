"""One place to read the sync log of every integration (the settings screen)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.pagination import PaginatedResponse
from app.db.session import get_db
from app.domain.auth.deps import require_admin
from app.domain.integrations import sync_log
from app.domain.integrations.schemas import SyncLogEntryRead

router = APIRouter(
    prefix="/integrations/sync-log",
    tags=["integrations"],
    dependencies=[Depends(require_admin)],
)


class SyncLogSystemRead(BaseModel):
    system: str
    success: int = 0
    failed: int = 0
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None


class SyncLogEntryDetailRead(SyncLogEntryRead):
    payload: str | None = None


@router.get("", response_model=PaginatedResponse[SyncLogEntryDetailRead])
def list_sync_log(
    system: str | None = Query(None, description="Only this integration, for example twenty or eventory"),
    status: str | None = Query(None, pattern="^(success|failed|pending)$"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SyncLogEntryDetailRead]:
    """Sync attempts of every integration, newest first."""
    rows, total = sync_log.search(db, system=system, status=status, skip=skip, limit=limit)
    return PaginatedResponse(
        items=[SyncLogEntryDetailRead.model_validate(row) for row in rows],
        total=total,
        skip=skip,
        limit=limit,
        has_more=skip + limit < total,
    )


@router.get("/systems", response_model=list[SyncLogSystemRead])
def list_sync_log_systems(db: Session = Depends(get_db)) -> list[SyncLogSystemRead]:
    """Per integration: runs that succeeded and failed, and when each last happened."""
    return [SyncLogSystemRead(**item) for item in sync_log.systems_summary(db)]
