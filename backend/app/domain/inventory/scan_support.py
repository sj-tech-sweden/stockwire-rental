"""Shared pieces of scan processing: job lookup, device checks and the scan response."""

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.history.service import (
    record_change,
)
from app.domain.inventory.models import (
    Device,
    Product,
)
from app.domain.inventory.movements import (
    current_job_by_device,
)
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.schemas import (
    InventoryScanRequest,
    InventoryScanResponse,
)
from app.domain.inventory.serializers import _build_lookup_details
from app.domain.jobs.models import Job, JobRequirement
from app.domain.notifications import events as notification_events
from app.domain.realtime.events import emit_realtime_event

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
    notification_events.job_changed(job.id, {"status": previous_status}, user.id)


SCAN_OUT_STATUSES = {"available", "reserved"}
# Statuses that keep a device from going out, with the reason to show and its message code.
_NOT_READY = {
    "maintenance": ("in maintenance", "device_in_maintenance"),
    "quarantine": ("in quarantine", "device_in_quarantine"),
    "in_transit": ("on its way to another site", "device_in_transit"),
    "missing": ("marked as missing", "device_missing"),
    "retired": ("retired", "device_retired"),
    "sold": ("sold", "device_sold"),
}
SCAN_ALREADY_OUT_DETAIL = "Device is already scanned out to job"


def _device_label(device: Device) -> str:
    return device.asset_tag or device.serial_number or f"Device #{device.id}"


def _job_out_blocker(
    db: Session, device: Device, current_job_id: int | None, job: Job | None = None
) -> ScanError | None:
    """Why a device cannot be scanned out right now (a 409 to raise), or None when it can.

    ``job`` is where it should go, to say whether that job overlaps with the one it is out on."""
    label = _device_label(device)
    if current_job_id is not None:
        from app.domain.jobs.job_moves import jobs_overlap

        other = db.get(Job, current_job_id)
        job_code = other.job_code if other else str(current_job_id)
        params = {"device": label, "job": job_code}
        if other is not None and job is not None and jobs_overlap(other, job):
            params["jobs_overlap"] = True
        return ScanError(409, f"{label} is out on job {job_code}", "device_out_on_job", params)
    if device.status in _NOT_READY:
        reason, code = _NOT_READY[device.status]
        return ScanError(409, f"{label} is {reason}", code, {"device": label})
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


def named_open_case(
    db: Session, payload: InventoryScanRequest, message: str, message_params: dict
) -> tuple[Device | None, str]:
    """The case the client has open, if any, and the message with where the scan went in it."""
    from app.domain.jobs.case_packing import find_open_case

    if not payload.into_case:
        return None, message
    case = find_open_case(db, payload.into_case)
    if case is None:
        message_params["case_not_used"] = payload.into_case
        return None, f"{message} (loose: {payload.into_case} is not a case)"
    message_params["into_case"] = case.asset_tag
    return case, f"{message}, in {case.asset_tag}"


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
