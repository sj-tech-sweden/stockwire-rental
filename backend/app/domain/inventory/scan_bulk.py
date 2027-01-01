"""Scans of bulk (quantity-tracked) products: lookup, move, job out and job in."""

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.inventory import bulk_stock, scan_prepack
from app.domain.inventory.models import (
    Product,
    StockMovement,
    Zone,
)
from app.domain.inventory.scan_audit import _record_scan_audit
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.scan_support import (
    _announce_job_started,
    _ensure_job_requirement,
    _resolve_job_for_scan,
    _start_job_on_scan_out,
    named_open_case,
)
from app.domain.inventory.schemas import (
    BulkZoneLevelRead,
    InventoryScanRequest,
    InventoryScanResponse,
    OwnerUnits,
)
from app.domain.inventory.serializers import _bulk_levels_read
from app.domain.inventory.stock_owners import products_with_owners
from app.domain.jobs import case_packing, prepacking, vehicle_loads
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, JobRequirement
from app.domain.realtime.events import emit_realtime_event

# --- Bulk (quantity-tracked) scans ---------------------------------------------------

BULK_SCAN_ACTIONS = {"lookup", "move", "job_out", "job_in", "job_prepack", "job_load_home"}
# Actions that take units off a shelf for a job.
TAKES_FOR_JOB = {"job_out", "job_prepack"}


def _bulk_scan_job(db: Session, action: str, payload: InventoryScanRequest, product: Product) -> Job | None:
    if action in TAKES_FOR_JOB:
        return _resolve_job_for_scan(db, payload.job_code, going_out=True)
    if action == "job_load_home":
        return _resolve_job_for_scan(db, payload.job_code)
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
    on_hand = sum(level.on_hand for level in levels if payload.from_zone_id in (None, level.zone_id))
    if action == "job_load_home":
        return vehicle_loads.units_left_at_venue(db, job, product.id) or None
    if action in TAKES_FOR_JOB:
        req = db.scalar(
            select(JobRequirement).where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
        )
        remaining = max(int(req.quantity_required or 0) - int(req.quantity_picked or 0), 0) if req else 0
        loose = prepacking.loose_units(db, job.id, product.id)
        if action == "job_out" and loose:
            return loose  # set aside for the job: these are the ones being loaded
        remaining = max(remaining - prepacking.prepacked_counts(db, [job.id])[job.id].get(product.id, 0), 0)
        return min(remaining, on_hand) if remaining else None
    if action == "job_in" and job is not None:
        return bulk_stock.out_on_job(db, product.id, job.id) or None
    if action == "move":
        zone_id = payload.from_zone_id if payload.from_zone_id is not None else (levels[0].zone_id if len(levels) == 1 else None)
        return next((level.on_hand for level in levels if level.zone_id == zone_id), None)
    return None


def _scanned_bin(db: Session, scan_code: str, product: Product) -> int | None:
    """The bin whose code was scanned, when the product was found through it: its units are meant."""
    code = scan_code.strip()
    if code in (product.barcode, product.sku):
        return None
    zone = bulk_stock.find_zone_by_scan_code(db, code)
    return zone.id if zone is not None else None


