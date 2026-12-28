from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_profile, require_warehouse
from app.domain.auth.models import User
from app.domain.inventory import bulk_stock
from app.domain.inventory.models import Device
from app.domain.inventory.scan_errors import ScanError
from app.domain.jobs import case_packing
from app.domain.jobs.models import Job
from app.domain.realtime.events import emit_realtime_event
from app.domain.warehouse.packing import (
    MODE_PACK,
    SESSION_MODES,
    broadcast_session,
    build_snapshot,
    close_session,
    get_or_create_session,
    get_snapshot,
    list_active_sessions,
    record_presence,
    submit_scan,
)
from app.domain.warehouse.models import PackingSession
from app.domain.warehouse.pick_list import build_pick_list, light_next_items
from app.domain.warehouse.schemas import (
    ActivePackingSession,
    CaseMoveRequest,
    JobCasesRead,
    PackingPresenceRequest,
    PackingScanRequest,
    PackingScanResult,
    PackingSnapshot,
    PickLightRead,
    PickLightRequest,
    PickListRead,
    WarehouseDashboardRead,
    WarehousePreferencesRead,
    WarehousePreferencesUpdate,
)
from app.domain.warehouse.service import build_dashboard, get_preferences, save_preferences

router = APIRouter(prefix="/warehouse", tags=["warehouse"], dependencies=[Depends(get_current_user)])


@router.get("/dashboard", response_model=WarehouseDashboardRead)
def get_warehouse_dashboard(
    today: date | None = Query(default=None, description="Client-local date; defaults to server date"),
    search: str | None = Query(default=None, max_length=200),
    status: list[str] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> WarehouseDashboardRead:
    return build_dashboard(db, today or date.today(), search=search, statuses=status)


@router.get("/preferences", response_model=WarehousePreferencesRead)
def read_warehouse_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WarehousePreferencesRead:
    return get_preferences(db, current_user.id)


@router.put("/preferences", response_model=WarehousePreferencesRead)
def update_warehouse_preferences(
    payload: WarehousePreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WarehousePreferencesRead:
    require_profile(current_user)
    result = save_preferences(db, current_user.id, payload)
    db.commit()
    emit_realtime_event("warehouse.updated", {"entity": "preferences", "action": "update", "id": current_user.id})
    return result


@router.get("/packing/active", response_model=list[ActivePackingSession])
def list_packing_sessions(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ActivePackingSession]:
    return list_active_sessions(db)


@router.post("/packing/jobs/{job_id}/session", response_model=PackingSnapshot)
def open_packing_session(
    job_id: int,
    mode: str = Query(default=MODE_PACK, description="pack, or return for a check-in session"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> PackingSnapshot:
    if mode not in SESSION_MODES:
        raise HTTPException(status_code=400, detail="mode must be pack or return")
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    existing = db.scalar(
        select(PackingSession.id).where(
            PackingSession.job_id == job.id, PackingSession.status == "active", PackingSession.mode == mode
        )
    )
    session = get_or_create_session(db, job, current_user, mode)
    snapshot = build_snapshot(db, session, job)
    db.commit()
    if existing is None:
        broadcast_session(session, "open")
    return snapshot


@router.get("/packing/jobs/{job_id}/pick-list", response_model=PickListRead)
def read_pick_list(job_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> PickListRead:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return build_pick_list(db, job)


@router.post("/packing/jobs/{job_id}/pick-list/light", response_model=PickLightRead)
def light_pick_list(
    job_id: int,
    payload: PickLightRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_warehouse),
) -> PickLightRead:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return light_next_items(db, build_pick_list(db, job), payload.count, payload.previous_mapping_ids)


@router.get("/packing/jobs/{job_id}/cases", response_model=JobCasesRead)
def read_job_cases(job_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> dict:
    """What is in which case on the job, and what is loose."""
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return case_packing.job_cases_view(db, job)


@router.post("/packing/jobs/{job_id}/cases/move", response_model=JobCasesRead)
def move_between_cases(
    job_id: int,
    payload: CaseMoveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if (payload.device_id is None) == (payload.product_id is None):
        raise HTTPException(status_code=400, detail="Give either device_id or product_id")
    case = None
    if payload.to_case_id is not None:
        case = db.get(Device, payload.to_case_id)
        if case is None:
            raise ScanError(404, "Case device not found", "case_not_found")
        if not case_packing.is_case(db, case):
            raise ScanError(400, "Target device is not a case", "target_not_a_case")
        if case.current_job_id != job.id:
            raise ScanError(409, f"{case.asset_tag} is not out on this job", "case_not_on_job", {"case": case.asset_tag})
    if payload.device_id is not None:
        # Locked, so that a scan of the same device at the same time waits.
        device = db.scalar(select(Device).where(Device.id == payload.device_id).with_for_update())
        if device is None or device.current_job_id != job.id:
            label = device.asset_tag if device is not None else f"#{payload.device_id}"
            raise ScanError(
                409, f"{label} is not out on job {job.job_code}", "device_not_on_job", {"device": label, "job": job.job_code}
            )
        case_packing.move_to_case(db, job, device, case, current_user.id)
    else:
        if bulk_stock.lock_product(db, payload.product_id) is None:
            raise HTTPException(status_code=404, detail="Product not found")
        case_packing.move_units(
            db, job, payload.product_id, payload.quantity, payload.from_case_id, case, current_user.id
        )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job_case", "action": "move", "id": job.id})
    return case_packing.job_cases_view(db, job)


@router.get("/packing/sessions/{session_id}", response_model=PackingSnapshot)
def read_packing_session(session_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> PackingSnapshot:
    return get_snapshot(db, session_id)


@router.post("/packing/sessions/{session_id}/scans", response_model=PackingScanResult)
def submit_packing_scan(
    session_id: int,
    payload: PackingScanRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> PackingScanResult:
    return submit_scan(db, session_id, payload, current_user, background_tasks)


@router.post("/packing/sessions/{session_id}/presence", response_model=list[str])
def packing_presence(
    session_id: int,
    payload: PackingPresenceRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[str]:
    return record_presence(db, session_id, payload.client_id)


@router.post("/packing/sessions/{session_id}/close", response_model=PackingSnapshot)
def close_packing_session(
    session_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_warehouse),
) -> PackingSnapshot:
    pending: list = []
    snapshot = close_session(db, session_id, pending)
    db.commit()
    for session, action in pending:
        broadcast_session(session, action)
    return snapshot
