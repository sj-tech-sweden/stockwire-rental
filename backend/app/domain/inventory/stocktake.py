"""Stocktake: count what is on the shelves and correct the system to match.

A count (``StocktakeSession``) covers a zone and every zone under it, a list of
products, or those products in that zone. It goes through three steps:

1. ``open``: people scan devices and enter quantities for bulk products, per
   zone. Each count is a ``StocktakeLine`` keyed so that entering it again (an
   offline queue replaying, a second person) updates it instead of adding one.
   A bulk count remembers what the shelf held when it was entered, so units
   that go out or come back during the count are not undone later.
2. ``review``: :func:`submit` adds a line for every device the system expects
   in the count and bulk stock nobody counted, and gives each line a variance
   (missing, found, wrong location, quantity difference, ...). A person can
   untick lines they don't want applied, or reopen the count.
3. ``applied``: :func:`apply` changes stock for the ticked lines, each through
   the inventory movement helpers with reason ``stocktake`` and an audit row,
   so it shows in the device's history. A line whose stock changed since
   review is skipped rather than overwritten.

Devices out on a job, retired or sold are never changed here: they are shown
for a person to check in or look into. The caller commits.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Collection
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.inventory import bulk_stock, stock_owners
from app.domain.inventory.device_status import DeviceStatus, DeviceStatusError
from app.domain.inventory.models import (
    Device,
    InventoryAuditLog,
    Product,
    StockLevel,
    StockMovement,
    StocktakeLine,
    StocktakeSession,
    Zone,
)
from app.domain.inventory.movements import move_device, record_movement, set_device_status
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.sites import site_of_zone_id
from app.domain.jobs.models import PackedItem
from app.domain.jobs.prepacking import items_of, rows_inside

# Devices the system has on a shelf: these are expected in a count.
AT_HOME_STATUSES = (
    DeviceStatus.AVAILABLE,
    DeviceStatus.RESERVED,
    DeviceStatus.MAINTENANCE,
    DeviceStatus.QUARANTINE,
)

# Variances that change stock when applied. The rest are for a person to look at.
ACTIONABLE_VARIANCES = frozenset({"missing", "found", "wrong_location", "unexpected", "quantity"})


def _now() -> datetime:
    return datetime.now(UTC)


def _device_key(device_id: int) -> str:
    return f"d:{device_id}"


def _bulk_key(product_id: int, zone_id: int) -> str:
    return f"b:{product_id}:{zone_id}"


def _device_label(device: Device) -> str:
    return device.asset_tag or device.serial_number or f"Device #{device.id}"


# --- Scope -------------------------------------------------------------------


def zone_subtree(db: Session, zone_id: int) -> list[int]:
    """The zone and every zone under it, the zone first."""
    children: dict[int, list[int]] = defaultdict(list)
    for zid, parent_id in db.execute(select(Zone.id, Zone.parent_id)).all():
        if parent_id is not None:
            children[int(parent_id)].append(int(zid))
    seen: list[int] = []
    stack = [zone_id]
    while stack:
        current = stack.pop()
        if current in seen:  # a loop in the tree must not hang the count
            continue
        seen.append(current)
        stack.extend(sorted(children.get(current, []), reverse=True))
    return seen


def scope_zone_ids(db: Session, session: StocktakeSession) -> list[int] | None:
    """Zones the count covers, or None when it covers every zone (a product count)."""
    if session.scope_zone_id is None:
        return None
    return zone_subtree(db, session.scope_zone_id)


def scope_product_ids(session: StocktakeSession) -> set[int] | None:
    if not session.scope_product_ids:
        return None
    return {int(product_id) for product_id in session.scope_product_ids}


def never_counted_bulk_products(db: Session) -> list[int]:
    """Bulk products that have never had stock: a first count puts them on the shelf.

    Products switched to bulk (all consumables, after migration 0119) start at
    zero, and nothing tells the system what is on the shelf until someone counts.
    """
    has_movement = (
        select(StockMovement.id)
        .where(StockMovement.product_id == Product.id, StockMovement.device_id.is_(None))
        .exists()
    )
    has_stock = select(StockLevel.id).where(StockLevel.product_id == Product.id, StockLevel.on_hand > 0).exists()
    return list(
        db.scalars(
            select(Product.id)
            .where(Product.tracking_mode == bulk_stock.TrackingMode.BULK, ~has_movement, ~has_stock)
            .order_by(Product.name, Product.id)
        ).all()
    )


# --- Sessions --------------------------------------------------------------------


def create_session(
    db: Session,
    *,
    name: str | None,
    scope_zone_id: int | None,
    product_ids: list[int] | None,
    first_count: bool = False,
    notes: str | None = None,
    user_id: int | None = None,
) -> StocktakeSession:
    """Start a count. ``first_count`` picks every bulk product never counted yet."""
    zone = None
    if scope_zone_id is not None:
        zone = db.get(Zone, scope_zone_id)
        if zone is None:
            raise ScanError(404, "Location not found", "location_not_found")
    ids = sorted({int(product_id) for product_id in (product_ids or [])})
    if first_count:
        ids = sorted(set(ids) | set(never_counted_bulk_products(db)))
        if not ids:
            raise ScanError(409, "Every product counted by quantity has been counted", "stocktake_nothing_to_count")
    if ids:
        found = set(db.scalars(select(Product.id).where(Product.id.in_(ids))).all())
        if len(found) != len(ids):
            raise ScanError(404, "Product not found", "stocktake_product_not_found")
    if zone is None and not ids:
        raise ScanError(400, "Choose a location or products to count", "stocktake_scope_required")
    default_name = f"{len(ids)} products" if zone is None else zone.path if len(zone.path) <= 255 else zone.name
    session = StocktakeSession(
        name=(name or "").strip() or default_name,
        status="open",
        scope_zone_id=zone.id if zone is not None else None,
        scope_product_ids=ids or None,
        notes=(notes or "").strip() or None,
        created_by_user_id=user_id,
        created_at=_now(),
    )
    db.add(session)
    db.flush()
    return session


def _require_status(session: StocktakeSession, *statuses: str) -> None:
    if session.status not in statuses:
        raise ScanError(
            409,
            f"This count is {session.status}",
            "stocktake_wrong_status",
            {"status": session.status},
        )


def _require_scope(session: StocktakeSession) -> None:
    """Refuse a count whose location was deleted: with no scope left it would
    cover the whole inventory and list everything nobody counted as missing."""
    if session.scope_zone_id is None and not session.scope_product_ids:
        raise ScanError(
            409,
            "The location this count was for has been deleted; cancel the count",
            "stocktake_scope_lost",
        )


def _require_zone_in_scope(db: Session, session: StocktakeSession, zone_id: int | None) -> Zone:
    if zone_id is None:
        raise ScanError(400, "Choose the location you are counting", "bulk_zone_required")
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise ScanError(404, "Location not found", "location_not_found")
    zones = scope_zone_ids(db, session)
    if zones is not None and zone.id not in zones:
        raise ScanError(
            400, f"{zone.path} is not part of this count", "stocktake_zone_out_of_scope", {"zone": zone.path}
        )
    return zone


def _require_product_in_scope(session: StocktakeSession, product: Product) -> None:
    products = scope_product_ids(session)
    if products is not None and product.id not in products:
        raise ScanError(
            400,
            f"{product.name} is not part of this count",
            "stocktake_product_out_of_scope",
            {"product": product.name},
        )


def _line(db: Session, session: StocktakeSession, key: str) -> StocktakeLine | None:
    return db.scalar(select(StocktakeLine).where(StocktakeLine.session_id == session.id, StocktakeLine.line_key == key))


def _upsert_line(db: Session, session: StocktakeSession, key: str, **values) -> StocktakeLine:
    line = _line(db, session, key)
    if line is None:
        line = StocktakeLine(session_id=session.id, line_key=key)
        db.add(line)
    for name, value in values.items():
        setattr(line, name, value)
    db.flush()
    return line


# --- Counting ----------------------------------------------------------------------


def count_device(
    db: Session, session: StocktakeSession, device: Device, zone_id: int | None, *, user_id: int | None = None
) -> list[StocktakeLine]:
    """A device was seen in a zone. A case counts the devices packed in it too."""
    _require_status(session, "open")
    zone = _require_zone_in_scope(db, session, zone_id)
    product = db.get(Product, device.product_id) if device.product_id is not None else None
    if product is not None:
        _require_product_in_scope(session, product)
    now = _now()
    devices = [device]
    contents = db.scalars(select(Device).where(Device.case_device_id == device.id).order_by(Device.id)).all()
    # What is packed in another case right now isn't here, and what is packed in this one is.
    elsewhere = items_of(db, [row.id for row in contents])
    devices += [row for row in contents if row.id not in elsewhere]
    inside = [row.device_id for row in rows_inside(db, device.id, usual=True) if row.device_id is not None]
    if inside:
        devices += db.scalars(select(Device).where(Device.id.in_(inside)).order_by(Device.id)).all()
    products = scope_product_ids(session)
    lines = []
    for item in devices:
        if item is not device and products is not None and item.product_id not in products:
            continue
        lines.append(
            _upsert_line(
                db,
                session,
                _device_key(item.id),
                device_id=item.id,
                product_id=item.product_id,
                zone_id=zone.id,
                counted_quantity=1,
                counted_at=now,
                counted_by_user_id=user_id,
            )
        )
    return lines


def uncount_device(db: Session, session: StocktakeSession, device_id: int) -> None:
    """Take back a device scanned by mistake."""
    _require_status(session, "open")
    line = _line(db, session, _device_key(device_id))
    if line is not None:
        db.delete(line)
        db.flush()


def count_bulk(
    db: Session,
    session: StocktakeSession,
    product: Product,
    zone_id: int | None,
    counted: int | None,
    *,
    expected: int | None = None,
    owner: int | None = None,
    user_id: int | None = None,
) -> StocktakeLine:
    """Units of a bulk product counted on a shelf. Entering it again replaces the count.

    ``expected`` is what the shelf held as the phone saw it, sent with a count
    queued offline: the queue may replay after units went out or came back, and
    those must not show up as a difference. Without it the shelf is read now.
    ``owner`` is whose the units found in a location without any are, or with ``expected``
    whose the shelf's were then.
    """
    _require_status(session, "open")
    if not bulk_stock.is_bulk(product):
        raise ScanError(400, f"{product.name} is not counted by quantity", "product_not_bulk", {"product": product.name})
    _require_product_in_scope(session, product)
    zone = _require_zone_in_scope(db, session, zone_id)
    if counted is None or int(counted) < 0:
        raise ScanError(400, "The counted quantity can't be below zero", "bulk_quantity_invalid")
    level = db.scalar(
        select(StockLevel).where(
            StockLevel.product_id == product.id, StockLevel.zone_id == zone.id, StockLevel.on_hand > 0
        )
    )
    if level is not None and (owner is None or expected is None):
        stored = level.owner_crew_id
    else:
        stored = stock_owners.owner_to_store(db, product, owner)
    if expected is not None and int(expected) >= 0:
        on_hand = int(expected)
    else:
        on_hand = int(level.on_hand) if level is not None else 0
    return _upsert_line(
        db,
        session,
        _bulk_key(product.id, zone.id),
        product_id=product.id,
        zone_id=zone.id,
        owner_crew_id=stored,
        counted_quantity=int(counted),
        expected_quantity=on_hand,
        counted_at=_now(),
        counted_by_user_id=user_id,
    )


def find_device_by_code(db: Session, code: str) -> Device | None:
    """The device whose asset tag is the code, or the only one with that barcode, QR, RFID or serial."""
    code = (code or "").strip()
    if not code:
        return None
    device = db.scalar(select(Device).where(Device.asset_tag == code))
    if device is not None:
        return device
    matches = db.scalars(
        select(Device)
        .where((Device.barcode == code) | (Device.qr_code == code) | (Device.rfid == code) | (Device.serial_number == code))
        .order_by(Device.id)
        .limit(2)
    ).all()
    if len(matches) > 1:
        raise ScanError(
            409,
            f"Code {code} matches several devices; scan the asset tag",
            "ambiguous_code",
            {"code": code},
        )
    return matches[0] if matches else None


def scan(
    db: Session,
    session: StocktakeSession,
    code: str,
    zone_id: int | None,
    quantity: int | None,
    *,
    owner: int | None = None,
    user_id: int | None = None,
) -> dict:
    """Count whatever a scanned code is. A bulk product needs a quantity: without
    one the answer names the product so the phone can ask for it."""
    _require_status(session, "open")
    device = find_device_by_code(db, code)
    if device is not None:
        lines = count_device(db, session, device, zone_id, user_id=user_id)
        return {"kind": "device", "device_id": device.id, "counted_devices": len(lines), "product_id": device.product_id}
    product = bulk_stock.find_bulk_product_by_scan_code(db, code)
    if product is not None:
        if quantity is None:
            _require_product_in_scope(session, product)
            _require_zone_in_scope(db, session, zone_id)
            return {"kind": "bulk_quantity_required", "product_id": product.id, "product_name": product.name}
        count_bulk(db, session, product, zone_id, quantity, owner=owner, user_id=user_id)
        return {"kind": "bulk", "product_id": product.id, "product_name": product.name}
    raise ScanError(404, f"Nothing found for code {code}", "device_not_found", {"code": code})


# --- Review ----------------------------------------------------------------------


def _expected_devices(db: Session, session: StocktakeSession) -> list[Device]:
    # What is packed for a job, or came back in a case and isn't unpacked, is in that case and not on its
    # shelf. So it isn't missing there, and it may be counted anywhere.
    in_a_case = select(PackedItem.device_id).where(PackedItem.device_id.is_not(None), PackedItem.state != "taken")
    query = select(Device).where(
        Device.status.in_(AT_HOME_STATUSES), Device.current_job_id.is_(None), Device.id.not_in(in_a_case)
    )
    zones = scope_zone_ids(db, session)
    if zones is not None:
        query = query.where(Device.location_zone_id.in_(zones))
    products = scope_product_ids(session)
    if products is not None:
        query = query.where(Device.product_id.in_(products))
    return list(db.scalars(query.order_by(Device.id)).all())


def _expected_levels(db: Session, session: StocktakeSession) -> list[StockLevel]:
    query = (
        select(StockLevel)
        .join(Product, Product.id == StockLevel.product_id)
        .where(StockLevel.on_hand > 0, Product.tracking_mode == bulk_stock.TrackingMode.BULK)
    )
    zones = scope_zone_ids(db, session)
    if zones is not None:
        query = query.where(StockLevel.zone_id.in_(zones))
    products = scope_product_ids(session)
    if products is not None:
        query = query.where(StockLevel.product_id.in_(products))
    return list(db.scalars(query.order_by(StockLevel.product_id, StockLevel.zone_id)).all())


def _other_site(db: Session, from_zone_id: int | None, to_zone_id: int | None) -> bool:
    """True when moving between the two zones would cross sites (that takes a transfer)."""
    if from_zone_id is None or to_zone_id is None or from_zone_id == to_zone_id:
        return False
    return site_of_zone_id(db, from_zone_id) != site_of_zone_id(db, to_zone_id)


def _device_variance(
    db: Session, device: Device | None, line: StocktakeLine, zones: list[int] | None, packed: Collection[int] = ()
) -> str:
    if device is None:
        return "match"  # deleted since it was counted: nothing to change
    if line.zone_id is None:
        # Counted in a location deleted since then: it was seen, so it is not missing.
        return "match" if line.counted_at is not None else "missing"
    if device.current_job_id is not None:
        return "out_on_job"
    if device.status == DeviceStatus.IN_TRANSIT:
        return "in_transit"
    if device.status in (DeviceStatus.RETIRED, DeviceStatus.SOLD):
        return "written_off"
    if device.status == DeviceStatus.MISSING:
        # Lost devices can't go on a transfer, so one found at another site is
        # simply found where it was counted.
        return "found"
    if device.id in packed:
        return "match"
    if device.case_device_id is not None and device.location_zone_id is None:
        # Packed in a case: it has no location of its own, it is wherever the case is.
        return "match"
    if _other_site(db, device.location_zone_id, line.zone_id):
        return "other_site"
    if device.location_zone_id == line.zone_id:
        return "match"
    if zones is not None and device.location_zone_id not in zones:
        return "unexpected"
    return "wrong_location"


def submit(db: Session, session: StocktakeSession, *, user_id: int | None = None) -> StocktakeSession:
    """Finish counting: work out each line's variance and put the count up for review."""
    _require_status(session, "open")
    _require_scope(session)
    zones = scope_zone_ids(db, session)
    for device in _expected_devices(db, session):
        line = _line(db, session, _device_key(device.id))
        if line is None:
            _upsert_line(
                db,
                session,
                _device_key(device.id),
                device_id=device.id,
                product_id=device.product_id,
                counted_quantity=0,
            )
    for level in _expected_levels(db, session):
        if _line(db, session, _bulk_key(level.product_id, level.zone_id)) is None:
            _upsert_line(
                db,
                session,
                _bulk_key(level.product_id, level.zone_id),
                product_id=level.product_id,
                zone_id=level.zone_id,
                owner_crew_id=level.owner_crew_id,
                expected_quantity=int(level.on_hand),
            )

    lines = list(db.scalars(select(StocktakeLine).where(StocktakeLine.session_id == session.id)).all())
    devices = {
        device.id: device
        for device in db.scalars(
            select(Device).where(Device.id.in_([line.device_id for line in lines if line.device_id is not None]))
        ).all()
    }
    packed = items_of(db, list(devices))
    for line in lines:
        if line.line_key.startswith("d:"):
            device = devices.get(line.device_id) if line.device_id is not None else None
            line.expected_zone_id = device.location_zone_id if device is not None else None
            line.variance = _device_variance(db, device, line, zones, packed)
        elif line.counted_quantity is None:
            line.variance = "not_counted"
        elif int(line.counted_quantity) != int(line.expected_quantity or 0):
            line.variance = "quantity"
        else:
            line.variance = "match"
        line.accepted = line.variance in ACTIONABLE_VARIANCES
        line.outcome = None
    session.status = "review"
    session.submitted_at = _now()
    db.flush()
    return session


