"""Quantity-tracked (bulk) stock: cables, clamps, tape and other items counted, not tagged.

A product is either ``serialized`` (one ``Device`` row per unit, today's model) or
``bulk``. Bulk stock has no device rows: what is on the shelf lives in
``stock_levels`` (one row per product and zone), and what is out on a job is the
sum of its ``stock_movements`` rows. Every change goes through a function here,
which changes ``stock_levels`` and appends the movement in the same session, so
the two cannot drift apart. The caller commits.

Consumables (``product_type = consumable``) are always bulk. They don't have to
come back from a job: whatever is counted back goes on the shelf again, and the
rest is booked as used (a ``consume`` movement) when the return is settled.
"""

from collections import defaultdict
from enum import StrEnum

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.domain.inventory.device_status import DeviceStatus
from app.domain.inventory.models import (
    Device,
    InventoryAuditLog,
    Product,
    StockLevel,
    StockMovement,
    TransferItem,
    TransferOrder,
    Zone,
)
from app.domain.inventory.movements import record_movement
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.sites import ensure_same_site
from app.domain.jobs.models import Job


class TrackingMode(StrEnum):
    SERIALIZED = "serialized"
    BULK = "bulk"


TRACKING_MODE_VALUES: tuple[str, ...] = tuple(mode.value for mode in TrackingMode)

# Product types that can be counted by quantity. Cases, bundles, crew and
# sub-rentals keep their own handling.
BULK_PRODUCT_TYPES = frozenset({"equipment", "accessory", "consumable"})

CONSUMABLE = "consumable"


def is_bulk(product: Product | None) -> bool:
    return product is not None and product.tracking_mode == TrackingMode.BULK


def is_consumable(product: Product | None) -> bool:
    return product is not None and product.product_type == CONSUMABLE


