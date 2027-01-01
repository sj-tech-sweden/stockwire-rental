from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_profile, require_warehouse
from app.domain.auth.models import User
from app.domain.inventory import bulk_stock
from app.domain.inventory.models import Device, Zone
from app.domain.inventory.scan_errors import ScanError
from app.domain.jobs import case_packing, prepacking, vehicle_loads
from app.domain.jobs.models import Job, PackedItem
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
    JobLoadsRead,
    PackingPresenceRequest,
    PackingScanRequest,
    PackingScanResult,
    PackingSnapshot,
    PickLightRead,
    PickLightRequest,
    PickListRead,
    PrepackedItemsRequest,
    PrepackedRead,
    ToUnpackCase,
    UnpackRequest,
    UnpackResult,
    UnpackScanRequest,
    VehicleChangeRequest,
    WaitingPlaceRequest,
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
    mode: str = Query(default=MODE_PACK, description="pack, prepack, load_home, or return for a check-in session"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> PackingSnapshot:
    if mode not in SESSION_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be one of {sorted(SESSION_MODES)}")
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


def _job_or_404(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _announcement(rows: list[PackedItem], action: str) -> list[tuple[str, dict]]:
    """The events for gear that is taken out of a case in the warehouse, to be sent after the commit."""
    jobs = {row.job_id for row in rows} - {None}
    counted = {row.product_id for row in rows if row.device_id is None}
    # The job was deleted: the devices are all that is left to tell about.
    devices = {row.device_id for row in rows if row.job_id is None} - {None}
    return [
        *(("jobs.updated", {"entity": "job_case", "action": action, "id": job_id}) for job_id in sorted(jobs)),
        *(("inventory.updated", {"entity": "stock_level", "action": action, "id": product}) for product in sorted(counted)),
        *(("inventory.updated", {"entity": "device", "action": "update", "id": device}) for device in sorted(devices)),
    ]


def _announce(events: list[tuple[str, dict]]) -> None:
    for topic, payload in events:
        emit_realtime_event(topic, payload)


@router.get("/packing/jobs/{job_id}/prepacked", response_model=PrepackedRead)
def read_prepacked(job_id: int, db: Session = Depends(get_db)) -> dict:
    """What is packed for the job and still in the warehouse, and what another job took from it."""
    return prepacking.job_view(db, _job_or_404(db, job_id))


@router.post("/packing/jobs/{job_id}/prepacked/undo", response_model=PrepackedRead)
def undo_prepacked(
    job_id: int,
    payload: PrepackedItemsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    """Take things out again. A case is undone with all that is in it, and counted units go back to their shelf.

    It is also how a note that something was taken is put away.
    """
    job = _job_or_404(db, job_id)
    rows = db.scalars(
        select(PackedItem)
        .where(PackedItem.id.in_(payload.item_ids), PackedItem.job_id == job.id, PackedItem.state != prepacking.UNLOADED)
    ).all()
    for row in rows:
        if row.state == prepacking.TAKEN:
            db.delete(row)
    packed = prepacking.with_contents(db, [row for row in rows if row.state == prepacking.PREPACKED])
    events = _announcement(packed or list(rows), "undo_prepack")
    prepacking.unpack(db, packed, user_id=current_user.id)
    db.commit()
    _announce(events)
    return prepacking.job_view(db, job)


@router.put("/packing/jobs/{job_id}/prepacked/{item_id}/place", response_model=PrepackedRead)
def set_waiting_place(
    job_id: int,
    item_id: int,
    payload: WaitingPlaceRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_warehouse),
) -> dict:
    """Say where a prepacked case stands until it is loaded. Where it belongs doesn't change."""
    job = _job_or_404(db, job_id)
    row = db.get(PackedItem, item_id)
    if row is None or row.job_id != job.id or row.state != prepacking.PREPACKED:
        raise ScanError(404, "That is no longer prepacked for this job", "not_prepacked")
    if payload.zone_id is not None and db.get(Zone, payload.zone_id) is None:
        raise ScanError(404, "Location not found", "location_not_found")
    row.waiting_zone_id = payload.zone_id
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job_case", "action": "place", "id": job.id})
    return prepacking.job_view(db, job)


@router.get("/packing/jobs/{job_id}/loads", response_model=JobLoadsRead)
def read_job_loads(job_id: int, db: Session = Depends(get_db)) -> dict:
    """What is out on the job, in which vehicle, and what nobody loaded at the venue yet."""
    return vehicle_loads.job_loads(db, _job_or_404(db, job_id))


@router.post("/packing/jobs/{job_id}/loads", response_model=JobLoadsRead)
def change_vehicle(
    job_id: int,
    payload: VehicleChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    job = _job_or_404(db, job_id)
    if (payload.device_id is None) == (payload.product_id is None):
        raise HTTPException(status_code=400, detail="Give either device_id or product_id")
    if payload.unload:
        vehicle_loads.undo(db, job, payload.direction, payload.device_id, payload.product_id)
    else:
        vehicle_loads.set_vehicle(
            db, job, payload.direction, payload.device_id, payload.product_id, payload.vehicle_id, current_user.id
        )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job_vehicle", "action": "change", "id": job.id})
    return vehicle_loads.job_loads(db, job)


@router.get("/unpack", response_model=list[ToUnpackCase])
def read_to_unpack(db: Session = Depends(get_db)) -> list[dict]:
    """The cases that are to be unpacked, and where everything in them goes."""
    return prepacking.to_unpack(db)


def _held_for_no_job(db: Session, rows: list[PackedItem]) -> list[PackedItem]:
    return [row for row in rows if row.state != prepacking.TAKEN and prepacking.holder(db, row) is None]


@router.post("/unpack", response_model=list[ToUnpackCase])
def unpack_items(
    payload: UnpackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> list[dict]:
    rows = db.scalars(select(PackedItem).where(PackedItem.id.in_(payload.item_ids))).all()
    rows = prepacking.with_contents(db, _held_for_no_job(db, list(rows)))
    events = _announcement(rows, "unpack")
    prepacking.unpack(db, rows, zone_id=payload.zone_id, user_id=current_user.id)
    db.commit()
    _announce(events)
    return prepacking.to_unpack(db)


@router.post("/unpack/scan", response_model=UnpackResult)
def unpack_scan(
    payload: UnpackScanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> UnpackResult:
    """Scan a thing that is taken out of its case, or a case to unpack everything in it."""
    code = payload.scan_code.strip()
    device, rows = prepacking.find_for_unpacking(db, code)
    if device is None:
        raise ScanError(404, "Device not found", "device_not_found")
    rows = _held_for_no_job(db, rows)
    if not rows:
        raise ScanError(409, f"{device.asset_tag} is in no case to unpack", "nothing_to_unpack", {"device": device.asset_tag})
    place = prepacking.home_of(db, device)
    events = _announcement(rows, "unpack")
    units = sum(row.quantity for row in rows)
    prepacking.unpack(db, rows, user_id=current_user.id)
    db.commit()
    _announce(events)
    params = {"device": device.asset_tag, "place": place or "", "units": units}
    if units > 1:
        return UnpackResult(message=f"Unpacked {device.asset_tag}", message_code="case_unpacked", message_params=params)
    return UnpackResult(
        message=f"{device.asset_tag} goes to {place}" if place else f"{device.asset_tag} has no place",
        message_code="unpacked_to" if place else "unpacked_no_place",
        message_params=params,
    )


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
