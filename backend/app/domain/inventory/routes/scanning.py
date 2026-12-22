"""The scan endpoint and the scan history. The work is done in scan_service.py."""


from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_warehouse
from app.domain.auth.models import User
from app.domain.inventory import scan_service
from app.domain.inventory.models import (
    InventoryAuditLog,
    Product,
    Zone,
)
from app.domain.inventory.schemas import (
    InventoryAuditRead,
    InventoryScanRequest,
    InventoryScanResponse,
)
from app.domain.inventory.serializers import _to_inventory_audit_read
from app.domain.jobs.models import Job

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


@router.post("/scan/process", response_model=InventoryScanResponse)
def process_scan(
    payload: InventoryScanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
    background_tasks: BackgroundTasks = None,
) -> InventoryScanResponse:
    # Realtime events (inventory.scan, inventory.updated, jobs.updated) are sent by
    # scan_service through emit_realtime_event.
    return scan_service.process_scan(db, payload, current_user, background_tasks)


@router.get("/audit", response_model=list[InventoryAuditRead])
def list_inventory_audit_logs(
    limit: int = 100,
    device_id: int | None = None,
    after_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[InventoryAuditRead]:
    safe_limit = min(max(limit, 1), 500)
    query = select(InventoryAuditLog).order_by(InventoryAuditLog.created_at.desc(), InventoryAuditLog.id.desc())
    if device_id is not None:
        query = query.where(InventoryAuditLog.device_id == device_id)
    if after_id is not None:
        # Clients that already hold the log ask only for newer rows.
        query = query.where(InventoryAuditLog.id > after_id)
    rows = list(
        db.scalars(
            query.limit(safe_limit)
        ).all()
    )
    # Load referenced products, locations and jobs in three queries; the
    # per-row db.get() calls below then hit the session instead of the
    # database (up to three queries per row before).
    loaded = [
        db.scalars(select(model).where(model.id.in_(ids))).all()
        for model, ids in (
            (Product, {row.product_id for row in rows if row.product_id}),
            (Zone, {row.zone_id for row in rows if row.zone_id}),
            (Job, {row.job_id for row in rows if row.job_id}),
        )
        if ids
    ]
    result = [_to_inventory_audit_read(db, row) for row in rows]
    del loaded
    return result
