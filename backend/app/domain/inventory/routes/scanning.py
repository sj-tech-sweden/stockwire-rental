"""The scan endpoint and the scan history. The work is done in scan_service.py."""

from collections import defaultdict
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.integrations.eventory.auto_scan import trigger_auto_scan
from app.domain.inventory import bulk_stock
from app.domain.inventory.device_status import (
    DeviceStatus,
)
from app.domain.inventory.inventory_rules import (
    _update_device_on_defect_change,
    _validate_defect_severity,
    _validate_maintenance_interval_mode,
    _validate_maintenance_type,
)
from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    InventoryAuditLog,
    Product,
    Zone,
)
from app.domain.inventory.movements import (
    lock_rental_product,
    move_device,
    record_rental_scan,
    scan_device_in,
    scan_device_out,
)
from app.domain.inventory.scan_audit import _record_scan_audit
from app.domain.inventory.scan_errors import ScanError, scan_error_code
from app.domain.inventory.scan_lookup import (
    AmbiguousScanCodeError,
    _find_device_by_scan_code,
    _find_rental_product_by_scan_code,
    _rental_scan_balance,
    _scan_candidates,
)
from app.domain.inventory.scan_service import (
    SCAN_ALREADY_OUT_DETAIL,
    SCAN_OUT_STATUSES,
    _announce_job_started,
    _collect_case_devices,
    _current_job_by_device,
    _device_label,
    _ensure_job_requirement,
    _job_out_blocker,
    _lock_devices_for_update,
    _process_bulk_scan,
    _resolve_job_for_scan,
    _scan_response,
    _start_job_on_scan_out,
)
from app.domain.inventory.schemas import (
    InventoryAuditRead,
    InventoryScanRequest,
    InventoryScanResponse,
    ScanCandidate,
)
from app.domain.inventory.serializers import _to_inventory_audit_read
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, JobRequirement
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


