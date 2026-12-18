"""Scan processing, one handler per action. The route in routes/scanning.py is a thin wrapper."""



from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.history.service import (
    record_change,
)
from app.domain.inventory import bulk_stock
from app.domain.inventory.models import (
    Device,
    Product,
    StockMovement,
    Zone,
)
from app.domain.inventory.movements import (
    current_job_by_device,
)
from app.domain.inventory.scan_audit import _record_scan_audit
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.schemas import (
    BulkZoneLevelRead,
    InventoryScanRequest,
    InventoryScanResponse,
)
from app.domain.inventory.serializers import _build_lookup_details, _bulk_levels_read
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, JobRequirement
from app.domain.realtime.events import emit_realtime_event

# --- Bulk (quantity-tracked) scans ---------------------------------------------------

BULK_SCAN_ACTIONS = {"lookup", "move", "job_out", "job_in"}


def _bulk_scan_job(db: Session, action: str, payload: InventoryScanRequest, product: Product) -> Job | None:
    if action == "job_out":
        return _resolve_job_for_scan(db, payload.job_code, going_out=True)
    if action != "job_in":
        return None
    if (payload.job_code or "").strip():
        return _resolve_job_for_scan(db, payload.job_code)
    # A check-in without a job: the product must be out on exactly one job.
    job_ids = bulk_stock.jobs_with_product_out(db, product.id)
    if not job_ids:
        raise ScanError(409, f"{product.name} is not out on any job", "bulk_not_out", {"product": product.name})
    if len(job_ids) > 1:
        raise ScanError(
            400,
            f"{product.name} is out on several jobs; choose the job it comes back from",
            "bulk_job_required",
            {"product": product.name},
        )
    return db.get(Job, job_ids[0])


def _bulk_from_zone(levels: list[BulkZoneLevelRead], payload: InventoryScanRequest, product: Product) -> int:
    if payload.from_zone_id is not None:
        return payload.from_zone_id
    if len(levels) == 1:
        return levels[0].zone_id
    raise ScanError(
        400,
        f"{product.name} is in several locations; choose where to take it from",
        "bulk_from_zone_required",
        {"product": product.name},
    )


def _bulk_suggested_quantity(
    db: Session, action: str, product: Product, job: Job | None, levels: list[BulkZoneLevelRead], payload: InventoryScanRequest
) -> int | None:
    on_hand = sum(level.on_hand for level in levels)
    if action == "job_out" and job is not None:
        req = db.scalar(
            select(JobRequirement).where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
        )
        remaining = max(int(req.quantity_required or 0) - int(req.quantity_picked or 0), 0) if req else 0
        return min(remaining, on_hand) if remaining else None
    if action == "job_in" and job is not None:
        return bulk_stock.out_on_job(db, product.id, job.id) or None
    if action == "move":
        zone_id = payload.from_zone_id if payload.from_zone_id is not None else (levels[0].zone_id if len(levels) == 1 else None)
        return next((level.on_hand for level in levels if level.zone_id == zone_id), None)
    return None


