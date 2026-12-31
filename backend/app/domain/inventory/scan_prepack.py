"""Scans that prepack a job, load what is prepacked, load at the venue, and unload a case.

The rules are in jobs/prepacking.py and jobs/vehicle_loads.py. These handlers turn a scan into calls
there, and record it as every other scan (see scan_service.py).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from app.domain.inventory import bulk_stock
from app.domain.inventory.models import Device, Product, StockMovement
from app.domain.inventory.movements import lock_rental_product, scan_device_in
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.scan_support import (
    _announce_job_started,
    _device_label,
    _lock_devices_for_update,
    _resolve_job_for_scan,
    _scan_response,
    _start_job_on_scan_out,
    named_open_case,
)
from app.domain.inventory.schemas import InventoryScanRequest, InventoryScanResponse, ScannedCase
from app.domain.jobs import case_packing, prepacking, vehicle_loads
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job
from app.domain.realtime.events import emit_realtime_event

if TYPE_CHECKING:
    from app.domain.inventory.scan_service import ScanContext

# How many things that stay behind a message names.
NAMED = 5


def _names(devices: list[Device]) -> str:
    tags = [_device_label(device) for device in devices]
    return ", ".join(tags[:NAMED]) + (f" +{len(tags) - NAMED}" if len(tags) > NAMED else "")


def _is_case(ctx: ScanContext) -> bool:
    return ctx.product is not None and ctx.product.product_type == "case"


def _scanned_case(ctx: ScanContext) -> ScannedCase | None:
    if not _is_case(ctx):
        return None
    return ScannedCase(device_id=ctx.device.id, asset_tag=ctx.device.asset_tag, product_name=ctx.product.name)


def _finish(
    ctx: ScanContext,
    message: str,
    code: str,
    params: dict,
    *,
    devices: Iterable[Device] = (),
    movements: dict[int, StockMovement] | None = None,
    unit_movements: Iterable[StockMovement] = (),
    action: str,
    job_ids: Iterable[int] = (),
) -> InventoryScanResponse:
    """Record a device scan, with a quiet history row for everything that went with it, and commit."""
    db, device, job = ctx.db, ctx.device, ctx.job
    devices = list(devices) or [device]
    response = _scan_response(
        ctx.action, device, ctx.product, message, job_id=job.id, message_code=code, message_params=params
    )
    response.scanned_case = _scanned_case(ctx)
    response.affected_device_ids = [row.id for row in devices]
    response.affected_job_ids = sorted({job.id, *job_ids})
    movements = movements or {}
    scan = ctx.audit(response, details={"affected_device_ids": response.affected_device_ids})
    if device.id in movements:
        movements[device.id].scan = scan
    for movement in unit_movements:
        movement.scan = scan
    for row in devices:
        if row.id == device.id:
            continue
        quiet = ctx.audit(
            response, device_id=row.id, product_id=row.product_id,
            details={"scanned_case_device_id": device.id}, suppress_event=True,
        )
        if row.id in movements:
            movements[row.id].scan = quiet
    db.commit()
    for job_id in response.affected_job_ids:
        emit_realtime_event("jobs.updated", {"entity": "job_case", "action": action, "id": job_id})
    return response


def _announce_units(movements: Iterable[StockMovement], action: str) -> None:
    for product_id in sorted({movement.product_id for movement in movements}):
        emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": action, "id": product_id})


def _other_jobs(ctx: ScanContext) -> set[int]:
    """The jobs that lose something when this scan takes it."""
    if not ctx.payload.take_prepacked:
        return set()
    own = prepacking.item_of(ctx.db, ctx.device.id)
    rows = [own] if own is not None else []
    if _is_case(ctx):
        rows += prepacking.rows_inside(ctx.db, ctx.device.id, usual=True)
    return {row.job_id for row in rows if row.job_id is not None}


def _left_params(params: dict, left: list[Device], message: str) -> str:
    if not left:
        return message
    params["left"] = _names(left)
    return f"{message} (not with it: {params['left']})"


# --- Prepacking -------------------------------------------------------------------


def handle_prepack(ctx: ScanContext) -> InventoryScanResponse:
    """A device or a case is packed for the job, and stays in the warehouse."""
    db, device, payload = ctx.db, ctx.device, ctx.payload
    job = ctx.job = _resolve_job_for_scan(db, payload.job_code, going_out=True)
    if payload.open_case and not _is_case(ctx):
        raise ScanError(400, f"{_device_label(device)} is not a case", "target_not_a_case")
    prepacking.lock_with_contents(db, device)
    blocker = prepacking.blocker(db, job, device)
    if blocker:
        raise blocker

    params: dict = {"job": job.job_code}
    into = prepacking.open_case(db, job, payload.into_case, payload.take_prepacked, ctx.user.id)
    if into is not None and into.id == device.id:
        into = None
    own = prepacking.item_of(db, device.id)
    if own is not None and own.job_id == job.id and own.state == prepacking.PREPACKED:
        if into is not None and own.case_device_id != into.id:
            prepacking.move_in(db, job, own, into.id)
            _, message = named_open_case(db, payload, "Already prepacked", params)
            return _finish(ctx, message, "packed_in_case", params, action="prepack")
        if payload.open_case:
            return _finish(ctx, "The case is prepacked for the job", "case_opened", params, action="prepack")
        label = _device_label(device)
        raise ScanError(409, f"{label} is already prepacked", "already_prepacked", {"device": label, "job": job.job_code})

    prepacking.require_free(db, job, device, _is_case(ctx), payload.take_prepacked)
    if into is not None:
        inside = {row.device_id for row in prepacking.rows_inside(db, device.id, usual=True)}
        if into.id in inside:
            raise ScanError(400, "A case cannot be packed in a case inside it", "move_into_itself")
    others = _other_jobs(ctx)
    result = prepacking.claim(db, job, device, into.id if into is not None else None, ctx.user.id)
    message = f"Prepacked for job {job.job_code}"
    if payload.into_case and into is None and device.asset_tag != payload.into_case:
        params["case_not_used"] = payload.into_case
    elif into is not None:
        params["into_case"] = into.asset_tag
        message = f"{message}, in {into.asset_tag}"
    message = _left_params(params, result.left, message)
    return _finish(ctx, message, "prepacked", params, devices=result.devices, action="prepack", job_ids=others)


def handle_prepack_rental(ctx: ScanContext, product: Product) -> InventoryScanResponse:
    """Sub-rented units have no devices: one scan is one unit, or as many as the quantity says."""
    db, payload = ctx.db, ctx.payload
    ctx.product = product
    if payload.open_case:
        raise ScanError(400, f"{product.name} is not a case", "target_not_a_case")
    job = ctx.job = _resolve_job_for_scan(db, payload.job_code, going_out=True)
    product = ctx.product = lock_rental_product(db, product.id) or product
    into = prepacking.open_case(db, job, payload.into_case, payload.take_prepacked, ctx.user.id)
    quantity = payload.quantity or 1
    prepacking.prepack_rental(db, job, product, quantity, into.id if into is not None else None, ctx.user.id)
    params: dict = {"quantity": quantity, "product": product.name, "job": job.job_code}
    if into is not None:
        params["into_case"] = into.asset_tag
    response = InventoryScanResponse(
        success=True,
        message=f"{quantity} × {product.name} prepacked for job {job.job_code}",
        message_code="units_prepacked",
        message_params=params,
        action=ctx.action,
        asset_tag=ctx.scan_code,
        product_id=product.id,
        product_name=product.name,
        job_id=job.id,
        quantity=quantity,
    )
    response.affected_job_ids = [job.id]
    ctx.audit(response)
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job_case", "action": "prepack", "id": job.id})
    return response


# --- Loading ----------------------------------------------------------------------


def load_prepacked(ctx: ScanContext, open_case: Device | None) -> InventoryScanResponse | None:
    """A scan out of something that is prepacked, or that lies in a case.

    None when it is neither: then it is scanned out as always. The caller checked that the device
    itself can go out.
    """
    db, device, job, payload = ctx.db, ctx.device, ctx.job, ctx.payload
    own = prepacking.item_of(db, device.id)
    inside = prepacking.rows_inside(db, device.id, usual=True) if _is_case(ctx) else []
    if own is None and not inside and not (_is_case(ctx) and prepacking.loose_from_case(db, job, device)):
        return None
    prepacking.lock_with_contents(db, device)
    prepacking.require_free(db, job, device, _is_case(ctx), payload.take_prepacked)
    for_this_job = own is not None and own.job_id == job.id and own.state == prepacking.PREPACKED
    if own is not None and not for_this_job and not inside and prepacking.holder(db, own) is None:
        # It lay in a case that nobody unpacked. Now it is somewhere else.
        db.delete(own)
        db.flush()
        return None
    others = _other_jobs(ctx)
    left = [] if for_this_job else prepacking.claim(db, job, device, None, ctx.user.id).left
    result = prepacking.load_device(db, job, device, open_case, ctx.user.id)
    left += result.left
    vehicle_loads.forget(db, job.id, [row.id for row in result.devices])
    params: dict = {"job": job.job_code, "units": len(result.devices) + sum(row.quantity for row in result.unit_movements)}
    is_case = _is_case(ctx)
    message = "Loaded the case and what is packed in it" if is_case else "Loaded"
    if payload.into_case and (open_case is None or open_case.id != device.id):
        _, message = named_open_case(db, payload, message, params)
    note_vehicle(ctx, device, params)
    message = _left_params(params, left, message)
    job_started = _start_job_on_scan_out(job)
    response = _finish(
        ctx, message, "case_loaded" if is_case else "loaded", params, devices=result.devices,
        movements=result.movements, unit_movements=result.unit_movements, action="load", job_ids=others,
    )
    _announce_units(result.unit_movements, "load")
    if job_started is not None:
        _announce_job_started(db, job, job_started, ctx.user, ctx.background_tasks)
    return response


def note_vehicle(ctx: ScanContext, device: Device, params: dict) -> bool:
    """Store that what was scanned out went in the vehicle that is being loaded, if any."""
    vehicle = vehicle_loads.find_vehicle(ctx.db, ctx.payload.vehicle_id)
    if vehicle is None:
        return False
    params["vehicle"] = vehicle.name
    return vehicle_loads.load_device(ctx.db, ctx.job, device, vehicle, vehicle_loads.OUT, ctx.user.id)


def note_units_vehicle(db, job: Job, product: Product, quantity: int, payload: InventoryScanRequest, params: dict, user_id: int) -> None:
    """The same for units. In a case they go where the case goes."""
    vehicle = vehicle_loads.find_vehicle(db, payload.vehicle_id)
    if vehicle is None:
        return
    params["vehicle"] = vehicle.name
    case = case_packing.find_open_case(db, payload.into_case) if payload.into_case else None
    if case is None:
        vehicle_loads.load_units(db, job, product.id, quantity, vehicle, vehicle_loads.OUT, user_id)
    elif case.current_job_id == job.id:
        vehicle_loads.load_device(db, job, case, vehicle, vehicle_loads.OUT, user_id)


# --- At the venue, on the way home ------------------------------------------------


def _case_at_venue(db, job: Job, code: str | None) -> Device | None:
    if not code:
        return None
    case = case_packing.find_open_case(db, code)
    if case is not None and case.current_job_id != job.id:
        raise ScanError(409, f"{case.asset_tag} is not out on this job", "case_not_on_job", {"case": case.asset_tag})
    return case


def handle_load_home(ctx: ScanContext) -> InventoryScanResponse:
    """Something goes in a vehicle at the venue. It stays out on the job until it is checked in."""
    db, payload = ctx.db, ctx.payload
    job = ctx.job = _resolve_job_for_scan(db, payload.job_code)
    device = ctx.device = _lock_devices_for_update(db, [ctx.device])[0]
    label = _device_label(device)
    if payload.open_case and not _is_case(ctx):
        raise ScanError(400, f"{label} is not a case", "target_not_a_case")
    if device.current_job_id != job.id:
        raise ScanError(
            409, f"{label} is not out on job {job.job_code}", "device_not_on_job", {"device": label, "job": job.job_code}
        )
    into = _case_at_venue(db, job, payload.into_case)
    if into is not None and into.id == device.id:
        into = None
    params: dict = {"job": job.job_code}
    vehicle = vehicle_loads.find_vehicle(db, payload.vehicle_id)
    links = case_packing.case_links(db, job.id, [device])
    moved = into is not None and links[device.id] != into.id
    if moved:
        case_packing.move_to_case(db, job, device, into, ctx.user.id)
    elif into is None and links[device.id] is not None and not vehicle_loads.is_loaded_home(db, job, device):
        # Scanned by itself while its case is still standing there: it goes in the vehicle loose.
        case_packing.move_to_case(db, job, device, None, ctx.user.id)
    was_loaded = vehicle_loads.is_loaded_home(db, job, device)
    if vehicle is not None or not was_loaded:
        changed = vehicle_loads.load_device(db, job, device, vehicle, vehicle_loads.HOME, ctx.user.id)
    else:
        changed = False
    if not changed and not moved and not payload.open_case:
        raise ScanError(409, f"{label} is already loaded", "already_loaded", {"device": label, "job": job.job_code})
    message = "Loaded for the way home"
    if into is not None:
        params["into_case"] = into.asset_tag
    if vehicle is not None:
        params["vehicle"] = vehicle.name
    return _finish(ctx, message, "loaded_home", params, action="load_home")


def load_units_home(
    db, job: Job, product: Product, quantity: int, payload: InventoryScanRequest, params: dict, user_id: int
) -> None:
    """Units go in a vehicle at the venue, in the open case or loose. The caller has locked the product."""
    left = vehicle_loads.units_left_at_venue(db, job, product.id)
    if quantity > left:
        raise ScanError(
            409, f"Only {left} of {product.name} left at the venue", "units_not_at_venue", {"product": product.name, "count": left}
        )
    into = _case_at_venue(db, job, payload.into_case)
    vehicle = vehicle_loads.find_vehicle(db, payload.vehicle_id)
    if vehicle is not None:
        params["vehicle"] = vehicle.name
    if into is None:
        vehicle_loads.load_units(db, job, product.id, quantity, vehicle, vehicle_loads.HOME, user_id)
        return
    params["into_case"] = into.asset_tag
    case_packing.move_units(db, job, product.id, quantity, None, into, user_id)
    if vehicle is not None or not vehicle_loads.is_loaded_home(db, job, into):
        vehicle_loads.load_device(db, job, into, vehicle, vehicle_loads.HOME, user_id)


# --- Unloading --------------------------------------------------------------------


def handle_unload(ctx: ScanContext) -> InventoryScanResponse | None:
    """A case is back from its job with everything that was packed in it. That is unpacked later.

    None when the scan isn't of a case that is out: then it is an ordinary check-in.
    """
    db, device = ctx.db, ctx.device
    if not _is_case(ctx) or device.current_job_id is None:
        return None
    job = db.get(Job, device.current_job_id)
    if job is None:
        return None
    ctx.job = job
    inside, links = prepacking.on_job_inside(db, job, device)
    devices = _lock_devices_for_update(db, [device, *inside])
    devices = [row for row in devices if row.current_job_id == job.id]
    if device not in devices:
        return None
    case_ids = {row.id for row in devices}
    in_cases = case_packing.units_in_cases(db, job.id, case_ids)
    unit_movements: list[StockMovement] = []
    units = 0
    for case_id, product_id, quantity in in_cases:
        product = bulk_stock.lock_product(db, product_id)
        # Some may have been counted back, or booked as used, already.
        quantity = min(quantity, job_returns.product_outstanding(db, job.id, product_id))
        if product is None or quantity <= 0:
            continue
        unit_movements += prepacking.units_came_back(db, job, product, quantity, case_id, ctx.user.id)
        job_returns.reduce_picked(db, job.id, product_id, quantity)
        db.flush()
        job_returns.product_returned(db, job.id, product_id, ctx.user.id)
        units += quantity
    movements = {}
    for row in devices:
        job_returns.reduce_picked(db, job.id, row.product_id, 1)
        movements[row.id] = scan_device_in(db, row, user_id=ctx.user.id)
        job_returns.device_returned(db, job.id, row.id, ctx.user.id)
        if row.id != device.id:
            prepacking.came_back(db, job, row, links[row.id], ctx.user.id)
    db.flush()
    params = {"job": job.job_code, "units": len(devices) - 1 + units}
    response = _finish(
        ctx, "The case is back, with what was packed in it", "case_unloaded", params, devices=devices,
        movements=movements, unit_movements=unit_movements, action="unload",
    )
    _announce_units(unit_movements, "unload")
    return response