@router.post("/scan/process", response_model=InventoryScanResponse)
def process_scan(
    payload: InventoryScanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
    background_tasks: BackgroundTasks = None,
) -> InventoryScanResponse:
    action = (payload.action or "lookup").strip().lower()
    scan_code = (payload.scan_code or "").strip()
    if not scan_code:
        raise HTTPException(status_code=400, detail="scan_code is required")

    device: Device | None = None
    product: Product | None = None
    zone: Zone | None = None
    job: Job | None = None
    rental_scan_actions = {"rental_receive", "rental_job_out", "rental_job_in", "rental_return_supplier"}

    try:
        if action in rental_scan_actions:
            product = _find_rental_product_by_scan_code(db, scan_code)
            if product is None:
                response = InventoryScanResponse(
                    success=False,
                    message="Rental product not found",
                    message_code="rental_product_not_found",
                    action=action,
                )
                _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=False,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    details={"payload": payload.model_dump()},
                )
                db.commit()
                return response

            if action in {"rental_job_out", "rental_job_in"}:
                job = _resolve_job_for_scan(db, payload.job_code, going_out=action == "rental_job_out")
                _ensure_job_requirement(db, job.id, product.id)

            job_started = None
            # Lock the row so two scans cannot both take the last unit on hand.
            product = lock_rental_product(db, product.id) or product
            balance_before = _rental_scan_balance(product)
            if action in {"rental_job_out", "rental_return_supplier"} and balance_before["on_hand"] <= 0:
                raise ScanError(
                    400,
                    "No received rental units are available for this product",
                    "rental_none_on_hand",
                )

            if action == "rental_receive":
                message = "Rental received from supplier"
                message_code, message_params = "rental_received", {}
            elif action == "rental_job_out":
                req = db.scalar(
                    select(JobRequirement)
                    .where(JobRequirement.job_id == job.id)
                    .where(JobRequirement.product_id == product.id)
                )
                if req is not None:
                    req.quantity_picked = int(req.quantity_picked or 0) + 1
                message = f"Rental scanned out to job {job.job_code}"
                message_code, message_params = "rental_scanned_out", {"job": job.job_code}
                job_started = _start_job_on_scan_out(job)
            elif action == "rental_job_in":
                req = db.scalar(
                    select(JobRequirement)
                    .where(JobRequirement.job_id == job.id)
                    .where(JobRequirement.product_id == product.id)
                )
                if req is not None and int(req.quantity_picked or 0) > 0:
                    req.quantity_picked = max(int(req.quantity_picked or 0) - 1, 0)
                message = f"Rental scanned back from job {job.job_code}"
                message_code, message_params = "rental_scanned_in", {"job": job.job_code}
            else:
                message = "Rental returned to supplier"
                message_code, message_params = "rental_returned", {}

            response = InventoryScanResponse(
                success=True,
                message=message,
                message_code=message_code,
                message_params=message_params,
                action=action,
                asset_tag=scan_code,
                product_id=product.id,
                product_name=product.name,
                job_id=job.id if job else None,
            )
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
                job_id=job.id if job else None,
                details={
                    "payload": payload.model_dump(),
                    "rental_balance_before": balance_before,
                },
            )
            record_rental_scan(
                db,
                product,
                action,
                job_id=job.id if job else None,
                user_id=current_user.id,
                scan=scan_row,
            )
            if action == "rental_job_in":
                job_returns.product_returned(db, job.id, product.id, current_user.id)
            db.commit()
            if job_started is not None:
                _announce_job_started(db, job, job_started, current_user, background_tasks)

            if action == "rental_receive":
                trigger_auto_scan(db, product, scan_action="scan_out")
            elif action == "rental_return_supplier":
                trigger_auto_scan(db, product, scan_action="scan_in")

            return response

        candidates: list[ScanCandidate] = []
        try:
            device = _find_device_by_scan_code(db, scan_code)
            not_found_message = "Device not found"
            not_found_code, not_found_params = "device_not_found", {}
        except AmbiguousScanCodeError as exc:
            device = None
            not_found_message = str(exc)
            not_found_code = "ambiguous_code"
            not_found_params = {"code": scan_code, "tags": ", ".join(d.asset_tag for d in exc.devices)}
            candidates = _scan_candidates(db, exc.devices)
        if device is None and not candidates:
            bulk_product = bulk_stock.find_bulk_product_by_scan_code(db, scan_code)
            if bulk_product is not None:
                product = bulk_product
                try:
                    return _process_bulk_scan(
                        db,
                        action=action,
                        scan_code=scan_code,
                        payload=payload,
                        product=bulk_product,
                        current_user=current_user,
                        background_tasks=background_tasks,
                    )
                except HTTPException:
                    # Nothing of a refused bulk scan is kept; only its audit row below.
                    db.rollback()
                    raise
        if device is None:
            response = InventoryScanResponse(
                success=False,
                message=not_found_message,
                message_code=not_found_code,
                message_params=not_found_params,
                action=action,
                candidates=candidates,
            )
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=False,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                details={"payload": payload.model_dump()},
            )
            db.commit()
            return response

        product = db.get(Product, device.product_id)

        if action == "lookup":
            response = _scan_response(
                action, device, product, "Device found", db=db, include_full_details=True, message_code="device_found"
            )
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump()},
            )
            db.commit()
            return response

        if action == "move":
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

                device.case_device_id = case_device.id
                movement = move_device(db, device, case_device.location_zone_id, user_id=current_user.id)
                db.commit()
                db.refresh(device)
                response = _scan_response(
                    action,
                    device,
                    product,
                    f"Moved device into case {case_device.asset_tag}",
                    message_code="moved_into_case",
                    message_params={"case": case_device.asset_tag},
                )
                scan_row = _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=True,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    device_id=device.id,
                    product_id=product.id if product else None,
                    details={"payload": payload.model_dump(), "case_device_id": case_device.id},
                )
                if movement is not None:
                    movement.scan = scan_row
                db.commit()
                return response

            zone = db.get(Zone, payload.zone_id)
            if zone is None:
                raise ScanError(404, "Location not found", "location_not_found")
            movement = move_device(db, device, zone.id, user_id=current_user.id)
            device.case_device_id = None
            db.commit()
            db.refresh(device)
            response = _scan_response(
                action,
                device,
                product,
                f"Moved device to {zone.name}",
                zone_id=zone.id,
                message_code="moved_to_zone",
                message_params={"zone": zone.name},
            )
            scan_row = _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                zone_id=zone.id,
                details={"payload": payload.model_dump()},
            )
            if movement is not None:
                movement.scan = scan_row
            db.commit()
            return response

        if action == "assign_component":
            if payload.parent_component_device_id is None:
                raise HTTPException(status_code=400, detail="parent_component_device_id is required for assign_component action")

            parent_device = db.get(Device, payload.parent_component_device_id)
            if parent_device is None:
                raise ScanError(404, "Parent device not found", "parent_device_not_found")
            if parent_device.id == device.id:
                raise ScanError(400, "Device cannot be a component of itself", "component_of_itself")

            device.parent_component_device_id = parent_device.id
            db.commit()
            db.refresh(device)
            response = _scan_response(
                action,
                device,
                product,
                f"Assigned device as component of {parent_device.asset_tag}",
                message_code="assigned_component",
                message_params={"parent": parent_device.asset_tag},
            )
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump(), "parent_component_device_id": parent_device.id},
            )
            db.commit()
            return response

        if action == "maintenance":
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
                current_usage = float(device.usage_hours or 0)
                record_data["due_usage_hours"] = current_usage + float(interval_value)
            else:
                record_data["scheduled_date"] = date.today()

            db.add(DeviceMaintenance(**record_data))
            db.commit()
            response = _scan_response(action, device, product, "Maintenance scheduled", message_code="maintenance_scheduled")
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump()},
            )
            db.commit()
            return response

        if action == "report_defect":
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
                created_by_user_id=current_user.id if current_user.id else None,
            )
            db.add(report)
            _update_device_on_defect_change(db, device.id)
            db.commit()
            db.refresh(report)
            emit_realtime_event("inventory.updated", {"entity": "defect_report", "action": "create", "id": report.id, "device_id": report.device_id})
            response = _scan_response(action, device, product, "Defect reported", message_code="defect_reported")
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump(), "defect_report_id": report.id},
            )
            db.commit()
            return response

        if action in {"job_out", "job_in"}:
            if action == "job_out":
                job = _resolve_job_for_scan(db, payload.job_code, going_out=True)
            else:
                candidate_job_code = (payload.job_code or "").strip()
                job = _resolve_job_for_scan(db, candidate_job_code) if candidate_job_code else None

            target_devices = [device]
            if product and product.product_type == "case":
                target_devices = _collect_case_devices(db, device)
            target_devices = _lock_devices_for_update(db, target_devices)
            current_jobs = _current_job_by_device(db, [target.id for target in target_devices])

            if action == "job_out":
                # The scanned device itself must be free to go out on this job.
                if current_jobs.get(device.id) == job.id:
                    raise ScanError(
                        409,
                        f"{SCAN_ALREADY_OUT_DETAIL} {job.job_code}",
                        "already_scanned_out",
                        {"job": job.job_code},
                    )
                blocker = _job_out_blocker(db, device, current_jobs.get(device.id))
                if blocker:
                    raise blocker

                # Devices inside a case that are already out (on any job) or not
                # usable are left behind instead of blocking the whole case.
                skipped_devices = [
                    target
                    for target in target_devices
                    if target.id != device.id
                    and (current_jobs.get(target.id) is not None or target.status not in SCAN_OUT_STATUSES)
                ]
                skipped_ids = {target.id for target in skipped_devices}
                target_devices = [target for target in target_devices if target.id not in skipped_ids]

                picked_by_product: dict[int, int] = defaultdict(int)
                movements = {}
                for target in target_devices:
                    _ensure_job_requirement(db, job.id, target.product_id)
                    picked_by_product[target.product_id] += 1
                    movements[target.id] = scan_device_out(db, target, job.id, user_id=current_user.id)

                for product_id in sorted(picked_by_product):
                    increment = picked_by_product[product_id]
                    req = db.scalar(
                        select(JobRequirement)
                        .where(JobRequirement.job_id == job.id)
                        .where(JobRequirement.product_id == product_id)
                        .with_for_update()
                    )
                    if req is not None:
                        req.quantity_picked = int(req.quantity_picked or 0) + int(increment)

                db.flush()
                db.refresh(device)
                affected_count = len(target_devices)
                message = "Scanned case and contained devices out to job" if affected_count > 1 else "Scanned out to job"
                message_code = "case_scanned_out" if affected_count > 1 else "scanned_out"
                message_params = {"job": job.job_code}
                if skipped_devices:
                    message += f" ({len(skipped_devices)} inside skipped: already out or in maintenance)"
                    message_params["skipped"] = len(skipped_devices)
                response = _scan_response(
                    action,
                    device,
                    product,
                    message,
                    job_id=job.id,
                    message_code=message_code,
                    message_params=message_params,
                )
                response.affected_device_ids = [target.id for target in target_devices]
                response.affected_job_ids = [job.id]
                movements[device.id].scan = _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=True,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    device_id=device.id,
                    product_id=product.id if product else None,
                    job_id=job.id,
                    details={"payload": payload.model_dump(), "affected_device_ids": [row.id for row in target_devices]},
                )
                for target in target_devices:
                    if target.id == device.id:
                        continue
                    movements[target.id].scan = _record_scan_audit(
                        db,
                        action=action,
                        scan_code=scan_code,
                        success=True,
                        message=response.message,
                        message_code=response.message_code,
                        message_params=response.message_params,
                        user_id=current_user.id,
                        device_id=target.id,
                        product_id=target.product_id,
                        job_id=job.id,
                        details={
                            "payload": payload.model_dump(),
                            "scanned_case_device_id": device.id,
                        },
                        suppress_event=True,
                    )
                job_started = _start_job_on_scan_out(job)
                db.commit()
                # quantity_picked changed: refresh job progress on other open clients.
                emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_out", "id": job.id})
                if job_started is not None:
                    _announce_job_started(db, job, job_started, current_user, background_tasks)
                return response

            return_zone = None
            if payload.zone_id is not None:
                return_zone = db.get(Zone, payload.zone_id)
                if return_zone is None:
                    raise ScanError(404, "Location not found", "location_not_found")

            # A device marked missing that turns up again: back in stock, follow-up closed.
            if current_jobs.get(device.id) is None and device.status == DeviceStatus.MISSING:
                found = job_returns.find_missing_device(
                    db,
                    device,
                    to_zone_id=return_zone.id if return_zone is not None else None,
                    user_id=current_user.id,
                )
                if found is not None:
                    found_job = db.get(Job, found.job_id)
                    db.flush()
                    response = _scan_response(
                        action,
                        device,
                        product,
                        f"Found again (missing from job {found_job.job_code if found_job else ''})",
                        job_id=found.job_id,
                        message_code="missing_found",
                        message_params={"job": found_job.job_code if found_job else ""},
                    )
                    response.affected_device_ids = [device.id]
                    response.affected_job_ids = [found.job_id]
                    _record_scan_audit(
                        db,
                        action=action,
                        scan_code=scan_code,
                        success=True,
                        message=response.message,
                        message_code=response.message_code,
                        message_params=response.message_params,
                        user_id=current_user.id,
                        device_id=device.id,
                        product_id=product.id if product else None,
                        job_id=found.job_id,
                        details={"payload": payload.model_dump(), "return_exception_id": found.id},
                    )
                    db.commit()
                    emit_realtime_event("jobs.updated", {"entity": "return_exception", "action": "found", "id": found.job_id})
                    return response

            # Only devices that are actually out come back in. A second scan-in of
            # the same device must not lower the picked count again, and a device
            # in maintenance must not be marked available by a return scan.
            if current_jobs.get(device.id) is None and device.status != "in_use":
                raise ScanError(
                    409,
                    f"{_device_label(device)} is not scanned out",
                    "device_not_scanned_out",
                    {"device": _device_label(device)},
                )
            target_devices = [
                target
                for target in target_devices
                if target.id == device.id or current_jobs.get(target.id) is not None or target.status == "in_use"
            ]
            # Count the return against the job the device actually went out on, so
            # a global check-in or a scan-in under the wrong job still updates it.
            out_job_id = current_jobs.get(device.id)
            if out_job_id is not None and (job is None or job.id != out_job_id):
                job = db.get(Job, out_job_id) or job

            decremented: dict[tuple[int, int], int] = defaultdict(int)
            for target in target_devices:
                target_job_id = current_jobs.get(target.id)
                if target_job_id is not None:
                    decremented[(target_job_id, target.product_id)] += 1
            for (target_job_id, product_id) in sorted(decremented):
                decrement = decremented[(target_job_id, product_id)]
                req = db.scalar(
                    select(JobRequirement)
                    .where(JobRequirement.job_id == target_job_id)
                    .where(JobRequirement.product_id == product_id)
                    .with_for_update()
                )
                if req is not None and req.quantity_picked > 0:
                    req.quantity_picked = max(int(req.quantity_picked or 0) - int(decrement), 0)

            movements = {}
            for target in target_devices:
                # A device that went into maintenance or quarantine while out keeps
                # that status; only a device marked out on the job becomes available.
                movements[target.id] = scan_device_in(
                    db,
                    target,
                    to_zone_id=return_zone.id if return_zone is not None else None,
                    user_id=current_user.id,
                )
                job_returns.device_returned(db, current_jobs.get(target.id), target.id, current_user.id)
            db.flush()
            db.refresh(device)
            affected_count = len(target_devices)
            response = _scan_response(
                action,
                device,
                product,
                (
                    "Scanned case and contained devices in from job"
                    if affected_count > 1 and job is not None
                    else "Scanned in from job"
                    if job is not None
                    else "Scanned in (global check-in)"
                ),
                job_id=job.id if job is not None else None,
                message_code=(
                    "case_scanned_in"
                    if affected_count > 1 and job is not None
                    else "scanned_in"
                    if job is not None
                    else "scanned_in_global"
                ),
                message_params={"job": job.job_code} if job is not None else {},
            )
            response.affected_device_ids = [target.id for target in target_devices]
            response.affected_job_ids = sorted(
                {target_job_id for (target_job_id, _product_id) in decremented}
                | ({job.id} if job is not None else set())
            )
            movements[device.id].scan = _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                job_id=job.id if job is not None else None,
                details={"payload": payload.model_dump(), "affected_device_ids": [row.id for row in target_devices]},
            )
            for target in target_devices:
                if target.id == device.id:
                    continue
                movements[target.id].scan = _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=True,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    device_id=target.id,
                    product_id=target.product_id,
                    job_id=job.id if job is not None else None,
                    details={
                        "payload": payload.model_dump(),
                        "scanned_case_device_id": device.id,
                    },
                    suppress_event=True,
                )
            db.commit()
            # A case can hold devices that went out on different jobs; every
            # job whose picked count changed must refresh on other clients.
            for affected_job_id in response.affected_job_ids:
                emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_in", "id": affected_job_id})
            return response

        raise HTTPException(status_code=400, detail="Unsupported scan action")
    except HTTPException as exc:
        _record_scan_audit(
            db,
            action=action,
            scan_code=scan_code,
            success=False,
            message=str(exc.detail),
            message_code=scan_error_code(exc)[0],
            message_params=scan_error_code(exc)[1],
            user_id=current_user.id,
            device_id=device.id if device else None,
            product_id=product.id if product else None,
            zone_id=zone.id if zone else None,
            job_id=job.id if job else None,
            details={"payload": payload.model_dump(), "status_code": exc.status_code},
        )
        db.commit()
        raise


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