def reopen(db: Session, session: StocktakeSession) -> StocktakeSession:
    """Go back to counting: drop the lines review added and keep what was counted."""
    _require_status(session, "review")
    for line in list(db.scalars(select(StocktakeLine).where(StocktakeLine.session_id == session.id)).all()):
        if line.counted_at is None:
            db.delete(line)
            continue
        line.variance = None
        line.expected_zone_id = None
        line.accepted = True
    session.status = "open"
    session.submitted_at = None
    db.flush()
    return session


def set_accepted(db: Session, session: StocktakeSession, line_id: int, accepted: bool) -> StocktakeLine:
    _require_status(session, "review")
    line = db.get(StocktakeLine, line_id)
    if line is None or line.session_id != session.id:
        raise ScanError(404, "Line not found", "stocktake_line_not_found")
    if accepted and line.variance not in ACTIONABLE_VARIANCES:
        raise ScanError(400, "This line has nothing to apply", "stocktake_line_not_actionable")
    line.accepted = bool(accepted)
    db.flush()
    return line


def cancel(db: Session, session: StocktakeSession) -> StocktakeSession:
    _require_status(session, "open", "review")
    session.status = "cancelled"
    db.flush()
    return session


# --- Applying ----------------------------------------------------------------------

_MESSAGES = {
    "stocktake_missing": "Not found in stocktake {session}: marked missing",
    "stocktake_found": "Found in stocktake {session} in {zone}",
    "stocktake_moved": "Stocktake {session}: found in {zone}",
    "stocktake_quantity": "Stocktake {session}: {counted} counted in {zone} (was {expected})",
}