def _owners_to_choose(
    db: Session, action: str, product: Product, job: Job | None, levels: list[BulkZoneLevelRead], from_zone_id: int | None
) -> list[OwnerUnits]:
    if action == "job_in":
        has_own = bool(products_with_owners(db, [product.id]))
        return [OwnerUnits(**row) for row in bulk_stock.out_owner_reads(db, product, job.id)] if has_own else []
    if action not in TAKES_FOR_JOB:
        return []  # the units in one location have one owner
    totals: dict[int | None, OwnerUnits] = {}
    for level in levels:
        if level.owner is None or from_zone_id not in (None, level.zone_id):
            continue
        if level.owner.owner_crew_id in totals:
            totals[level.owner.owner_crew_id].quantity += level.on_hand
        else:
            totals[level.owner.owner_crew_id] = level.owner.model_copy()
    return sorted(totals.values(), key=lambda row: (-row.quantity, row.owner_name or ""))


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
    levels = _bulk_levels_read(db, product)
    # Sent as null, the person chose to take them from anywhere.
    if action in (*TAKES_FOR_JOB, "move") and "from_zone_id" not in payload.model_fields_set:
        scanned_bin = _scanned_bin(db, scan_code, product)
        if action in TAKES_FOR_JOB or scanned_bin != payload.zone_id:
            payload = payload.model_copy(update={"from_zone_id": scanned_bin})

    def respond(success: bool, message: str, code: str, params: dict, **extra) -> InventoryScanResponse:
        current_levels = _bulk_levels_read(db, product) if success else levels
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

    if action != "move" and payload.open_case:
        raise ScanError(400, f"{product.name} is not a case", "target_not_a_case")
    job = _bulk_scan_job(db, action, payload, product)
    if payload.quantity is None:
        # Not an error and not a stock change: the client asks how many and scans again.
        return respond(
            False,
            f"How many {product.name}?",
            "bulk_quantity_required",
            {"product": product.name},
            job_id=job.id if job else None,
            zone_id=payload.from_zone_id,
            suggested_quantity=_bulk_suggested_quantity(db, action, product, job, levels, payload),
            owners=_owners_to_choose(db, action, product, job, levels, payload.from_zone_id),
        )

    product = bulk_stock.lock_product(db, product.id) or product
    quantity = int(payload.quantity)
    movements: list[StockMovement] = []
    job_started = None
    zone_id = None
    if action == "job_out":
        _ensure_job_requirement(db, job.id, product.id)
        open_case = case_packing.find_open_case(db, payload.into_case)
        # What was set aside for the job goes first. Then from a shelf, or from the one that was asked for.
        from_loose = 0
        if payload.from_zone_id is None:
            from_loose, movements = prepacking.load_loose_units(
                db, job, product, quantity, open_case.id if open_case is not None else None,
                payload.owner_crew_id, current_user.id,
            )
        from_shelf = quantity - from_loose
        if from_shelf:
            movements += bulk_stock.send_out(
                db,
                product,
                job,
                from_shelf,
                from_zone_id=payload.from_zone_id,
                owner=payload.owner_crew_id,
                user_id=current_user.id,
            )
            prepacking.replaced(db, job.id, product.id, from_shelf)
        req = db.scalar(
            select(JobRequirement)
            .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
            .with_for_update()
        )
        if req is not None:
            req.quantity_picked = int(req.quantity_picked or 0) + from_shelf
        message = f"{quantity} × {product.name} scanned out to job {job.job_code}"
        code, params = "bulk_scanned_out", {"quantity": quantity, "product": product.name, "job": job.job_code}
        open_case, message = named_open_case(db, payload, message, params)
        if open_case is not None and from_shelf:
            case_packing.add_units(db, job.id, product.id, open_case.id, from_shelf, current_user.id)
        scan_prepack.note_units_vehicle(db, job, product, quantity, payload, params, current_user.id)
        job_started = _start_job_on_scan_out(job)
    elif action == "job_prepack":
        into = prepacking.open_case(db, job, payload.into_case, payload.take_prepacked, current_user.id)
        movements = prepacking.prepack_units(
            db,
            job,
            product,
            quantity,
            into.id if into is not None else None,
            from_zone_id=payload.from_zone_id,
            owner=payload.owner_crew_id,
            user_id=current_user.id,
        )
        message = f"{quantity} × {product.name} prepacked for job {job.job_code}"
        code, params = "units_prepacked", {"quantity": quantity, "product": product.name, "job": job.job_code}
        _, message = named_open_case(db, payload, message, params)
    elif action == "job_load_home":
        message = f"{quantity} × {product.name} loaded for the way home"
        code, params = "units_loaded_home", {"quantity": quantity, "product": product.name, "job": job.job_code}
        scan_prepack.load_units_home(db, job, product, quantity, payload, params, current_user.id)
    elif action == "job_in":
        movements = bulk_stock.bring_back(
            db,
            product,
            job,
            quantity,
            to_zone_id=payload.zone_id,
            owner=payload.owner_crew_id,
            user_id=current_user.id,
        )
        zone_id = movements[0].to_zone_id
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
        movements = [
            bulk_stock.move(db, product, quantity, from_zone_id, payload.zone_id, user_id=current_user.id)
        ]
        zone_id = movements[0].to_zone_id
        zone = db.get(Zone, zone_id)
        message = f"Moved {quantity} × {product.name} to {zone.path}"
        code, params = "bulk_moved", {"quantity": quantity, "product": product.name, "zone": zone.path}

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


