"""Eventory: product preview and catalog sync."""


from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.integrations.eventory.client import fetch_products
from app.domain.integrations.eventory.sync import (
    EVENTORY_SYNC_LOCK,
    EVENTORY_SYNC_RUNNING,
    claim_sync,
    get_instance_config,
    run_sync_in_background,
)
from app.domain.settings.schemas import (
    EventoryProductRead,
    EventoryProductsRead,
    EventorySyncStartRead,
    EventorySyncStatusRead,
)

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])


@router.get("/integrations/eventory/{instance_id}/products", response_model=EventoryProductsRead)
def eventory_products_preview(
    instance_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> EventoryProductsRead:
    config = get_instance_config(db, instance_id)
    products = fetch_products(config)
    normalized = [
        EventoryProductRead(
            id=str(item.get("id") or ""),
            name=str(item.get("name") or ""),
            description=str(item.get("description") or "").strip() or None,
            category=str(item.get("category") or "").strip() or None,
            price=float(item.get("price") or 0),
            quantity_available=max(0, int(item.get("quantity_available") or 0)),
        )
        for item in products
        if str(item.get("id") or "").strip() and str(item.get("name") or "").strip()
    ]
    return EventoryProductsRead(products=normalized, count=len(normalized))


@router.post("/integrations/eventory/{instance_id}/sync", response_model=EventorySyncStartRead)
def eventory_sync(
    instance_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> EventorySyncStartRead:
    target = str(instance_id or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Eventory instance id is required")

    config = get_instance_config(db, target)
    # Reached by name or id: lock, status and the background run all use the stored id.
    target = str(config.get("id") or "").strip() or target

    if not claim_sync(db, target):
        return EventorySyncStartRead(started=False, message="Sync already running for this Eventory instance")
    try:
        background_tasks.add_task(run_sync_in_background, target)
    except Exception:
        with EVENTORY_SYNC_LOCK:
            EVENTORY_SYNC_RUNNING.discard(target)
        raise
    return EventorySyncStartRead(started=True, message="Sync started")


@router.get("/integrations/eventory/{instance_id}/sync", response_model=EventorySyncStatusRead)
def eventory_sync_status(
    instance_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> EventorySyncStatusRead:
    config = get_instance_config(db, instance_id)
    current = max(0, int(config.get("sync_progress_current") or 0))
    total = max(0, int(config.get("sync_progress_total") or 0))
    percent = max(0, min(100, int(config.get("sync_progress_percent") or 0)))
    if total > 0:
        percent = max(percent, min(100, int(round((current / total) * 100))))

    return EventorySyncStatusRead(
        running=bool(config.get("sync_running") or False),
        progress_current=current,
        progress_total=total,
        progress_percent=percent,
        started_at=str(config.get("sync_started_at") or "").strip() or None,
        finished_at=str(config.get("sync_finished_at") or "").strip() or None,
        imported=max(0, int(config.get("last_sync_imported") or 0)),
        updated=max(0, int(config.get("last_sync_updated") or 0)),
        skipped=max(0, int(config.get("last_sync_skipped") or 0)),
        total=max(0, int(config.get("last_sync_total") or 0)),
        message=str(config.get("sync_message") or "").strip() or None,
    )
