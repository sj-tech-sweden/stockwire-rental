"""Transfer orders: moving gear from one site to another with an in-transit state.

Packing takes stock out of the source site at once, and receiving puts it into the target
site, each as a ``transfer`` stock movement. In between a device has status ``in_transit``
and no zone, and bulk units sit on no shelf, so the stock is available at neither site
(availability reads device status and shelf levels). The caller commits.

Order lifecycle: ``draft`` (lines planned) -> ``packing`` (first scan) -> ``in_transit``
(shipped) -> ``received``. A draft, packing or shipped order can be ``cancelled``, which puts
what was packed back where it came from (a shipped one only while nothing has been received).
A shipment that arrives short is ``close_short``-ed: what is still on its way is written off
(a device becomes missing, bulk units are lost) and the order is ``received``.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory import bulk_stock
from app.domain.inventory.device_status import DeviceStatus, transition_device
from app.domain.inventory.models import (
    Device,
    Product,
    Site,
    TransferItem,
    TransferLine,
    TransferOrder,
    Zone,
)
from app.domain.inventory.movements import record_movement
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.sites import site_of_zone_id
from app.domain.inventory.stock_owners import belongs_to, require_choice
from app.domain.jobs import prepacking

OPEN_FOR_PACKING = ("draft", "packing")
PACKABLE_STATUSES = (DeviceStatus.AVAILABLE.value, DeviceStatus.RESERVED.value)


def _now() -> datetime:
    return datetime.now(UTC)


def _fail(status: int, detail: str, code: str, **params) -> ScanError:
    return ScanError(status, detail, code, params)


# --- Reading -----------------------------------------------------------------------


def packed_quantity(transfer: TransferOrder, product_id: int) -> int:
    return sum(item.quantity for item in transfer.items if item.product_id == product_id)


def received_quantity(transfer: TransferOrder, product_id: int) -> int:
    return sum(item.received_quantity for item in transfer.items if item.product_id == product_id)


def lost_quantity(transfer: TransferOrder, product_id: int) -> int:
    return sum(item.lost_quantity for item in transfer.items if item.product_id == product_id)


def open_quantity(item: TransferItem) -> int:
    """Units of a packed item still on their way: not received and not written off."""
    return max(item.quantity - item.received_quantity - item.lost_quantity, 0)


def in_transit_quantity(db: Session, product_id: int, *, to_site_id: int | None = None) -> int:
    """Units of a product packed and not yet received, over all open shipments."""
    query = (
        select(TransferItem)
        .join(TransferOrder, TransferOrder.id == TransferItem.transfer_id)
        .where(TransferItem.product_id == product_id, TransferOrder.status.in_(("packing", "in_transit")))
    )
    if to_site_id is not None:
        query = query.where(TransferOrder.to_site_id == to_site_id)
    return sum(open_quantity(item) for item in db.scalars(query).all())


# --- Creating and editing ----------------------------------------------------------


def _site(db: Session, site_id: int) -> Site:
    site = db.get(Site, site_id)
    if site is None or not site.is_active:
        raise _fail(404, "Site not found", "site_not_found")
    return site


def _check_line_product(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise _fail(404, "Product not found", "product_not_found")
    if product.product_type == "rental" or product.is_rental_product:
        raise _fail(400, f"{product.name} is a sub-rental and cannot be transferred", "transfer_product_not_owned", product=product.name)
    return product


def create_transfer(
    db: Session,
    *,
    from_site_id: int,
    to_site_id: int,
    lines: list[tuple[int, int]],
    notes: str | None = None,
    user_id: int | None = None,
) -> TransferOrder:
    if from_site_id == to_site_id:
        raise _fail(400, "Choose two different sites", "transfer_same_site")
    _site(db, from_site_id)
    _site(db, to_site_id)
    transfer = TransferOrder(
        from_site_id=from_site_id, to_site_id=to_site_id, notes=(notes or "").strip() or None, created_by_id=user_id
    )
    db.add(transfer)
    db.flush()
    transfer.code = f"TO-{transfer.id:06d}"
    set_lines(db, transfer, lines)
    return transfer


def set_lines(db: Session, transfer: TransferOrder, lines: list[tuple[int, int]]) -> None:
    """Replace the planned lines. A line cannot go below what is already packed."""
    if transfer.status not in OPEN_FOR_PACKING:
        raise _fail(409, "Only a draft or packing transfer can be changed", "transfer_not_editable")
    wanted: dict[int, int] = {}
    for product_id, quantity in lines:
        if int(quantity) < 1:
            raise _fail(400, "Enter a quantity of 1 or more", "transfer_quantity_invalid")
        wanted[int(product_id)] = wanted.get(int(product_id), 0) + int(quantity)
    for product_id in wanted:
        _check_line_product(db, product_id)
    for product_id in {item.product_id for item in transfer.items} - set(wanted):
        raise _fail(409, "Cannot remove a line that has been packed", "transfer_line_packed")
    existing = {line.product_id: line for line in transfer.lines}
    for product_id, quantity in wanted.items():
        if quantity < packed_quantity(transfer, product_id):
            raise _fail(409, "A line cannot be set below what is already packed", "transfer_line_packed")
        if product_id in existing:
            existing[product_id].quantity = quantity
        else:
            transfer.lines.append(TransferLine(product_id=product_id, quantity=quantity))
    for product_id, line in existing.items():
        if product_id not in wanted:
            transfer.lines.remove(line)
    db.flush()


# --- Packing -----------------------------------------------------------------------


def _line_for(transfer: TransferOrder, product_id: int) -> TransferLine:
    for line in transfer.lines:
        if line.product_id == product_id:
            return line
    raise _fail(400, "That product is not on this transfer", "transfer_product_not_on_order")


def _require_packing(transfer: TransferOrder) -> None:
    if transfer.status not in OPEN_FOR_PACKING:
        raise _fail(409, "This transfer is no longer being packed", "transfer_not_packing")


def pack_device(db: Session, transfer: TransferOrder, device: Device, *, user_id: int | None = None) -> TransferItem:
    """Scan a device out of the source site and into transit."""
    _require_packing(transfer)
    line = _line_for(transfer, device.product_id)
    if packed_quantity(transfer, device.product_id) >= line.quantity:
        raise _fail(409, "That product is already fully packed", "transfer_line_full")
    if device.status not in PACKABLE_STATUSES or device.current_job_id is not None:
        raise _fail(
            409, f"{device.asset_tag} is {device.status} and cannot be packed", "transfer_device_unavailable", device=device.asset_tag
        )
    prepacking.check_can_leave(db, device)
    from_zone_id = device.location_zone_id
    if from_zone_id is None or site_of_zone_id(db, from_zone_id) != transfer.from_site_id:
        raise _fail(
            409, f"{device.asset_tag} is not at the sending site", "transfer_device_wrong_site", device=device.asset_tag
        )
    prepacking.leave_case(db, [device.id])
    before = device.status
    transition_device(device, DeviceStatus.IN_TRANSIT, by_scan=True)
    device.location_zone_id = None
    record_movement(
        db,
        reason="transfer",
        device=device,
        from_zone_id=from_zone_id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
    )
    item = TransferItem(product_id=device.product_id, device=device, quantity=1, from_zone_id=from_zone_id)
    transfer.items.append(item)
    transfer.status = "packing"
    return item


def pack_bulk(
    db: Session,
    transfer: TransferOrder,
    product: Product,
    quantity: int,
    zone_id: int | None,
    *,
    user_id: int | None = None,
) -> TransferItem:
    """Take units of a quantity-tracked product off a shelf at the source site and into transit."""
    _require_packing(transfer)
    line = _line_for(transfer, product.id)
    quantity = int(quantity or 0)
    if quantity < 1:
        raise _fail(400, "Enter a quantity of 1 or more", "transfer_quantity_invalid")
    if packed_quantity(transfer, product.id) + quantity > line.quantity:
        raise _fail(409, "That is more than the transfer asks for", "transfer_line_full")
    if zone_id is None or site_of_zone_id(db, zone_id) != transfer.from_site_id:
        raise _fail(409, "Take the stock from a location at the sending site", "transfer_zone_wrong_site")
    movement = bulk_stock.pack_for_transfer(db, product, quantity, zone_id, user_id=user_id)
    item = TransferItem(
        product_id=product.id, owner_crew_id=movement.owner_crew_id, quantity=quantity, from_zone_id=zone_id
    )
    transfer.items.append(item)
    transfer.status = "packing"
    return item


def ship(db: Session, transfer: TransferOrder) -> None:
    _require_packing(transfer)
    if not transfer.items:
        raise _fail(409, "Pack something before sending the transfer", "transfer_nothing_packed")
    transfer.status = "in_transit"
    transfer.shipped_at = _now()


# --- Receiving ---------------------------------------------------------------------


def _require_receiving(transfer: TransferOrder) -> None:
    if transfer.status != "in_transit":
        raise _fail(409, "This transfer is not in transit", "transfer_not_in_transit")


def _require_target_zone(db: Session, transfer: TransferOrder, zone_id: int | None) -> Zone:
    zone = db.get(Zone, zone_id) if zone_id is not None else None
    if zone is None:
        raise _fail(404, "Location not found", "location_not_found")
    if site_of_zone_id(db, zone.id) != transfer.to_site_id:
        raise _fail(409, "Put the stock in a location at the receiving site", "transfer_zone_wrong_site")
    return zone


def _finish_if_complete(transfer: TransferOrder) -> None:
    if all(open_quantity(item) == 0 for item in transfer.items):
        transfer.status = "received"
        transfer.received_at = _now()


def _split_from_cases_left_behind(db: Session, transfer: TransferOrder, device: Device) -> None:
    """Undo the case links between a received device and gear that did not come along.

    Scanning a case out takes everything linked to it, so a link must not span two sites.
    A case and contents that are on the same transfer stay together.
    """
    travelling = {item.device_id for item in transfer.items if item.device_id is not None}

    def came_along(other: Device) -> bool:
        return other.id in travelling or site_of_zone_id(db, other.location_zone_id) == transfer.to_site_id

    if device.case_device_id is not None:
        case = db.get(Device, device.case_device_id)
        if case is None or not came_along(case):
            device.case_device_id = None
    for content in db.scalars(select(Device).where(Device.case_device_id == device.id)).all():
        if not came_along(content):
            content.case_device_id = None


def receive_device(
    db: Session, transfer: TransferOrder, device: Device, zone_id: int | None, *, user_id: int | None = None
) -> TransferItem:
    _require_receiving(transfer)
    item = next((i for i in transfer.items if i.device_id == device.id and open_quantity(i) > 0), None)
    if item is None:
        raise _fail(409, f"{device.asset_tag} is not on this transfer", "transfer_device_not_on_order", device=device.asset_tag)
    zone = _require_target_zone(db, transfer, zone_id)
    before = device.status
    transition_device(device, DeviceStatus.AVAILABLE, by_scan=True)
    device.location_zone_id = zone.id
    _split_from_cases_left_behind(db, transfer, device)
    record_movement(
        db,
        reason="transfer",
        device=device,
        to_zone_id=zone.id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
    )
    item.received_quantity = 1
    item.to_zone_id = zone.id
    item.received_at = _now()
    _finish_if_complete(transfer)
    return item


def receive_bulk(
    db: Session,
    transfer: TransferOrder,
    product: Product,
    quantity: int,
    zone_id: int | None,
    *,
    owner: int | None = None,
    user_id: int | None = None,
) -> list[TransferItem]:
    """Units arrived, and keep their owner. When several owners' are on their way, a part of them needs a choice."""
    _require_receiving(transfer)
    quantity = int(quantity or 0)
    if quantity < 1:
        raise _fail(400, "Enter a quantity of 1 or more", "transfer_quantity_invalid")
    open_items = [
        i
        for i in transfer.items
        if i.product_id == product.id
        and i.device_id is None
        and open_quantity(i) > 0
        and belongs_to(product, i.owner_crew_id, owner)
    ]
    remaining = sum(open_quantity(i) for i in open_items)
    if remaining == 0:
        raise _fail(409, f"{product.name} is not on this transfer", "transfer_product_not_on_order", product=product.name)
    if quantity > remaining:
        raise _fail(409, f"Only {remaining} of {product.name} left to receive", "transfer_receive_too_many", product=product.name, remaining=remaining)
    zone = _require_target_zone(db, transfer, zone_id)
    # They all go to one location, which can't hold units of several owners.
    require_choice(product, [(i.owner_crew_id, open_quantity(i)) for i in open_items], owner)
    touched = []
    arrived: dict[int | None, int] = {}
    left = quantity
    for item in open_items:
        take = min(open_quantity(item), left)
        item.received_quantity += take
        item.to_zone_id = zone.id
        if open_quantity(item) == 0:
            item.received_at = _now()
        touched.append(item)
        arrived[item.owner_crew_id] = arrived.get(item.owner_crew_id, 0) + take
        left -= take
        if left == 0:
            break
    for stored, units in arrived.items():
        bulk_stock.put_on_shelf(db, product, units, zone.id, stored, "transfer", user_id=user_id)
    _finish_if_complete(transfer)
    return touched