def _audit(
    db: Session,
    session: StocktakeSession,
    code: str,
    *,
    user_id: int | None,
    device: Device | None = None,
    product_id: int | None = None,
    zone: Zone | None = None,
    **params,
) -> InventoryAuditLog:
    params = {"session": session.name, "zone": zone.path if zone is not None else "", **params}
    row = InventoryAuditLog(
        source="stocktake",
        action="stocktake",
        success=True,
        message=_MESSAGES[code].format(**params)[:500],
        user_id=user_id,
        device_id=device.id if device is not None else None,
        product_id=product_id if product_id is not None else (device.product_id if device is not None else None),
        zone_id=zone.id if zone is not None else None,
        details_json=json.dumps(
            {"stocktake_id": session.id, "message_code": code, "message_params": params}, ensure_ascii=True
        ),
    )
    db.add(row)
    return row


def _apply_device_line(db: Session, session: StocktakeSession, line: StocktakeLine, user_id: int | None) -> bool:
    device = db.get(Device, line.device_id) if line.device_id is not None else None
    if device is None or device.current_job_id is not None:
        return False
    zone = db.get(Zone, line.zone_id) if line.zone_id is not None else None
    crosses_site = zone is not None and _other_site(db, device.location_zone_id, zone.id)
    if crosses_site and line.variance != "found":
        return False  # moved to another site since review: that takes a transfer
    try:
        if line.variance == "missing":
            if device.status not in AT_HOME_STATUSES or device.location_zone_id != line.expected_zone_id:
                return False
            audit = _audit(db, session, "stocktake_missing", user_id=user_id, device=device,
                           zone=db.get(Zone, device.location_zone_id) if device.location_zone_id else None)
            set_device_status(db, device, DeviceStatus.MISSING, user_id=user_id, reason="stocktake", scan=audit)
            return True
        if zone is None:
            return False
        if line.variance == "found":
            if device.status != DeviceStatus.MISSING:
                return False
            audit = _audit(db, session, "stocktake_found", user_id=user_id, device=device, zone=zone)
            set_device_status(db, device, DeviceStatus.AVAILABLE, user_id=user_id, reason="stocktake", scan=audit)
            if crosses_site:
                # A plain move refuses to cross sites (that is a transfer), but a
                # lost device turning up elsewhere is found there, not moved.
                before = device.location_zone_id
                device.location_zone_id = zone.id
                record_movement(
                    db, reason="stocktake", device=device, from_zone_id=before, to_zone_id=zone.id,
                    user_id=user_id, scan=audit,
                )
            else:
                move_device(db, device, zone.id, user_id=user_id, scan=audit, reason="stocktake")
            return True
        if line.variance in ("wrong_location", "unexpected"):
            if device.status not in AT_HOME_STATUSES or device.location_zone_id != line.expected_zone_id:
                return False
            audit = _audit(db, session, "stocktake_moved", user_id=user_id, device=device, zone=zone)
            move_device(db, device, zone.id, user_id=user_id, scan=audit, reason="stocktake")
            return True
    except DeviceStatusError:
        return False
    return False