def _process_bulk_scan(
    db: Session,
    *,
    action: str,
    scan_code: str,
    payload: InventoryScanRequest,
    product: Product,
    current_user: User,
    background_tasks: BackgroundTasks | None,
) -> InventoryScanResponse:
    """A scan of a bulk product's barcode, SKU or bin. Moves, job scans and check-ins
    take a quantity; without one, the response asks for it (``bulk_quantity_required``)."""
    if action not in BULK_SCAN_ACTIONS:
        raise ScanError(
            400,
            f"{product.name} is counted by quantity; this scan needs a device",
            "bulk_action_unsupported",
            {"product": product.name},
        )
    levels = _bulk_levels_read(db, product.id)

    def respond(success: bool, message: str, code: str, params: dict, **extra) -> InventoryScanResponse:
        current_levels = _bulk_levels_read(db, product.id) if success else levels
        return InventoryScanResponse(
            success=success,
            message=message,
            message_code=code,
            message_params=params,
            action=action,
            asset_tag=scan_code,
            product_id=product.id,
            product_name=product.name,
            tracking_mode=product.tracking_mode,
            on_hand=sum(level.on_hand for level in current_levels),
            stock_levels=current_levels,
            **extra,
        )

    if action == "lookup":
        response = respond(True, "Product found", "bulk_product_found", {"product": product.name})
        _record_scan_audit(
            db,
            action=action,
            scan_code=scan_code,
            success=True,
            message=response.message,
            message_code=response.message_code,
            message_params=response.message_params,
            user_id=current_user.id,
            product_id=product.id,
            details={"payload": payload.model_dump()},
        )
        db.commit()
        return response

    job = _bulk_scan_job(db, action, payload, product)
    if payload.quantity is None:
        # Not an error and not a stock change: the client asks how many and scans again.
        return respond(
            False,
            f"How many {product.name}?",
            "bulk_quantity_required",
            {"product": product.name},
            job_id=job.id if job else None,
            suggested_quantity=_bulk_suggested_quantity(db, action, product, job, levels, payload),
        )

    product = bulk_stock.lock_product(db, product.id) or product
    quantity = int(payload.quantity)
    movements: list[StockMovement] = []
    job_started = None
    zone_id = None
    if action == "job_out":
        _ensure_job_requirement(db, job.id, product.id)
        movements = bulk_stock.send_out(
            db, product, job, quantity, from_zone_id=payload.from_zone_id, user_id=current_user.id
        )
        req = db.scalar(
            select(JobRequirement)
            .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
            .with_for_update()
        )
        if req is not None:
            req.quantity_picked = int(req.quantity_picked or 0) + quantity
        message = f"{quantity} × {product.name} scanned out to job {job.job_code}"
        code, params = "bulk_scanned_out", {"quantity": quantity, "product": product.name, "job": job.job_code}
        job_started = _start_job_on_scan_out(job)
    elif action == "job_in":
        movement = bulk_stock.bring_back(
            db, product, job, quantity, to_zone_id=payload.zone_id, user_id=current_user.id
        )
        movements = [movement]
        zone_id = movement.to_zone_id
        req = db.scalar(
            select(JobRequirement)
            .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
            .with_for_update()
        )
        if req is not None:
            req.quantity_picked = max(int(req.quantity_picked or 0) - quantity, 0)
        job_returns.product_returned(db, job.id, product.id, current_user.id)
        message = f"{quantity} × {product.name} counted back in from job {job.job_code}"
        code, params = "bulk_scanned_in", {"quantity": quantity, "product": product.name, "job": job.job_code}
    else:
        from_zone_id = _bulk_from_zone(levels, payload, product)
        movement = bulk_stock.move(
            db, product, quantity, from_zone_id, payload.zone_id, user_id=current_user.id
        )
        movements = [movement]
        zone_id = movement.to_zone_id
        zone = db.get(Zone, zone_id)
        message = f"Moved {quantity} × {product.name} to {zone.name}"
        code, params = "bulk_moved", {"quantity": quantity, "product": product.name, "zone": zone.name}

    db.flush()
    response = respond(True, message, code, params, job_id=job.id if job else None, zone_id=zone_id, quantity=quantity)
    response.affected_job_ids = [job.id] if job else []
    scan_row = _record_scan_audit(
        db,
        action=action,
        scan_code=scan_code,
        success=True,
        message=response.message,
        message_code=response.message_code,
        message_params=response.message_params,
        user_id=current_user.id,
        product_id=product.id,
        zone_id=zone_id,
        job_id=job.id if job else None,
        details={"payload": payload.model_dump(), "quantity": quantity},
    )
    for movement in movements:
        movement.scan = scan_row
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": action, "id": product.id})
    if job is not None:
        emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": f"bulk_{action}", "id": job.id})
    if job_started is not None:
        _announce_job_started(db, job, job_started, current_user, background_tasks)
    return response


CLOSED_JOB_STATUSES = {"cancelled", "completed"}


def _resolve_job_for_scan(db: Session, job_code: str | None, *, going_out: bool = False) -> Job:
    candidate = (job_code or "").strip()
    if not candidate:
        raise ScanError(400, "job_code is required for job scan actions", "job_code_required")

    job = db.scalar(select(Job).where(Job.job_code == candidate))
    if job is None:
        raise ScanError(404, "Job not found", "job_not_found")
    # Gear can still come back from a closed job, but nothing new goes out on it.
    if going_out and job.status in CLOSED_JOB_STATUSES:
        raise ScanError(
            409,
            f"Job {job.job_code} is {job.status}; nothing can be scanned out to it",
            "job_cancelled" if job.status == "cancelled" else "job_completed",
            {"job": job.job_code},
        )
    return job


JOB_STATUSES_BEFORE_WORK = {"draft", "confirmed"}


def _start_job_on_scan_out(job: Job) -> str | None:
    """The first scan out means the job has started: move it to in progress.

    Returns the previous status when it changed (caller commits), else None."""
    if job.status not in JOB_STATUSES_BEFORE_WORK:
        return None
    previous = job.status
    job.status = "in_progress"
    return previous