# --- Cancelling and closing short ----------------------------------------------------


def _send_back(db: Session, item: TransferItem, *, user_id: int | None) -> None:
    """Put what is still on its way back where it was packed."""
    if item.device is not None:
        device = item.device
        before = device.status
        transition_device(device, DeviceStatus.AVAILABLE, by_scan=True)
        device.location_zone_id = item.from_zone_id
        record_movement(
            db,
            reason="transfer",
            device=device,
            to_zone_id=item.from_zone_id,
            from_status=before,
            to_status=device.status,
            user_id=user_id,
        )
    else:
        product = db.get(Product, item.product_id)
        zone_id = bulk_stock.zone_to_return_to(db, product, item.from_zone_id, item.owner_crew_id)
        bulk_stock.put_on_shelf(
            db, product, open_quantity(item), zone_id, item.owner_crew_id, "transfer", user_id=user_id
        )


def cancel(db: Session, transfer: TransferOrder, *, user_id: int | None = None) -> None:
    """Cancel a transfer: everything packed goes back where it was.

    A shipped transfer can be called back as long as nothing of it has been received; after
    that, close it short instead.
    """
    if transfer.status not in (*OPEN_FOR_PACKING, "in_transit"):
        raise _fail(409, "This transfer can no longer be cancelled", "transfer_not_cancellable")
    if any(item.received_quantity or item.lost_quantity for item in transfer.items):
        raise _fail(409, "Part of this transfer has arrived; close it short instead", "transfer_partly_received")
    for item in list(transfer.items):
        _send_back(db, item, user_id=user_id)
        transfer.items.remove(item)
    transfer.status = "cancelled"


def close_short(db: Session, transfer: TransferOrder, *, user_id: int | None = None) -> None:
    """Finish a shipment that arrived short: what has not arrived is written off.

    A device still on its way becomes missing (one already marked missing stays so), bulk units
    are recorded as lost. The order becomes ``received``; the shortfall is on its items.
    """
    _require_receiving(transfer)
    for item in transfer.items:
        remaining = open_quantity(item)
        if remaining == 0:
            continue
        if item.device is not None:
            device = item.device
            if device.status != DeviceStatus.MISSING.value:
                before = device.status
                transition_device(device, DeviceStatus.MISSING, by_scan=True)
                record_movement(
                    db,
                    reason="write_off",
                    device=device,
                    from_status=before,
                    to_status=device.status,
                    user_id=user_id,
                )
        else:
            record_movement(
                db,
                reason="write_off",
                product_id=item.product_id,
                owner_crew_id=item.owner_crew_id,
                quantity=remaining,
                user_id=user_id,
            )
        item.lost_quantity += remaining
    transfer.status = "received"
    transfer.received_at = _now()