def _apply_bulk_line(db: Session, session: StocktakeSession, line: StocktakeLine, user_id: int | None) -> bool:
    if line.product_id is None or line.zone_id is None or line.counted_quantity is None:
        return False
    product = bulk_stock.lock_product(db, line.product_id)
    zone = db.get(Zone, line.zone_id)
    if product is None or zone is None or not bulk_stock.is_bulk(product):
        return False
    owner = line.owner_crew_id if line.owner_crew_id is not None else stock_owners.PRODUCT_OWNER
    shelf = [level for level in bulk_stock.levels_for_product(db, product.id) if level.zone_id == zone.id]
    if any(not stock_owners.belongs_to(product, level.owner_crew_id, owner) for level in shelf):
        return False  # somebody else's units by now
    audit = _audit(
        db,
        session,
        "stocktake_quantity",
        user_id=user_id,
        product_id=product.id,
        zone=zone,
        counted=int(line.counted_quantity),
        expected=int(line.expected_quantity or 0),
    )
    movement = bulk_stock.apply_count(
        db,
        product,
        zone.id,
        int(line.counted_quantity),
        int(line.expected_quantity or 0),
        owner=owner,
        user_id=user_id,
        scan=audit,
    )
    if movement is None:
        db.expunge(audit)
        return False
    return True


