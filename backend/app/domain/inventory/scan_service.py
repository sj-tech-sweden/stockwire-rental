"""Scan processing, one handler per action.

``process_scan`` is the single entry point: the scan route, the packing flow
and tests call it. It finds what the code belongs to and hands the scan to a
handler:

* rental (sub-rented) products: ``rental_receive``, ``rental_job_out``,
  ``rental_job_in``, ``rental_return_supplier`` (``_handle_rental``)
* bulk products: ``lookup``, ``move``, ``job_out``, ``job_in`` (scan_bulk.py)
* devices: one handler per action in ``DEVICE_HANDLERS``

Every scan, refused or not, leaves one scan history row. A handler that refuses
a scan raises ``HTTPException`` (usually ``ScanError``); ``process_scan`` then
records the refusal against what the handler had found so far.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.integrations.eventory.auto_scan import trigger_auto_scan
from app.domain.inventory import bulk_stock
from app.domain.inventory.device_status import DeviceStatus
from app.domain.inventory.inventory_rules import (
    _update_device_on_defect_change,
    _validate_defect_severity,
    _validate_maintenance_interval_mode,
    _validate_maintenance_type,
    is_inside,
)
from app.domain.inventory.models import DefectReport, Device, DeviceMaintenance, InventoryAuditLog, Product, Zone
from app.domain.inventory.movements import (
    lock_rental_product,
    move_case_contents,
    move_device,
    record_rental_scan,
    scan_device_in,
    scan_device_out,
)
from app.domain.inventory.scan_audit import _record_scan_audit
from app.domain.inventory.scan_bulk import _process_bulk_scan
from app.domain.inventory.scan_errors import ScanError, scan_error_code
from app.domain.inventory.scan_lookup import (
    AmbiguousScanCodeError,
    _find_device_by_scan_code,
    _find_rental_product_by_scan_code,
    _rental_scan_balance,
    _scan_candidates,
)
from app.domain.inventory.scan_support import (
    _NOT_READY,
    SCAN_ALREADY_OUT_DETAIL,
    SCAN_OUT_STATUSES,
    _announce_job_started,
    _collect_case_devices,
    _current_job_by_device,
    _device_label,
    _ensure_job_requirement,
    _job_out_blocker,
    _lock_devices_for_update,
    _resolve_job_for_scan,
    _scan_response,
    _start_job_on_scan_out,
    named_open_case,
)
from app.domain.inventory.schemas import InventoryScanRequest, InventoryScanResponse, ScanCandidate, ScannedCase
from app.domain.jobs import case_packing, job_moves
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, JobRequirement
from app.domain.notifications import events as notification_events
from app.domain.realtime.events import emit_realtime_event

RENTAL_SCAN_ACTIONS = {"rental_receive", "rental_job_out", "rental_job_in", "rental_return_supplier"}

_UNSET: Any = object()


@dataclass
class ScanContext:
    """One scan in progress. Handlers fill in device, product, zone and job as they
    find them, so a refused scan is recorded against them."""

    db: Session
    payload: InventoryScanRequest
    user: User
    background_tasks: BackgroundTasks | None
    action: str
    scan_code: str
    device: Device | None = None
    product: Product | None = None
    zone: Zone | None = None
    job: Job | None = None

    def audit(
        self,
        response: InventoryScanResponse,
        *,
        success: bool = True,
        device_id: int | None = _UNSET,
        product_id: int | None = _UNSET,
        zone_id: int | None = _UNSET,
        job_id: int | None = _UNSET,
        details: dict[str, Any] | None = None,
        suppress_event: bool = False,
    ) -> InventoryAuditLog:
        """The scan history row for ``response``. Ids default to what the scan found."""
        return _record_scan_audit(
            self.db,
            action=self.action,
            scan_code=self.scan_code,
            success=success,
            message=response.message,
            message_code=response.message_code,
            message_params=response.message_params,
            user_id=self.user.id,
            device_id=(self.device.id if self.device else None) if device_id is _UNSET else device_id,
            product_id=(self.product.id if self.product else None) if product_id is _UNSET else product_id,
            zone_id=(self.zone.id if self.zone else None) if zone_id is _UNSET else zone_id,
            job_id=(self.job.id if self.job else None) if job_id is _UNSET else job_id,
            details={"payload": self.payload.model_dump(), **(details or {})},
            suppress_event=suppress_event,
        )

    def record_refusal(self, exc: HTTPException) -> None:
        code, params = scan_error_code(exc)
        _record_scan_audit(
            self.db,
            action=self.action,
            scan_code=self.scan_code,
            success=False,
            message=str(exc.detail),
            message_code=code,
            message_params=params,
            user_id=self.user.id,
            device_id=self.device.id if self.device else None,
            product_id=self.product.id if self.product else None,
            zone_id=self.zone.id if self.zone else None,
            job_id=self.job.id if self.job else None,
            details={"payload": self.payload.model_dump(), "status_code": exc.status_code},
        )


def process_scan(
    db: Session,
    payload: InventoryScanRequest,
    user: User,
    background_tasks: BackgroundTasks | None = None,
) -> InventoryScanResponse:
    """Process one scan and commit it. Raises ``HTTPException`` for a refused scan,
    after committing its scan history row."""
    action = (payload.action or "lookup").strip().lower()
    scan_code = (payload.scan_code or "").strip()
    if not scan_code:
        raise HTTPException(status_code=400, detail="scan_code is required")

    ctx = ScanContext(db=db, payload=payload, user=user, background_tasks=background_tasks, action=action, scan_code=scan_code)
    try:
        if action in RENTAL_SCAN_ACTIONS:
            return _handle_rental(ctx)
        return _handle_device_or_bulk(ctx)
    except HTTPException as exc:
        ctx.record_refusal(exc)
        db.commit()
        raise


def _not_found(ctx: ScanContext, message: str, code: str, params: dict | None = None, **extra) -> InventoryScanResponse:
    response = InventoryScanResponse(
        success=False,
        message=message,
        message_code=code,
        message_params=params or {},
        action=ctx.action,
        **extra,
    )
    ctx.audit(response, success=False)
    ctx.db.commit()
    return response


def _job_requirement(db: Session, job_id: int, product_id: int, *, lock: bool = False) -> JobRequirement | None:
    query = select(JobRequirement).where(JobRequirement.job_id == job_id, JobRequirement.product_id == product_id)
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


# --- Rental (sub-rented) products ------------------------------------------------------


def _handle_rental(ctx: ScanContext) -> InventoryScanResponse:
    db, action = ctx.db, ctx.action
    product = _find_rental_product_by_scan_code(db, ctx.scan_code)
    if product is None:
        return _not_found(ctx, "Rental product not found", "rental_product_not_found")
    ctx.product = product

    if action == "rental_job_out" and ctx.payload.open_case:
        raise ScanError(400, f"{product.name} is not a case", "target_not_a_case")
    if action in {"rental_job_out", "rental_job_in"}:
        ctx.job = _resolve_job_for_scan(db, ctx.payload.job_code, going_out=action == "rental_job_out")
        _ensure_job_requirement(db, ctx.job.id, product.id)
    job = ctx.job
    source = job_moves.find_source(db, ctx.payload.from_job, job) if action == "rental_job_out" else None

    job_started = None
    # Lock the row so two scans cannot both take the last unit on hand.
    product = ctx.product = lock_rental_product(db, product.id) or product
    if source is not None and not job_returns.product_outstanding(db, source.id, product.id):
        source = None  # None of it is there: it goes out from the warehouse, as usual.
    balance_before = _rental_scan_balance(product)
    if source is None and action in {"rental_job_out", "rental_return_supplier"} and balance_before["on_hand"] <= 0:
        raise ScanError(400, "No received rental units are available for this product", "rental_none_on_hand")

    if action == "rental_receive":
        message, message_code, message_params = "Rental received from supplier", "rental_received", {}
    elif source is not None:
        moved = job_moves.move_units(db, source, job, product, 1, user_id=ctx.user.id)
        message = f"Moved from job {source.job_code} to job {job.job_code}"
        message_code, message_params = "moved_from_job", _move_params(source, job, True)
        open_case, message = named_open_case(db, ctx.payload, message, message_params)
        if open_case is not None:
            case_packing.add_units(db, job.id, product.id, open_case.id, 1, ctx.user.id)
        job_started = _start_job_on_scan_out(job)
    elif action == "rental_job_out":
        req = _job_requirement(db, job.id, product.id)
        if req is not None:
            req.quantity_picked = int(req.quantity_picked or 0) + 1
        message = f"Rental scanned out to job {job.job_code}"
        message_code, message_params = "rental_scanned_out", {"job": job.job_code}
        open_case, message = named_open_case(db, ctx.payload, message, message_params)
        if open_case is not None:
            case_packing.add_units(db, job.id, product.id, open_case.id, 1, ctx.user.id)
        job_started = _start_job_on_scan_out(job)
    elif action == "rental_job_in":
        req = _job_requirement(db, job.id, product.id)
        if req is not None and int(req.quantity_picked or 0) > 0:
            req.quantity_picked = max(int(req.quantity_picked or 0) - 1, 0)
        message = f"Rental scanned back from job {job.job_code}"
        message_code, message_params = "rental_scanned_in", {"job": job.job_code}
    else:
        message, message_code, message_params = "Rental returned to supplier", "rental_returned", {}

    response = InventoryScanResponse(
        success=True,
        message=message,
        message_code=message_code,
        message_params=message_params,
        action=action,
        asset_tag=ctx.scan_code,
        product_id=product.id,
        product_name=product.name,
        job_id=job.id if job else None,
    )
    scan_row = ctx.audit(response, details={"rental_balance_before": balance_before})
    if source is not None:
        response.affected_job_ids = [job.id, source.id]
        for movement in moved:
            movement.scan = scan_row
    else:
        record_rental_scan(db, product, action, job_id=job.id if job else None, user_id=ctx.user.id, scan=scan_row)
    if action == "rental_job_in":
        job_returns.product_returned(db, job.id, product.id, ctx.user.id)
    db.commit()
    if source is not None:
        _announce_job_move(source, job)
    if job_started is not None:
        _announce_job_started(db, job, job_started, ctx.user, ctx.background_tasks)

    if action == "rental_receive":
        trigger_auto_scan(db, product, scan_action="scan_out")
    elif action == "rental_return_supplier":
        trigger_auto_scan(db, product, scan_action="scan_in")
    return response


# --- Devices (and bulk products found by the same code) ---------------------------------


def _handle_device_or_bulk(ctx: ScanContext) -> InventoryScanResponse:
    db = ctx.db
    candidates: list[ScanCandidate] = []
    not_found = ("Device not found", "device_not_found", {})
    try:
        device = _find_device_by_scan_code(db, ctx.scan_code)
    except AmbiguousScanCodeError as exc:
        device = None
        not_found = (
            str(exc),
            "ambiguous_code",
            {"code": ctx.scan_code, "tags": ", ".join(d.asset_tag for d in exc.devices)},
        )
        candidates = _scan_candidates(db, exc.devices)

    if device is None and not candidates:
        bulk_product = bulk_stock.find_bulk_product_by_scan_code(db, ctx.scan_code)
        if bulk_product is not None:
            ctx.product = bulk_product
            try:
                return _process_bulk_scan(
                    db,
                    action=ctx.action,
                    scan_code=ctx.scan_code,
                    payload=ctx.payload,
                    product=bulk_product,
                    current_user=ctx.user,
                    background_tasks=ctx.background_tasks,
                )
            except HTTPException:
                # Nothing of a refused bulk scan is kept; only its audit row.
                db.rollback()
                raise
    if device is None:
        return _not_found(ctx, *not_found, candidates=candidates)

    ctx.device = device
    ctx.product = db.get(Product, device.product_id)
    handler = DEVICE_HANDLERS.get(ctx.action)
    if handler is None:
        raise HTTPException(status_code=400, detail="Unsupported scan action")
    return handler(ctx)


def _handle_lookup(ctx: ScanContext) -> InventoryScanResponse:
    response = _scan_response(
        ctx.action, ctx.device, ctx.product, "Device found",
        db=ctx.db, include_full_details=True, message_code="device_found",
    )
    ctx.audit(response)
    ctx.db.commit()
    return response


def _handle_move(ctx: ScanContext) -> InventoryScanResponse:
    db, device, payload = ctx.db, ctx.device, ctx.payload
    if payload.zone_id is None and payload.case_device_id is None:
        raise HTTPException(status_code=400, detail="zone_id or case_device_id is required for move action")

    if payload.case_device_id is not None:
        case_device = db.get(Device, payload.case_device_id)
        if case_device is None:
            raise ScanError(404, "Case device not found", "case_not_found")
        if case_device.id == device.id:
            raise ScanError(400, "Device cannot be moved into itself", "move_into_itself")
        case_product = db.get(Product, case_device.product_id)
        if case_product is None or case_product.product_type != "case":
            raise ScanError(400, "Target device is not a case", "target_not_a_case")
        if is_inside(db, Device.case_device_id, case_device.id, {device.id}):
            raise ScanError(400, "A case cannot be packed in a case inside it", "move_into_itself")

        # Move first: a refused move is recorded and committed, so nothing may be changed before it.
        movement = move_device(db, device, case_device.location_zone_id, user_id=ctx.user.id)
        contents = move_case_contents(db, device, case_device.location_zone_id, user_id=ctx.user.id)
        device.case_device_id = case_device.id
        db.commit()
        db.refresh(device)
        response = _scan_response(
            ctx.action, device, ctx.product, f"Moved device into case {case_device.asset_tag}",
            message_code="moved_into_case", message_params={"case": case_device.asset_tag},
        )
        moved_ids = [device.id, *(row.device_id for row in contents)]
        scan_row = ctx.audit(
            response, details={"case_device_id": case_device.id, "affected_device_ids": moved_ids}
        )
    else:
        zone = db.get(Zone, payload.zone_id)
        if zone is None:
            raise ScanError(404, "Location not found", "location_not_found")
        ctx.zone = zone
        movement = move_device(db, device, zone.id, user_id=ctx.user.id)
        contents = move_case_contents(db, device, zone.id, user_id=ctx.user.id)
        device.case_device_id = None
        db.commit()
        db.refresh(device)
        response = _scan_response(
            ctx.action, device, ctx.product, f"Moved device to {zone.path}",
            zone_id=zone.id, message_code="moved_to_zone", message_params={"zone": zone.path},
        )
        moved_ids = [device.id, *(row.device_id for row in contents)]
        scan_row = ctx.audit(response, details={"affected_device_ids": moved_ids})
    if movement is not None:
        movement.scan = scan_row
    for row in contents:
        row.scan = scan_row
    response.affected_device_ids = moved_ids
    db.commit()
    return response


def _handle_assign_component(ctx: ScanContext) -> InventoryScanResponse:
    db, device = ctx.db, ctx.device
    if ctx.payload.parent_component_device_id is None:
        raise HTTPException(status_code=400, detail="parent_component_device_id is required for assign_component action")
    parent_device = db.get(Device, ctx.payload.parent_component_device_id)
    if parent_device is None:
        raise ScanError(404, "Parent device not found", "parent_device_not_found")
    if parent_device.id == device.id:
        raise ScanError(400, "Device cannot be a component of itself", "component_of_itself")
    if is_inside(db, Device.parent_component_device_id, parent_device.id, {device.id}):
        raise ScanError(400, "A device cannot be a component of its own component", "component_of_itself")

    device.parent_component_device_id = parent_device.id
    db.commit()
    db.refresh(device)
    response = _scan_response(
        ctx.action, device, ctx.product, f"Assigned device as component of {parent_device.asset_tag}",
        message_code="assigned_component", message_params={"parent": parent_device.asset_tag},
    )
    ctx.audit(response, details={"parent_component_device_id": parent_device.id})
    db.commit()
    return response


def _handle_maintenance(ctx: ScanContext) -> InventoryScanResponse:
    db, device, payload = ctx.db, ctx.device, ctx.payload
    maintenance_type = payload.maintenance_type or "inspection"
    interval_mode = payload.interval_mode or "calendar"
    _validate_maintenance_type(maintenance_type)
    _validate_maintenance_interval_mode(interval_mode)
    interval_value = payload.interval_value

    record_data = {
        "device_id": device.id,
        "maintenance_type": maintenance_type,
        "status": "scheduled",
        "interval_mode": interval_mode,
        "interval_value": interval_value,
        "notes": payload.notes,
    }
    if interval_mode == "runtime" and interval_value:
        record_data["due_usage_hours"] = float(device.usage_hours or 0) + float(interval_value)
    else:
        record_data["scheduled_date"] = date.today()

    record = DeviceMaintenance(**record_data)
    db.add(record)
    db.commit()
    response = _scan_response(ctx.action, device, ctx.product, "Maintenance scheduled", message_code="maintenance_scheduled")
    ctx.audit(response)
    db.commit()
    notification_events.maintenance_scheduled([record.id], ctx.user.id)
    return response


def _handle_report_defect(ctx: ScanContext) -> InventoryScanResponse:
    db, device, payload = ctx.db, ctx.device, ctx.payload
    title = (payload.defect_title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="defect_title is required for report_defect action")
    severity = (payload.defect_severity or "medium").strip()
    _validate_defect_severity(severity)
    report = DefectReport(
        device_id=device.id,
        title=title,
        description=(payload.defect_description or "").strip() or None,
        severity=severity,
        status="open",
        created_by_user_id=ctx.user.id if ctx.user.id else None,
    )
    db.add(report)
    _update_device_on_defect_change(db, device.id)
    db.commit()
    db.refresh(report)
    emit_realtime_event(
        "inventory.updated",
        {"entity": "defect_report", "action": "create", "id": report.id, "device_id": report.device_id},
    )
    response = _scan_response(ctx.action, device, ctx.product, "Defect reported", message_code="defect_reported")
    ctx.audit(response, details={"defect_report_id": report.id})
    db.commit()
    notification_events.defect_reported(report.id, ctx.user.id)
    return response


def _case_targets(ctx: ScanContext) -> tuple[list[Device], dict[int, int]]:
    """The scanned device, or a case and everything in it, locked, with their current jobs."""
    targets = [ctx.device]
    if ctx.product and ctx.product.product_type == "case":
        targets = _collect_case_devices(ctx.db, ctx.device)
    targets = _lock_devices_for_update(ctx.db, targets)
    return targets, _current_job_by_device(ctx.db, [target.id for target in targets])


def _audit_case_contents(ctx: ScanContext, response, targets: list[Device], movements: dict, job_id: int | None) -> None:
    """One history row for the scanned device and a quiet one for each device inside it."""
    device = ctx.device
    movements[device.id].scan = ctx.audit(
        response, job_id=job_id, details={"affected_device_ids": [row.id for row in targets]}
    )
    for target in targets:
        if target.id == device.id:
            continue
        movements[target.id].scan = ctx.audit(
            response,
            device_id=target.id,
            product_id=target.product_id,
            job_id=job_id,
            details={"scanned_case_device_id": device.id},
            suppress_event=True,
        )


def _scanned_case(ctx: ScanContext) -> ScannedCase | None:
    if ctx.product is None or ctx.product.product_type != "case":
        return None
    return ScannedCase(device_id=ctx.device.id, asset_tag=ctx.device.asset_tag, product_name=ctx.product.name)


def _repack(ctx: ScanContext, open_case: Device | None) -> InventoryScanResponse | None:
    """A scan of something that is already out on the job: it moves to the case that is open.

    None when the scan changes nothing."""
    db, device, job = ctx.db, ctx.device, ctx.job
    message_params: dict[str, Any] = {"job": job.job_code}
    moves = (
        open_case is not None
        and open_case.id != device.id
        and case_packing.case_links(db, job.id, [device])[device.id] != open_case.id
    )
    if moves:
        case_packing.move_to_case(db, job, device, open_case, ctx.user.id)
        message, message_code = "Already out on the job", "packed_in_case"
        _, message = named_open_case(db, ctx.payload, message, message_params)
    elif ctx.payload.open_case:
        message, message_code = "The case is out on the job", "case_opened"
    else:
        return None
    response = _scan_response(
        ctx.action, device, ctx.product, message, job_id=job.id,
        message_code=message_code, message_params=message_params,
    )
    response.scanned_case = _scanned_case(ctx)
    response.affected_device_ids = [device.id]
    response.affected_job_ids = [job.id]
    ctx.audit(response)
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job_case", "action": "pack", "id": job.id})
    return response


def _move_params(source: Job, job: Job, hired: bool) -> dict[str, Any]:
    params: dict[str, Any] = {"from_job": source.job_code, "job": job.job_code}
    if job_moves.jobs_overlap(source, job):
        params["jobs_overlap"] = True
    if hired:
        # It was hired in for the first job, and has to go back to its owner in time.
        params["hired"] = True
    return params


def _handle_job_move(ctx: ScanContext, source: Job, open_case: Device | None) -> InventoryScanResponse:
    """A scan out of something that is out on another job, which the scan names: it goes straight on."""
    db, device, job = ctx.db, ctx.device, ctx.job
    contents = job_moves.case_contents(db, source, device)
    device, *contents = _lock_devices_for_update(db, [device, *contents])
    if device.current_job_id != source.id:
        # Another scan got to it first.
        label = _device_label(device)
        raise ScanError(
            409, f"{label} is not out on job {source.job_code}", "return_device_not_out",
            {"device": label, "job": source.job_code},
        )
    contents = [row for row in contents if row.current_job_id == source.id]
    broken = job_moves.broken_devices(db, [device.id, *(row.id for row in contents)])
    if device.status in _NOT_READY:
        raise _job_out_blocker(db, device, None)
    if device.id in broken and not case_packing.is_case(db, device):
        label = _device_label(device)
        raise ScanError(
            409, f"{label} is reported broken; it stays on job {source.job_code}", "device_broken_on_job",
            {"device": label, "job": source.job_code},
        )
    going = [row for row in contents if row.status not in _NOT_READY]
    moved = job_moves.move_devices(db, source, job, device, going, open_case, ctx.user.id)

    message_params = _move_params(source, job, moved.hired)
    is_case = len(moved.devices) > 1 or bool(moved.unit_movements)
    message = f"Moved{' with its contents' if is_case else ''} from job {source.job_code} to job {job.job_code}"
    if len(going) < len(contents):
        message_params["skipped"] = len(contents) - len(going)
    came_along = ", ".join(_device_label(row) for row in moved.devices if row.id in broken)
    if came_along:
        message += f" (reported broken: {came_along})"
        message_params["broken"] = came_along
    if ctx.payload.into_case and (open_case is None or open_case.id != device.id):
        _, message = named_open_case(db, ctx.payload, message, message_params)
    response = _scan_response(
        ctx.action, device, ctx.product, message, job_id=job.id,
        message_code="case_moved_from_job" if is_case else "moved_from_job", message_params=message_params,
    )
    response.scanned_case = _scanned_case(ctx)
    response.affected_device_ids = [row.id for row in moved.devices]
    response.affected_job_ids = [job.id, source.id]
    _audit_case_contents(ctx, response, moved.devices, moved.movements, job.id)
    for movement in moved.unit_movements:
        movement.scan = moved.movements[device.id].scan
    job_started = _start_job_on_scan_out(job)
    product_ids = sorted({movement.product_id for movement in moved.unit_movements})
    db.commit()
    for product_id in product_ids:
        emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": "job_move", "id": product_id})
    _announce_job_move(source, job)
    if job_started is not None:
        _announce_job_started(db, job, job_started, ctx.user, ctx.background_tasks)
    return response


def _announce_job_move(source: Job, job: Job) -> None:
    emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_in", "id": source.id})
    emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_out", "id": job.id})


def _handle_job_out(ctx: ScanContext) -> InventoryScanResponse:
    db, device = ctx.db, ctx.device
    job = ctx.job = _resolve_job_for_scan(db, ctx.payload.job_code, going_out=True)
    scanned_case = _scanned_case(ctx)
    if ctx.payload.open_case and scanned_case is None:
        raise ScanError(400, f"{_device_label(device)} is not a case", "target_not_a_case")
    open_case = case_packing.find_open_case(db, ctx.payload.into_case)
    source = job_moves.find_source(db, ctx.payload.from_job, job)
    if source is not None and device.current_job_id == source.id:
        return _handle_job_move(ctx, source, open_case)
    targets, current_jobs = _case_targets(ctx)

    # The scanned device itself must be free to go out on this job.
    if current_jobs.get(device.id) == job.id:
        repacked = _repack(ctx, open_case)
        if repacked is not None:
            return repacked
        raise ScanError(409, f"{SCAN_ALREADY_OUT_DETAIL} {job.job_code}", "already_scanned_out", {"job": job.job_code})
    blocker = _job_out_blocker(db, device, current_jobs.get(device.id), job)
    if blocker:
        raise blocker

    # Devices inside a case that are already out (on any job) or not usable are
    # left behind instead of blocking the whole case.
    skipped = [
        target
        for target in targets
        if target.id != device.id
        and (current_jobs.get(target.id) is not None or target.status not in SCAN_OUT_STATUSES)
    ]
    skipped_ids = {target.id for target in skipped}
    targets = [target for target in targets if target.id not in skipped_ids]

    picked_by_product: dict[int, int] = defaultdict(int)
    movements = {}
    for target in targets:
        _ensure_job_requirement(db, job.id, target.product_id)
        picked_by_product[target.product_id] += 1
        movements[target.id] = scan_device_out(db, target, job.id, user_id=ctx.user.id)
    for product_id in sorted(picked_by_product):
        req = _job_requirement(db, job.id, product_id, lock=True)
        if req is not None:
            req.quantity_picked = int(req.quantity_picked or 0) + int(picked_by_product[product_id])

    db.flush()
    case_packing.place_scanned_out(
        db, job, device, [target for target in targets if target.id != device.id], skipped, open_case, ctx.user.id
    )
    db.refresh(device)
    is_case = len(targets) > 1
    message = "Scanned case and contained devices out to job" if is_case else "Scanned out to job"
    message_params: dict[str, Any] = {"job": job.job_code}
    if skipped:
        message += f" ({len(skipped)} inside skipped: already out or in maintenance)"
        message_params["skipped"] = len(skipped)
    if ctx.payload.into_case and (open_case is None or open_case.id != device.id):
        _, message = named_open_case(db, ctx.payload, message, message_params)
    response = _scan_response(
        ctx.action, device, ctx.product, message, job_id=job.id,
        message_code="case_scanned_out" if is_case else "scanned_out", message_params=message_params,
    )
    response.scanned_case = scanned_case
    response.affected_device_ids = [target.id for target in targets]
    response.affected_job_ids = [job.id]
    _audit_case_contents(ctx, response, targets, movements, job.id)
    job_started = _start_job_on_scan_out(job)
    db.commit()
    # quantity_picked changed: refresh job progress on other open clients.
    emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_out", "id": job.id})
    if job_started is not None:
        _announce_job_started(db, job, job_started, ctx.user, ctx.background_tasks)
    return response


def _found_missing(ctx: ScanContext, return_zone: Zone | None) -> InventoryScanResponse | None:
    """A device marked missing that turns up again: back in stock, follow-up closed."""
    db, device = ctx.db, ctx.device
    found = job_returns.find_missing_device(
        db, device, to_zone_id=return_zone.id if return_zone is not None else None, user_id=ctx.user.id
    )
    if found is None:
        return None
    found_job = db.get(Job, found.job_id)
    job_code = found_job.job_code if found_job else ""
    db.flush()
    response = _scan_response(
        ctx.action, device, ctx.product, f"Found again (missing from job {job_code})",
        job_id=found.job_id, message_code="missing_found", message_params={"job": job_code},
    )
    response.affected_device_ids = [device.id]
    response.affected_job_ids = [found.job_id]
    ctx.audit(response, job_id=found.job_id, details={"return_exception_id": found.id})
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "return_exception", "action": "found", "id": found.job_id})
    return response


def _handle_job_in(ctx: ScanContext) -> InventoryScanResponse:
    db, device = ctx.db, ctx.device
    job_code = (ctx.payload.job_code or "").strip()
    ctx.job = _resolve_job_for_scan(db, job_code) if job_code else None
    targets, current_jobs = _case_targets(ctx)

    return_zone = None
    if ctx.payload.zone_id is not None:
        return_zone = db.get(Zone, ctx.payload.zone_id)
        if return_zone is None:
            raise ScanError(404, "Location not found", "location_not_found")

    if current_jobs.get(device.id) is None and device.status == DeviceStatus.MISSING:
        response = _found_missing(ctx, return_zone)
        if response is not None:
            return response

    # Only devices that are actually out come back in. A second scan-in of the same
    # device must not lower the picked count again, and a device in maintenance
    # must not be marked available by a return scan.
    if current_jobs.get(device.id) is None and device.status != "in_use":
        label = _device_label(device)
        raise ScanError(409, f"{label} is not scanned out", "device_not_scanned_out", {"device": label})
    targets = [
        target
        for target in targets
        if target.id == device.id or current_jobs.get(target.id) is not None or target.status == "in_use"
    ]
    # Something packed in another case for this job didn't come back with this one.
    elsewhere = case_packing.packed_elsewhere(db, device, targets)
    targets = [target for target in targets if target.id not in elsewhere]
    # Count the return against the job the device actually went out on, so a
    # global check-in or a scan-in under the wrong job still updates it.
    out_job_id = current_jobs.get(device.id)
    if out_job_id is not None and (ctx.job is None or ctx.job.id != out_job_id):
        ctx.job = db.get(Job, out_job_id) or ctx.job
    job = ctx.job

    decremented: dict[tuple[int, int], int] = defaultdict(int)
    for target in targets:
        target_job_id = current_jobs.get(target.id)
        if target_job_id is not None:
            decremented[(target_job_id, target.product_id)] += 1
    for target_job_id, product_id in sorted(decremented):
        req = _job_requirement(db, target_job_id, product_id, lock=True)
        if req is not None and req.quantity_picked > 0:
            req.quantity_picked = max(int(req.quantity_picked or 0) - int(decremented[(target_job_id, product_id)]), 0)

    movements = {}
    for target in targets:
        # A device that went into maintenance or quarantine while out keeps that
        # status; only a device marked out on the job becomes available.
        movements[target.id] = scan_device_in(
            db, target, to_zone_id=return_zone.id if return_zone is not None else None, user_id=ctx.user.id
        )
        job_returns.device_returned(db, current_jobs.get(target.id), target.id, ctx.user.id)
    db.flush()
    db.refresh(device)
    is_case = len(targets) > 1
    if job is None:
        message, message_code = "Scanned in (global check-in)", "scanned_in_global"
    elif is_case:
        message, message_code = "Scanned case and contained devices in from job", "case_scanned_in"
    else:
        message, message_code = "Scanned in from job", "scanned_in"
    response = _scan_response(
        ctx.action, device, ctx.product, message,
        job_id=job.id if job is not None else None,
        message_code=message_code,
        message_params={"job": job.job_code} if job is not None else {},
    )
    response.affected_device_ids = [target.id for target in targets]
    response.affected_job_ids = sorted(
        {target_job_id for (target_job_id, _product_id) in decremented} | ({job.id} if job is not None else set())
    )
    _audit_case_contents(ctx, response, targets, movements, job.id if job is not None else None)
    db.commit()
    # A case can hold devices that went out on different jobs; every job whose
    # picked count changed must refresh on other clients.
    for affected_job_id in response.affected_job_ids:
        emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_in", "id": affected_job_id})
    return response


DEVICE_HANDLERS: dict[str, Callable[[ScanContext], InventoryScanResponse]] = {
    "lookup": _handle_lookup,
    "move": _handle_move,
    "assign_component": _handle_assign_component,
    "maintenance": _handle_maintenance,
    "report_defect": _handle_report_defect,
    "job_out": _handle_job_out,
    "job_in": _handle_job_in,
}
