"""Stock movements: the append-only record of where stock went, and its current state.

Every change to a device's job, zone or status goes through a function here, which
changes the device and appends a ``StockMovement`` in the same session, so the
current state on the device (``status``, ``current_job_id``, ``location_zone_id``)
and the ledger cannot drift apart. The caller commits.

Sub-rental units have no device rows: their on-hand count lives on
``Product.rental_on_hand`` and changes together with a product-level movement.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.device_status import DeviceStatus, transition_device
from app.domain.inventory.models import Device, InventoryAuditLog, Product, StockMovement
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.sites import ensure_same_site

# A status change to one of these takes the device out of stock for good or until found.
WRITE_OFF_STATUSES = frozenset({DeviceStatus.MISSING, DeviceStatus.RETIRED, DeviceStatus.SOLD})
# Packed in a case according to the register, but not with it right now.
_NOT_IN_CASE = WRITE_OFF_STATUSES | {DeviceStatus.IN_TRANSIT}


def record_movement(
    db: Session,
    *,
    reason: str,
    device: Device | None = None,
    product_id: int | None = None,
    owner_crew_id: int | None = None,
    quantity: int = 1,
    from_zone_id: int | None = None,
    to_zone_id: int | None = None,
    from_job_id: int | None = None,
    to_job_id: int | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    movement = StockMovement(
        reason=reason,
        device=device,
        product_id=product_id if product_id is not None else (device.product_id if device is not None else None),
        owner_crew_id=owner_crew_id,
        quantity=quantity,
        from_zone_id=from_zone_id,
        to_zone_id=to_zone_id,
        from_job_id=from_job_id,
        to_job_id=to_job_id,
        from_status=from_status,
        to_status=to_status,
        user_id=user_id,
        scan=scan,
    )
    db.add(movement)
    return movement


def set_device_status(
    db: Session,
    device: Device,
    target: str | DeviceStatus,
    *,
    user_id: int | None = None,
    reason: str | None = None,
    scan: InventoryAuditLog | None = None,
) -> bool:
    """Change a device's status by hand (or by a rule such as an open defect) and log it.

    ``reason`` replaces the movement reason (a stocktake passes ``stocktake``).
    Raises ``DeviceStatusError`` when the change is not allowed. Returns True when
    the status changed.
    """
    before = device.status
    if not transition_device(device, target):
        return False
    if before == DeviceStatus.MISSING:
        # Its missing follow-up (from a job's check-in) is found or written off now.
        from app.domain.jobs.returns import device_left_missing

        device_left_missing(db, device, user_id)
    if reason is None:
        reason = "write_off" if device.status in WRITE_OFF_STATUSES else "status_change"
    record_movement(
        db,
        reason=reason,
        device=device,
        from_zone_id=device.location_zone_id,
        to_zone_id=device.location_zone_id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
        scan=scan,
    )
    return True


def move_device(
    db: Session,
    device: Device,
    zone_id: int | None,
    *,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
    reason: str = "move",
) -> StockMovement | None:
    """Put a device in another zone and log it. Returns the movement, or None if it was already there."""
    before = device.location_zone_id
    if before == zone_id:
        return None
    ensure_same_site(db, before, zone_id)
    device.location_zone_id = zone_id
    return record_movement(
        db,
        reason=reason,
        device=device,
        from_zone_id=before,
        to_zone_id=zone_id,
        user_id=user_id,
        scan=scan,
    )


def move_case_contents(
    db: Session,
    case_device: Device,
    zone_id: int | None,
    *,
    user_id: int | None = None,
) -> list[StockMovement]:
    """What is packed in a case is where the case is, also in cases inside it. Returns the movements.

    A device that isn't with the case right now (out on a job, on its way to
    another site, lost or written off) keeps its own place.
    """
    movements: list[StockMovement] = []
    seen = {case_device.id}
    frontier = [case_device.id]
    while frontier:
        contents = db.scalars(select(Device).where(Device.case_device_id.in_(frontier)).order_by(Device.id)).all()
        frontier = []
        for device in contents:
            if device.id in seen or device.current_job_id is not None or device.status in _NOT_IN_CASE:
                continue
            seen.add(device.id)
            frontier.append(device.id)
            try:
                movement = move_device(db, device, zone_id, user_id=user_id)
            except ScanError:
                continue  # registered at another site, so it isn't in the case now
            if movement is not None:
                movements.append(movement)
    return movements


def scan_device_out(
    db: Session,
    device: Device,
    job_id: int,
    *,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Send a device out on a job: status ``in_use``, ``current_job_id`` set, movement logged."""
    before = device.status
    transition_device(device, DeviceStatus.IN_USE, by_scan=True)
    device.current_job_id = job_id
    return record_movement(
        db,
        reason="scan_out",
        device=device,
        from_zone_id=device.location_zone_id,
        to_job_id=job_id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
        scan=scan,
    )