def apply(db: Session, session: StocktakeSession, *, user_id: int | None = None) -> dict:
    """Change stock for every ticked line. Returns what was applied and skipped,
    and the devices and products that changed (for realtime events)."""
    _require_status(session, "review")
    _require_scope(session)
    lines = list(
        db.scalars(
            select(StocktakeLine).where(StocktakeLine.session_id == session.id).order_by(StocktakeLine.id)
        ).all()
    )
    applied = skipped = 0
    device_ids: list[int] = []
    product_ids: set[int] = set()
    for line in lines:
        if not line.accepted or line.variance not in ACTIONABLE_VARIANCES:
            continue
        if line.line_key.startswith("d:"):
            done = _apply_device_line(db, session, line, user_id)
            if done and line.device_id is not None:
                device_ids.append(line.device_id)
        else:
            done = _apply_bulk_line(db, session, line, user_id)
            if done and line.product_id is not None:
                product_ids.add(line.product_id)
        line.outcome = "applied" if done else "skipped"
        if done:
            applied += 1
        else:
            skipped += 1
    session.status = "applied"
    session.applied_at = _now()
    session.applied_by_user_id = user_id
    db.flush()
    return {"applied": applied, "skipped": skipped, "device_ids": device_ids, "product_ids": sorted(product_ids)}