def _announce_job_started(
    db: Session, job: Job, previous_status: str, user: User, background_tasks: BackgroundTasks | None
) -> None:
    record_change(
        db,
        entity_type="job",
        entity_id=job.id,
        before={"status": previous_status},
        after={"status": job.status},
        actor=user,
    )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job", "action": "update", "id": job.id})


SCAN_OUT_STATUSES = {"available", "reserved"}
SCAN_ALREADY_OUT_DETAIL = "Device is already scanned out to job"


def _device_label(device: Device) -> str:
    return device.asset_tag or device.serial_number or f"Device #{device.id}"


def _job_out_blocker(db: Session, device: Device, current_job_id: int | None) -> ScanError | None:
    """Why a device cannot be scanned out right now (a 409 to raise), or None when it can."""
    label = _device_label(device)
    if current_job_id is not None:
        other = db.get(Job, current_job_id)
        job_code = other.job_code if other else str(current_job_id)
        return ScanError(409, f"{label} is out on job {job_code}", "device_out_on_job", {"device": label, "job": job_code})
    if device.status == "maintenance":
        return ScanError(409, f"{label} is in maintenance", "device_in_maintenance", {"device": label})
    if device.status not in SCAN_OUT_STATUSES:
        return ScanError(409, f"{label} is already in use", "device_in_use", {"device": label})
    return None


def _current_job_by_device(db: Session, device_ids: list[int]) -> dict[int, int]:
    """Map each device to the job it is currently scanned out to (``Device.current_job_id``)."""
    return current_job_by_device(db, device_ids)


def _lock_devices_for_update(db: Session, devices: list[Device]) -> list[Device]:
    if not devices:
        return []
    sorted_device_ids = sorted({row.id for row in devices})
    locked_devices_result = db.scalars(
        select(Device)
        .where(Device.id.in_(sorted_device_ids))
        .order_by(Device.id)
        .with_for_update()
        # Reload the rows: the scan already loaded these devices, and their status
        # and current job may have changed before the lock was granted.
        .execution_options(populate_existing=True)
    )
    locked_by_id = {row.id: row for row in locked_devices_result}
    if len(locked_by_id) != len(sorted_device_ids):
        raise ScanError(404, "One or more target devices were not found for scan", "scan_targets_missing")
    return [locked_by_id[row.id] for row in devices]


def _ensure_job_requirement(db: Session, job_id: int, product_id: int) -> None:
    existing = db.scalar(
        select(JobRequirement)
        .where(JobRequirement.job_id == job_id)
        .where(JobRequirement.product_id == product_id)
    )
    if existing is None:
        db.add(JobRequirement(job_id=job_id, product_id=product_id, quantity_required=0, quantity_picked=0))
        db.flush()


def _scan_response(
    action: str,
    device: Device,
    product: Product | None,
    message: str,
    job_id: int | None = None,
    zone_id: int | None = None,
    db: Session | None = None,
    include_full_details: bool = False,
    message_code: str | None = None,
    message_params: dict | None = None,
) -> InventoryScanResponse:
    device_details = None
    product_details = None
    location_details = None
    maintenance_details = None

    if include_full_details and db is not None:
        full_details = _build_lookup_details(db, device, product)
        device_details = full_details["device_details"]
        product_details = full_details["product_details"]
        location_details = full_details["location_details"]
        maintenance_details = full_details["maintenance_details"]

    return InventoryScanResponse(
        success=True,
        message=message,
        message_code=message_code,
        message_params=message_params or {},
        action=action,
        device_id=device.id,
        asset_tag=device.asset_tag,
        product_id=product.id if product else None,
        product_name=product.name if product else None,
        job_id=job_id,
        zone_id=zone_id,
        device_details=device_details,
        product_details=product_details,
        location_details=location_details,
        maintenance_details=maintenance_details,
    )


def _collect_case_devices(db: Session, case_device: Device) -> list[Device]:
    """The case and everything packed in it, including cases inside the case."""
    rows = [case_device]
    seen = {case_device.id}
    frontier = [case_device.id]
    while frontier:
        children = list(
            db.scalars(
                select(Device)
                .where(Device.case_device_id.in_(frontier))
                .order_by(Device.id)
            ).all()
        )
        frontier = []
        for child in children:
            if child.id in seen:
                continue
            seen.add(child.id)
            rows.append(child)
            frontier.append(child.id)
    return rows