def scan_device_in(
    db: Session,
    device: Device,
    *,
    to_zone_id: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Bring a device back from its job: ``current_job_id`` cleared, movement logged.

    A device marked out on the job becomes available, or goes to quarantine when
    its product is checked on return (``inspect_on_return``); one that went into
    maintenance or quarantine while out keeps that status.
    """
    before_status = device.status
    from_job_id = device.current_job_id
    if device.status == DeviceStatus.IN_USE:
        product = db.get(Product, device.product_id) if device.product_id is not None else None
        target = DeviceStatus.QUARANTINE if product is not None and product.inspect_on_return else DeviceStatus.AVAILABLE
        transition_device(device, target, by_scan=True)
    device.current_job_id = None
    if to_zone_id is not None:
        device.location_zone_id = to_zone_id
    return record_movement(
        db,
        reason="scan_in",
        device=device,
        from_job_id=from_job_id,
        to_zone_id=device.location_zone_id,
        from_status=before_status,
        to_status=device.status,
        user_id=user_id,
        scan=scan,
    )


def move_device_to_job(
    db: Session, device: Device, job_id: int, *, user_id: int | None = None
) -> StockMovement:
    """Send a device that is out on a job straight to another one: one movement, no visit to the warehouse."""
    from_job_id = device.current_job_id
    before = device.status
    transition_device(device, DeviceStatus.IN_USE, by_scan=True)
    device.current_job_id = job_id
    return record_movement(
        db,
        reason="job_move",
        device=device,
        from_job_id=from_job_id,
        to_job_id=job_id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
    )


def current_job_by_device(db: Session, device_ids: list[int]) -> dict[int, int]:
    """Map each device to the job it is scanned out to, from the stored current state."""
    if not device_ids:
        return {}
    rows = db.execute(
        select(Device.id, Device.current_job_id)
        .where(Device.id.in_(device_ids))
        .where(Device.current_job_id.is_not(None))
    ).all()
    return {int(device_id): int(job_id) for device_id, job_id in rows}


# --- Sub-rental units (no device rows) ---------------------------------------

# How each sub-rental scan changes the units on hand, and the movement reason.
RENTAL_SCAN_MOVEMENTS: dict[str, tuple[str, int]] = {
    "rental_receive": ("receive", 1),
    "rental_job_in": ("scan_in", 1),
    "rental_job_out": ("scan_out", -1),
    "rental_return_supplier": ("return_supplier", -1),
}


def lock_rental_product(db: Session, product_id: int) -> Product | None:
    """Load a product with its row locked, so two scans cannot both take the last unit."""
    # populate_existing: the scan already loaded this product, and the count it read
    # may have changed before the lock was granted.
    return db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def record_rental_scan(
    db: Session,
    product: Product,
    action: str,
    *,
    job_id: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Change a sub-rental product's units on hand for one scanned unit and log it."""
    reason, delta = RENTAL_SCAN_MOVEMENTS[action]
    product.rental_on_hand = max(int(product.rental_on_hand or 0) + delta, 0)
    return record_movement(
        db,
        reason=reason,
        product_id=product.id,
        quantity=1,
        from_job_id=job_id if reason == "scan_in" else None,
        to_job_id=job_id if reason == "scan_out" else None,
        user_id=user_id,
        scan=scan,
    )