# --- Reading -----------------------------------------------------------------------


def _names(db: Session, model, ids: set[int]) -> dict[int, object]:
    if not ids:
        return {}
    return {row.id: row for row in db.scalars(select(model).where(model.id.in_(ids))).all()}


def session_summary(db: Session, session: StocktakeSession) -> dict:
    counts = dict(
        db.execute(
            select(StocktakeLine.variance, func.count())
            .where(StocktakeLine.session_id == session.id)
            .group_by(StocktakeLine.variance)
        ).all()
    )
    counted = db.scalar(
        select(func.count()).where(StocktakeLine.session_id == session.id, StocktakeLine.counted_at.is_not(None))
    )
    zone = db.get(Zone, session.scope_zone_id) if session.scope_zone_id is not None else None
    return {
        "id": session.id,
        "name": session.name,
        "status": session.status,
        "scope_zone_id": session.scope_zone_id,
        "scope_zone_name": zone.path if zone is not None else None,
        "scope_product_ids": list(session.scope_product_ids or []),
        "notes": session.notes,
        "created_at": session.created_at,
        "submitted_at": session.submitted_at,
        "applied_at": session.applied_at,
        "counted_lines": int(counted or 0),
        "variances": {str(key): int(value) for key, value in counts.items() if key is not None and key != "match"},
    }


def list_sessions(db: Session, *, include_closed: bool = True, limit: int = 100) -> list[dict]:
    query = select(StocktakeSession)
    if not include_closed:
        query = query.where(StocktakeSession.status.in_(("open", "review")))
    rows = db.scalars(query.order_by(StocktakeSession.created_at.desc(), StocktakeSession.id.desc()).limit(limit)).all()
    return [session_summary(db, row) for row in rows]


def _device_read(device: Device, product: Product | None, zone: Zone | None, case: Device | None = None) -> dict:
    return {
        "case_device_id": device.case_device_id,
        "case_label": _device_label(case) if case is not None else None,
        "device_id": device.id,
        "asset_tag": device.asset_tag,
        "label": _device_label(device),
        "codes": [code for code in (device.barcode, device.qr_code, device.rfid, device.serial_number) if code],
        "product_id": device.product_id,
        "product_name": product.name if product is not None else None,
        "zone_id": device.location_zone_id,
        "zone_name": zone.path if zone is not None else None,
        "status": device.status,
        "is_case": False,
    }