class TrackingModeError(ValueError):
    def __init__(self, message: str, code: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def resolve_tracking_mode(
    db: Session,
    *,
    product: Product | None,
    requested: str | None,
    product_type: str | None,
    is_rental_product: bool | None,
) -> str:
    """The tracking mode a product should have after a create or update.

    A consumable is always bulk. Sub-rentals, cases, bundles and crew are always
    serialized. Raises ``TrackingModeError`` when the change would orphan stock:
    a product with devices cannot become bulk, and a product with bulk stock on
    hand or out on a job cannot become serialized.
    """
    current = product.tracking_mode if product is not None else TrackingMode.SERIALIZED
    product_type = product_type or (product.product_type if product is not None else "equipment")
    is_rental = bool(is_rental_product if is_rental_product is not None else (product.is_rental_product if product else False))
    if requested is not None and requested not in TRACKING_MODE_VALUES:
        raise TrackingModeError(
            "tracking_mode must be one of: " + ", ".join(TRACKING_MODE_VALUES), "tracking_mode_invalid"
        )

    if product_type == CONSUMABLE:
        if requested == TrackingMode.SERIALIZED and current == TrackingMode.BULK:
            raise TrackingModeError("Consumables are always counted by quantity", "consumable_must_be_bulk")
        target = TrackingMode.BULK
        # A consumable that can't be counted by quantity (a sub-rental, or one that
        # already has devices from before) keeps one device per unit, unless bulk
        # is asked for outright. Then the checks below say why it can't be.
        if requested != TrackingMode.BULK and (is_rental or _has_devices(db, product)):
            target = TrackingMode.SERIALIZED
    else:
        target = requested or current

    if target == TrackingMode.BULK and (is_rental or product_type == "rental" or product_type not in BULK_PRODUCT_TYPES):
        raise TrackingModeError(
            "Only equipment, accessories and consumables can be counted by quantity",
            "bulk_not_allowed_for_type",
        )

    if product is not None and product.id is not None and target != current:
        if target == TrackingMode.BULK:
            if _has_devices(db, product):
                raise TrackingModeError(
                    "This product has devices; remove them before counting it by quantity",
                    "bulk_product_has_devices",
                    409,
                )
        else:
            if total_on_hand(db, [product.id]).get(product.id, 0) or out_totals(db, [product.id]).get(product.id, 0):
                raise TrackingModeError(
                    "This product still has stock counted by quantity; count it down to zero first",
                    "bulk_product_has_stock",
                    409,
                )
    return str(target)


def _has_devices(db: Session, product: Product | None) -> bool:
    if product is None or product.id is None:
        return False
    return bool(db.scalar(select(func.count()).select_from(Device).where(Device.product_id == product.id)))


# --- Reading stock --------------------------------------------------------------


def total_on_hand(db: Session, product_ids: list[int], *, zone_ids: set[int] | None = None) -> dict[int, int]:
    """Units on the shelf per product, over all zones (or only ``zone_ids``)."""
    if not product_ids:
        return {}
    query = (
        select(StockLevel.product_id, func.coalesce(func.sum(StockLevel.on_hand), 0))
        .where(StockLevel.product_id.in_(product_ids))
        .group_by(StockLevel.product_id)
    )
    if zone_ids is not None:
        query = query.where(StockLevel.zone_id.in_(zone_ids))
    rows = db.execute(query).all()
    return {int(product_id): int(quantity) for product_id, quantity in rows}


def levels_for_product(db: Session, product_id: int) -> list[StockLevel]:
    return list(
        db.scalars(
            select(StockLevel)
            .where(StockLevel.product_id == product_id, StockLevel.on_hand > 0)
            .order_by(StockLevel.on_hand.desc(), StockLevel.zone_id)
        ).all()
    )


# Movements that take units off a job: counted back in, used up, written off
# as missing, or handed back to the supplier straight from the job.
JOB_RETURN_REASONS = ("scan_in", "consume", "write_off", "return_supplier")


def _job_balance_columns():
    """Signed sums over bulk movements: units out, and units booked as used."""
    out = func.coalesce(
        func.sum(
            case(
                (StockMovement.reason == "scan_out", StockMovement.quantity),
                (StockMovement.reason.in_(JOB_RETURN_REASONS), -StockMovement.quantity),
                else_=0,
            )
        ),
        0,
    )
    consumed = func.coalesce(
        func.sum(case((StockMovement.reason == "consume", StockMovement.quantity), else_=0)), 0
    )
    return out, consumed


def _bulk_job_rows(db: Session, *, product_ids: list[int] | None = None, job_id: int | None = None):
    out, consumed = _job_balance_columns()
    job_col = func.coalesce(StockMovement.to_job_id, StockMovement.from_job_id)
    query = (
        select(StockMovement.product_id, job_col, out, consumed)
        .join(Product, Product.id == StockMovement.product_id)
        .where(
            StockMovement.device_id.is_(None),
            Product.tracking_mode == TrackingMode.BULK,
            StockMovement.reason.in_(("scan_out", *JOB_RETURN_REASONS)),
            job_col.is_not(None),
        )
        .group_by(StockMovement.product_id, job_col)
    )
    if product_ids is not None:
        query = query.where(StockMovement.product_id.in_(product_ids))
    if job_id is not None:
        query = query.where(job_col == job_id)
    return db.execute(query).all()


def out_on_job(db: Session, product_id: int, job_id: int) -> int:
    rows = _bulk_job_rows(db, product_ids=[product_id], job_id=job_id)
    return max(int(rows[0][2]), 0) if rows else 0


def out_by_job(db: Session, product_id: int) -> dict[int, int]:
    """Units of a bulk product out on each job (jobs with nothing out are left out)."""
    return {
        int(job_id): int(out)
        for _product_id, job_id, out, _consumed in _bulk_job_rows(db, product_ids=[product_id])
        if int(out) > 0
    }


def out_totals(
    db: Session, product_ids: list[int], *, active_jobs_only: bool = False, job_ids: set[int] | None = None
) -> dict[int, int]:
    """Units of each bulk product out on jobs. With ``active_jobs_only``, units
    still out on a completed or cancelled job are left out (they are not coming
    back to be rented again on their own)."""
    if not product_ids:
        return {}
    rows = _bulk_job_rows(db, product_ids=product_ids)
    closed: set[int] = set()
    if active_jobs_only and rows:
        jobs_out = {int(job_id) for _p, job_id, _o, _c in rows}
        closed = set(
            db.scalars(select(Job.id).where(Job.id.in_(jobs_out), Job.status.in_(("completed", "cancelled")))).all()
        )
    totals: dict[int, int] = defaultdict(int)
    for product_id, job_id, out, _consumed in rows:
        if job_ids is not None and int(job_id) not in job_ids:
            continue
        if int(out) > 0 and int(job_id) not in closed:
            totals[int(product_id)] += int(out)
    return dict(totals)


def job_bulk_lines(db: Session, job_id: int) -> list[dict]:
    """Every bulk product that went out on a job: units still out and units used."""
    rows = _bulk_job_rows(db, job_id=job_id)
    if not rows:
        return []
    products = {
        product.id: product
        for product in db.scalars(select(Product).where(Product.id.in_([row[0] for row in rows]))).all()
    }
    lines = []
    for product_id, _job_id, out, consumed in rows:
        product = products.get(int(product_id))
        if product is None:
            continue
        lines.append(
            {
                "product_id": product.id,
                "product_name": product.name,
                "sku": product.sku,
                "consumable": is_consumable(product),
                "out_quantity": max(int(out), 0),
                "consumed_quantity": int(consumed),
                "last_zone_id": _last_out_zone(db, product.id, job_id),
            }
        )
    lines.sort(key=lambda line: line["product_name"].lower())
    return lines


def _last_out_zone(db: Session, product_id: int, job_id: int) -> int | None:
    return db.scalar(
        select(StockMovement.from_zone_id)
        .where(
            StockMovement.product_id == product_id,
            StockMovement.to_job_id == job_id,
            StockMovement.reason == "scan_out",
            StockMovement.device_id.is_(None),
        )
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(1)
    )


def jobs_with_product_out(db: Session, product_id: int) -> list[int]:
    return sorted(out_by_job(db, product_id))


# Devices that are gone for good or until found: not stock to count on.
WRITTEN_OFF_STATUSES = (DeviceStatus.MISSING, DeviceStatus.RETIRED, DeviceStatus.SOLD)


def on_transfer_totals(db: Session, product_ids: list[int]) -> dict[int, int]:
    """Units of each bulk product packed on a transfer and not yet received or written off."""
    if not product_ids:
        return {}
    rows = db.execute(
        select(
            TransferItem.product_id,
            func.sum(TransferItem.quantity - TransferItem.received_quantity - TransferItem.lost_quantity),
        )
        .join(TransferOrder, TransferOrder.id == TransferItem.transfer_id)
        .where(
            TransferItem.product_id.in_(product_ids),
            TransferItem.device_id.is_(None),
            TransferOrder.status.in_(("packing", "in_transit")),
        )
        .group_by(TransferItem.product_id)
    ).all()
    return {int(product_id): max(int(units or 0), 0) for product_id, units in rows}


def stock_for_reorder(db: Session, products: list[Product]) -> dict[int, int]:
    """Units of each product that you own and will have back, for low-stock and restock.

    Serialized: devices that are not missing, retired or sold (devices out on a
    job or in maintenance come back). Bulk: units on the shelf plus units out on
    running jobs. Consumables: units on the shelf only, since what went out is
    likely used.
    """
    bulk = [product for product in products if is_bulk(product)]
    serialized_ids = [product.id for product in products if not is_bulk(product)]
    counts = {product.id: 0 for product in products}
    counts.update(total_on_hand(db, [product.id for product in bulk]))
    returning = [product.id for product in bulk if not is_consumable(product)]
    for product_id, out in out_totals(db, returning, active_jobs_only=True).items():
        counts[product_id] = counts.get(product_id, 0) + out
    # Packed for another site and not yet received: owned, and on its way to a shelf.
    for product_id, units in on_transfer_totals(db, [product.id for product in bulk]).items():
        counts[product_id] = counts.get(product_id, 0) + units
    if serialized_ids:
        rows = db.execute(
            select(Device.product_id, func.count())
            .where(Device.product_id.in_(serialized_ids), Device.status.not_in(WRITTEN_OFF_STATUSES))
            .group_by(Device.product_id)
        ).all()
        counts.update({int(product_id): int(quantity) for product_id, quantity in rows})
    return counts


# --- Changing stock --------------------------------------------------------------


def lock_product(db: Session, product_id: int) -> Product | None:
    """Load a product with its row locked, so two changes to its stock queue up."""
    return db.scalar(
        select(Product).where(Product.id == product_id).with_for_update().execution_options(populate_existing=True)
    )


def _level(db: Session, product_id: int, zone_id: int) -> StockLevel:
    # Write earlier changes first: populate_existing below reloads the row from the
    # database, and an unflushed change to it in this session would be lost.
    db.flush()
    level = db.scalar(
        select(StockLevel)
        .where(StockLevel.product_id == product_id, StockLevel.zone_id == zone_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if level is None:
        level = StockLevel(product_id=product_id, zone_id=zone_id, on_hand=0)
        db.add(level)
        db.flush()
    return level


def _require_zone(db: Session, zone_id: int | None) -> Zone:
    if zone_id is None:
        raise ScanError(400, "Choose a location for stock counted by quantity", "bulk_zone_required")
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise ScanError(404, "Location not found", "location_not_found")
    return zone


def _require_quantity(quantity: int | None) -> int:
    if quantity is None or int(quantity) <= 0:
        raise ScanError(400, "Enter a quantity of 1 or more", "bulk_quantity_invalid")
    return int(quantity)


def _require_bulk(product: Product) -> None:
    if not is_bulk(product):
        raise ScanError(400, f"{product.name} is not counted by quantity", "product_not_bulk", {"product": product.name})


def receive(
    db: Session,
    product: Product,
    quantity: int,
    zone_id: int | None,
    *,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Put units into stock (from a supplier or a first count)."""
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, zone_id)
    _level(db, product.id, zone.id).on_hand += quantity
    return record_movement(
        db, reason="receive", product_id=product.id, quantity=quantity, to_zone_id=zone.id, user_id=user_id, scan=scan
    )


def count(
    db: Session,
    product: Product,
    zone_id: int | None,
    counted: int,
    *,
    user_id: int | None = None,
) -> StockMovement | None:
    """Set the units on the shelf in a zone to what was counted. Returns None when it already matched.

    The movement is an ``adjust``: ``to_zone_id`` set when units were found,
    ``from_zone_id`` set when units were missing.
    """
    _require_bulk(product)
    if counted is None or int(counted) < 0:
        raise ScanError(400, "The counted quantity can't be below zero", "bulk_quantity_invalid")
    zone = _require_zone(db, zone_id)
    level = _level(db, product.id, zone.id)
    delta = int(counted) - int(level.on_hand)
    if delta == 0:
        return None
    level.on_hand = int(counted)
    return record_movement(
        db,
        reason="adjust",
        product_id=product.id,
        quantity=abs(delta),
        from_zone_id=zone.id if delta < 0 else None,
        to_zone_id=zone.id if delta > 0 else None,
        user_id=user_id,
    )


def apply_count(
    db: Session,
    product: Product,
    zone_id: int,
    counted: int,
    expected: int,
    *,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement | None:
    """Correct the shelf in a zone by what a stocktake found: ``counted - expected``.

    ``expected`` is what the system had when the count was entered, so units
    taken out or put back since then are not undone. The shelf never goes below
    zero. Returns None when nothing changes. The movement reason is ``stocktake``.
    """
    _require_bulk(product)
    zone = _require_zone(db, zone_id)
    level = _level(db, product.id, zone.id)
    target = max(int(level.on_hand) + int(counted) - int(expected), 0)
    delta = target - int(level.on_hand)
    if delta == 0:
        return None
    level.on_hand = target
    return record_movement(
        db,
        reason="stocktake",
        product_id=product.id,
        quantity=abs(delta),
        from_zone_id=zone.id if delta < 0 else None,
        to_zone_id=zone.id if delta > 0 else None,
        user_id=user_id,
        scan=scan,
    )


def move(
    db: Session,
    product: Product,
    quantity: int,
    from_zone_id: int | None,
    to_zone_id: int | None,
    *,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    source = _require_zone(db, from_zone_id)
    target = _require_zone(db, to_zone_id)
    if source.id == target.id:
        raise ScanError(400, "Choose another location to move to", "bulk_move_same_zone")
    ensure_same_site(db, source.id, target.id)
    # Lock both rows in id order so two opposite moves cannot deadlock.
    levels = {zone_id: _level(db, product.id, zone_id) for zone_id in sorted((source.id, target.id))}
    if levels[source.id].on_hand < quantity:
        raise ScanError(
            409,
            f"Only {levels[source.id].on_hand} of {product.name} in {source.name}",
            "bulk_not_enough_in_zone",
            {"product": product.name, "zone": source.name, "on_hand": levels[source.id].on_hand},
        )
    levels[source.id].on_hand -= quantity
    levels[target.id].on_hand += quantity
    return record_movement(
        db,
        reason="move",
        product_id=product.id,
        quantity=quantity,
        from_zone_id=source.id,
        to_zone_id=target.id,
        user_id=user_id,
        scan=scan,
    )


def pack_for_transfer(
    db: Session,
    product: Product,
    quantity: int,
    zone_id: int | None,
    *,
    user_id: int | None = None,
) -> StockMovement:
    """Take units off a zone's shelf and onto a transfer. They are on no shelf until received."""
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, zone_id)
    level = _level(db, product.id, zone.id)
    if level.on_hand < quantity:
        raise ScanError(
            409,
            f"Only {level.on_hand} of {product.name} in {zone.name}",
            "bulk_not_enough_in_zone",
            {"product": product.name, "zone": zone.name, "on_hand": level.on_hand},
        )
    level.on_hand -= quantity
    return record_movement(
        db, reason="transfer", product_id=product.id, quantity=quantity, from_zone_id=zone.id, user_id=user_id
    )


def unpack_from_transfer(
    db: Session,
    product: Product,
    quantity: int,
    zone_id: int | None,
    *,
    user_id: int | None = None,
) -> StockMovement:
    """Put units from a transfer on a zone's shelf: received at the other site, or sent back."""
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, zone_id)
    _level(db, product.id, zone.id).on_hand += quantity
    return record_movement(
        db, reason="transfer", product_id=product.id, quantity=quantity, to_zone_id=zone.id, user_id=user_id
    )


def send_out(
    db: Session,
    product: Product,
    job: Job,
    quantity: int,
    *,
    from_zone_id: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> list[StockMovement]:
    """Take units off the shelf and out on a job.

    With ``from_zone_id`` all units come from that zone. Without it they come
    from the zones holding the most first, so one scan can empty two bins.
    """
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    if from_zone_id is not None:
        _require_zone(db, from_zone_id)
        zone_ids = [from_zone_id]
    else:
        zone_ids = [level.zone_id for level in levels_for_product(db, product.id)]
    levels = [_level(db, product.id, zone_id) for zone_id in sorted(zone_ids)]
    levels.sort(key=lambda level: (-level.on_hand, level.zone_id))
    available = sum(level.on_hand for level in levels)
    if available < quantity:
        raise ScanError(
            409,
            f"Only {available} of {product.name} on hand",
            "bulk_not_enough_on_hand",
            {"product": product.name, "on_hand": available},
        )
    movements = []
    remaining = quantity
    for level in levels:
        if remaining == 0:
            break
        take = min(level.on_hand, remaining)
        if take <= 0:
            continue
        level.on_hand -= take
        remaining -= take
        movements.append(
            record_movement(
                db,
                reason="scan_out",
                product_id=product.id,
                quantity=take,
                from_zone_id=level.zone_id,
                to_job_id=job.id,
                user_id=user_id,
                scan=scan,
            )
        )
    return movements


def bring_back(
    db: Session,
    product: Product,
    job: Job,
    quantity: int,
    *,
    to_zone_id: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Count units back in from a job, onto the shelf in ``to_zone_id``.

    Without a zone they go back where they were last taken from for this job.
    """
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    out = out_on_job(db, product.id, job.id)
    if quantity > out:
        raise ScanError(
            409,
            f"Only {out} of {product.name} out on job {job.job_code}",
            "bulk_more_than_out",
            {"product": product.name, "job": job.job_code, "out": out},
        )
    if to_zone_id is None:
        to_zone_id = _last_out_zone(db, product.id, job.id)
    zone = _require_zone(db, to_zone_id)
    _level(db, product.id, zone.id).on_hand += quantity
    return record_movement(
        db,
        reason="scan_in",
        product_id=product.id,
        quantity=quantity,
        from_job_id=job.id,
        to_zone_id=zone.id,
        user_id=user_id,
        scan=scan,
    )


def settle_consumable(
    db: Session,
    product: Product,
    job: Job,
    returned: int,
    *,
    to_zone_id: int | None = None,
    user_id: int | None = None,
) -> tuple[int, int]:
    """Close a consumable's return for a job: ``returned`` units go back on the
    shelf, and whatever is still out after that is booked as used.

    Returns (returned, consumed). Returning nothing is valid and books it all as used.
    """
    if not is_consumable(product):
        raise ScanError(
            400,
            f"{product.name} is not a consumable; count it back in instead",
            "product_not_consumable",
            {"product": product.name},
        )
    if returned is None or int(returned) < 0:
        raise ScanError(400, "The returned quantity can't be below zero", "bulk_quantity_invalid")
    returned = int(returned)
    out = out_on_job(db, product.id, job.id)
    if returned > out:
        raise ScanError(
            409,
            f"Only {out} of {product.name} out on job {job.job_code}",
            "bulk_more_than_out",
            {"product": product.name, "job": job.job_code, "out": out},
        )
    if returned:
        bring_back(db, product, job, returned, to_zone_id=to_zone_id, user_id=user_id)
    consumed = out - returned
    if consumed:
        record_movement(
            db,
            reason="consume",
            product_id=product.id,
            quantity=consumed,
            from_job_id=job.id,
            user_id=user_id,
        )
    return returned, consumed


# --- Looking up by scan code ---------------------------------------------------


def find_bulk_product_by_scan_code(db: Session, scan_code: str) -> Product | None:
    """A bulk product whose barcode or SKU is the code, or the only bulk product
    stored in the zone (bin) whose code, barcode or QR code it is."""
    code = scan_code.strip()
    if not code:
        return None
    products = list(
        db.scalars(
            select(Product)
            .where(Product.tracking_mode == TrackingMode.BULK)
            .where((Product.barcode == code) | (Product.sku == code))
            .order_by(Product.id)
            .limit(2)
        ).all()
    )
    if len(products) == 1:
        return products[0]
    if products:
        # A barcode on two products: only a SKU match is certain.
        return next((product for product in products if product.sku == code), None)

    zone = find_zone_by_scan_code(db, code)
    if zone is None:
        return None
    product_ids = list(
        db.scalars(
            select(StockLevel.product_id)
            .join(Product, Product.id == StockLevel.product_id)
            .where(StockLevel.zone_id == zone.id, StockLevel.on_hand > 0, Product.tracking_mode == TrackingMode.BULK)
            .limit(2)
        ).all()
    )
    if len(product_ids) == 1:
        return db.get(Product, product_ids[0])
    return None


def find_zone_by_scan_code(db: Session, code: str) -> Zone | None:
    return db.scalar(
        select(Zone)
        .where((Zone.code == code) | (Zone.barcode == code) | (Zone.qr_code == code))
        .order_by(Zone.id)
        .limit(1)
    )


def zone_holds_bulk_stock(db: Session, zone_ids: list[int]) -> set[int]:
    if not zone_ids:
        return set()
    return set(
        db.scalars(
            select(StockLevel.zone_id).where(StockLevel.zone_id.in_(zone_ids), StockLevel.on_hand > 0).distinct()
        ).all()
    )