def session_view(db: Session, session: StocktakeSession) -> dict:
    """Everything a phone needs to count offline: the zones in the count, the
    devices and bulk stock the system has there (with their codes, so a scan
    can be matched without the server), and the lines so far."""
    zones_in_scope = scope_zone_ids(db, session)
    zone_rows = _names(db, Zone, set(zones_in_scope or []))
    lines = list(
        db.scalars(select(StocktakeLine).where(StocktakeLine.session_id == session.id).order_by(StocktakeLine.id)).all()
    )
    expected_devices = _expected_devices(db, session) if session.status == "open" else []
    expected_levels = _expected_levels(db, session) if session.status == "open" else []

    device_ids = {line.device_id for line in lines if line.device_id is not None} | {d.id for d in expected_devices}
    devices = _names(db, Device, device_ids)
    product_ids = (
        {line.product_id for line in lines if line.product_id is not None}
        | {d.product_id for d in expected_devices}
        | {level.product_id for level in expected_levels}
        | (scope_product_ids(session) or set())
    )
    products = _names(db, Product, product_ids)
    with_owners = stock_owners.products_with_owners(db, product_ids)

    def owner_id(product_id: int | None, stored: int | None) -> int | None:
        """Whose units, only for products where units have an owner of their own."""
        product = products.get(product_id) if product_id in with_owners else None
        return stock_owners.real_owner(product, stored) if product is not None else None

    def is_product_owner(product_id: int | None, stored: int | None) -> bool:
        product = products.get(product_id) if product_id in with_owners else None
        return product is not None and stock_owners.belongs_to(product, stored, stock_owners.PRODUCT_OWNER)

    names = stock_owners.owner_names(
        db,
        {owner_id(level.product_id, level.owner_crew_id) for level in expected_levels}
        | {owner_id(line.product_id, line.owner_crew_id) for line in lines},
    )
    zone_ids = (
        {line.zone_id for line in lines if line.zone_id is not None}
        | {line.expected_zone_id for line in lines if line.expected_zone_id is not None}
        | {d.location_zone_id for d in devices.values() if d.location_zone_id is not None}
    )
    zone_names = {**_names(db, Zone, zone_ids - set(zone_rows)), **zone_rows}
    case_ids = set(
        db.scalars(select(Device.case_device_id).where(Device.case_device_id.in_(device_ids)).distinct()).all()
    ) if device_ids else set()

    packed_in = _names(db, Device, {d.case_device_id for d in devices.values() if d.case_device_id is not None})

    def device_read(device: Device) -> dict:
        read = _device_read(
            device, products.get(device.product_id), zone_names.get(device.location_zone_id), packed_in.get(device.case_device_id)
        )
        read["is_case"] = device.id in case_ids
        return read

    line_reads = []
    for line in lines:
        device = devices.get(line.device_id) if line.device_id is not None else None
        product = products.get(line.product_id) if line.product_id is not None else None
        zone = zone_names.get(line.zone_id) if line.zone_id is not None else None
        expected_zone = zone_names.get(line.expected_zone_id) if line.expected_zone_id is not None else None
        line_owner = owner_id(line.product_id, line.owner_crew_id) if device is None else None
        line_reads.append(
            {
                "id": line.id,
                "kind": "device" if line.line_key.startswith("d:") else "bulk",
                "device_id": line.device_id,
                "device_label": _device_label(device) if device is not None else None,
                "device_status": device.status if device is not None else None,
                "product_id": line.product_id,
                "product_name": product.name if product is not None else None,
                "sku": product.sku if product is not None else None,
                "zone_id": line.zone_id,
                "zone_name": zone.path if zone is not None else None,
                "expected_zone_id": line.expected_zone_id,
                "expected_zone_name": expected_zone.path if expected_zone is not None else None,
                "owner_crew_id": line_owner,
                "owner_name": names.get(line_owner),
                "is_product_owner": device is None and is_product_owner(line.product_id, line.owner_crew_id),
                "expected_quantity": line.expected_quantity,
                "counted_quantity": line.counted_quantity,
                "counted_at": line.counted_at,
                "variance": line.variance,
                "accepted": bool(line.accepted),
                "actionable": line.variance in ACTIONABLE_VARIANCES,
                "outcome": line.outcome,
                "value": _unit_value(product) * abs(_line_delta(line)),
            }
        )

    bulk_products = [
        {
            "product_id": product.id,
            "product_name": product.name,
            "sku": product.sku,
            "barcode": product.barcode,
            "consumable": bulk_stock.is_consumable(product),
        }
        for product in sorted(products.values(), key=lambda p: (p.name or "").lower())
        if bulk_stock.is_bulk(product)
    ]
    return {
        **session_summary(db, session),
        "zones": [
            {"id": zone.id, "name": zone.name, "code": zone.code, "parent_id": zone.parent_id,
             "barcode": zone.barcode, "qr_code": zone.qr_code}
            for zone in (zone_rows.get(zid) for zid in (zones_in_scope or []))
            if zone is not None
        ],
        "expected_devices": [device_read(device) for device in expected_devices],
        "expected_stock": [
            {
                "product_id": level.product_id,
                "zone_id": level.zone_id,
                "owner_crew_id": owner_id(level.product_id, level.owner_crew_id),
                "owner_name": names.get(owner_id(level.product_id, level.owner_crew_id)),
                "is_product_owner": is_product_owner(level.product_id, level.owner_crew_id),
                "on_hand": int(level.on_hand),
            }
            for level in expected_levels
        ],
        "bulk_products": bulk_products,
        "counted_devices": [device_read(devices[line.device_id]) for line in lines
                            if line.device_id in devices and line.counted_at is not None],
        "lines": line_reads,
    }


def _unit_value(product: Product | None) -> Decimal:
    if product is None or product.replace_cost is None:
        return Decimal(0)
    return Decimal(product.replace_cost)


def _line_delta(line: StocktakeLine) -> int:
    """Units the line would add (+) or take away (-) when applied."""
    if line.variance == "missing":
        return -1
    if line.variance == "found":
        return 1
    if line.variance == "quantity":
        return int(line.counted_quantity or 0) - int(line.expected_quantity or 0)
    return 0


# --- Cycle counts -----------------------------------------------------------------


def last_counted_by_zone(db: Session) -> dict[int, datetime]:
    """When each zone was last part of an applied count of the whole zone."""
    rows = db.execute(
        select(StocktakeSession.scope_zone_id, StocktakeSession.scope_product_ids, StocktakeSession.applied_at).where(
            StocktakeSession.status == "applied",
            StocktakeSession.scope_zone_id.is_not(None),
            StocktakeSession.applied_at.is_not(None),
        )
    ).all()
    last: dict[int, datetime] = {}
    for root_id, product_ids, applied_at in rows:
        if product_ids:  # only some products were counted, not the whole zone
            continue
        for zone_id in zone_subtree(db, int(root_id)):
            if zone_id not in last or last[zone_id] < applied_at:
                last[zone_id] = applied_at
    return last


def cycle_count_suggestions(db: Session, *, limit: int = 10) -> list[dict]:
    """Zones holding stock, the ones not counted for longest first, then the most valuable.

    Zones never counted come first. Value is the replace cost of what the system
    has on the shelf there.
    """
    device_rows = db.execute(
        select(Device.location_zone_id, func.count(), func.coalesce(func.sum(Product.replace_cost), 0))
        .join(Product, Product.id == Device.product_id)
        .where(
            Device.location_zone_id.is_not(None),
            Device.status.in_(AT_HOME_STATUSES),
            Device.current_job_id.is_(None),
        )
        .group_by(Device.location_zone_id)
    ).all()
    bulk_rows = db.execute(
        select(
            StockLevel.zone_id,
            func.coalesce(func.sum(StockLevel.on_hand), 0),
            func.coalesce(func.sum(StockLevel.on_hand * func.coalesce(Product.replace_cost, 0)), 0),
        )
        .join(Product, Product.id == StockLevel.product_id)
        .where(StockLevel.on_hand > 0)
        .group_by(StockLevel.zone_id)
    ).all()
    stats: dict[int, dict] = defaultdict(lambda: {"devices": 0, "units": 0, "value": Decimal(0)})
    for zone_id, devices, value in device_rows:
        stats[int(zone_id)]["devices"] += int(devices)
        stats[int(zone_id)]["value"] += Decimal(str(value or 0))
    for zone_id, units, value in bulk_rows:
        stats[int(zone_id)]["units"] += int(units)
        stats[int(zone_id)]["value"] += Decimal(str(value or 0))
    if not stats:
        return []
    zones = _names(db, Zone, set(stats))
    last = last_counted_by_zone(db)
    open_zone_ids = set(
        db.scalars(
            select(StocktakeSession.scope_zone_id).where(
                StocktakeSession.status.in_(("open", "review")), StocktakeSession.scope_zone_id.is_not(None)
            )
        ).all()
    )
    rows = []
    for zone_id, info in stats.items():
        zone = zones.get(zone_id)
        if zone is None or not zone.is_active:
            continue
        counted_at = last.get(zone_id)
        rows.append(
            {
                "zone_id": zone_id,
                "zone_name": zone.path,
                "zone_code": zone.code,
                "devices": info["devices"],
                "units": info["units"],
                "value": info["value"],
                "last_counted_at": counted_at,
                "count_open": zone_id in open_zone_ids,
            }
        )
    epoch = datetime.min.replace(tzinfo=UTC)

    def sort_key(row: dict):
        counted_at = row["last_counted_at"]
        if counted_at is not None and counted_at.tzinfo is None:
            counted_at = counted_at.replace(tzinfo=UTC)
        return (row["count_open"], counted_at or epoch, -row["value"], row["zone_name"].lower())

    rows.sort(key=sort_key)
    return rows[:limit]


# --- Shrinkage ---------------------------------------------------------------------


def shrinkage_report(db: Session, date_from: date | None, date_to: date | None) -> dict:
    """What stocktakes found missing and found again, per month and per product.

    The warehouse shrinkage report (reports/warehouse.py) also counts losses on
    return check-in and by hand; this view keeps only what stocktakes found.
    """
    from app.domain.reports.warehouse import shrinkage_report as warehouse_shrinkage

    return warehouse_shrinkage(db, date_from, date_to, sources=("stocktake",))
