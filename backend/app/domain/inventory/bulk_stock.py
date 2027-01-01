"""Quantity-tracked (bulk) stock: cables, clamps, tape and other items counted, not tagged.

A product is either ``serialized`` (one ``Device`` row per unit, today's model) or
``bulk``. Bulk stock has no device rows: what is on the shelf lives in
``stock_levels`` (one row per product and zone, with one owner), and what is out on a job is the
sum of its ``stock_movements`` rows. Whose the units are is explained in ``stock_owners``. Every change goes through a function here,
which changes ``stock_levels`` and appends the movement in the same session, so
the two cannot drift apart. The caller commits.

Consumables (``product_type = consumable``) are always bulk. They don't have to
come back from a job: whatever is counted back goes on the shelf again, and the
rest is booked as used (a ``consume`` movement) when the return is settled.
"""

from collections import defaultdict
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import case, func, literal, select, union_all, update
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
from app.domain.inventory.sites import ensure_same_site, job_site_id, site_of_zone_id, site_scope
from app.domain.inventory.stock_owners import (
    belongs_to,
    by_real_owner,
    owner_reads,
    owner_ranks,
    owner_to_store,
    products_with_owners,
    real_owner,
    require_choice,
)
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
            .order_by(StockLevel.on_hand.desc(), StockLevel.zone_id, StockLevel.id)
        ).all()
    )


# Movements that take units off a job: counted back in, used up, written off
# as missing, or handed back to the supplier straight from the job.
JOB_RETURN_REASONS = ("scan_in", "consume", "write_off", "return_supplier")


def job_ledger():
    """The movements of units without device rows from the side of each job, as a subquery.

    Every movement has one ``job_id``. One that went straight from a job to another (``job_move``)
    is there twice: it came back (``scan_in``) from the first and went out (``scan_out``) on the
    next. Add up what is out on jobs from here, never from the two job columns of a movement.
    """

    def rows(job_id, reason):
        return select(
            StockMovement.id.label("id"),
            StockMovement.created_at.label("created_at"),
            StockMovement.product_id.label("product_id"),
            StockMovement.owner_crew_id.label("owner_crew_id"),
            StockMovement.quantity.label("quantity"),
            job_id.label("job_id"),
            reason.label("reason"),
        ).where(StockMovement.device_id.is_(None), StockMovement.product_id.is_not(None), job_id.is_not(None))

    moved = StockMovement.reason == "job_move"
    return union_all(
        rows(func.coalesce(StockMovement.to_job_id, StockMovement.from_job_id), StockMovement.reason).where(~moved),
        rows(StockMovement.from_job_id, literal("scan_in")).where(moved),
        rows(StockMovement.to_job_id, literal("scan_out")).where(moved),
    ).subquery("job_ledger")


def _job_balance_columns(ledger):
    """Signed sums over a job ledger: units out, and units booked as used."""
    out = func.coalesce(
        func.sum(
            case(
                (ledger.c.reason == "scan_out", ledger.c.quantity),
                (ledger.c.reason.in_(JOB_RETURN_REASONS), -ledger.c.quantity),
                else_=0,
            )
        ),
        0,
    )
    consumed = func.coalesce(func.sum(case((ledger.c.reason == "consume", ledger.c.quantity), else_=0)), 0)
    return out, consumed


def _bulk_job_rows(db: Session, *, product_ids: list[int] | None = None, job_id: int | None = None):
    ledger = job_ledger()
    out, consumed = _job_balance_columns(ledger)
    query = (
        select(ledger.c.product_id, ledger.c.job_id, out, consumed)
        .join(Product, Product.id == ledger.c.product_id)
        .where(
            Product.tracking_mode == TrackingMode.BULK,
            ledger.c.reason.in_(("scan_out", *JOB_RETURN_REASONS)),
        )
        .group_by(ledger.c.product_id, ledger.c.job_id)
    )
    if product_ids is not None:
        query = query.where(ledger.c.product_id.in_(product_ids))
    if job_id is not None:
        query = query.where(ledger.c.job_id == job_id)
    return db.execute(query).all()


def out_on_job(db: Session, product_id: int, job_id: int) -> int:
    rows = _bulk_job_rows(db, product_ids=[product_id], job_id=job_id)
    return max(int(rows[0][2]), 0) if rows else 0


def out_per_owner(db: Session, product_id: int, job_id: int) -> dict[int | None, int]:
    """Units of a product without device rows still out on a job, per stored owner."""
    ledger = job_ledger()
    out, _consumed = _job_balance_columns(ledger)
    rows = db.execute(
        select(ledger.c.owner_crew_id, out)
        .where(
            ledger.c.product_id == product_id,
            ledger.c.job_id == job_id,
            ledger.c.reason.in_(("scan_out", *JOB_RETURN_REASONS)),
        )
        .group_by(ledger.c.owner_crew_id)
    ).all()
    return {stored: int(units) for stored, units in rows if int(units) > 0}


def own_owners(db: Session, product_ids: list[int]) -> dict[int, list[int]]:
    """Who owns units of each product besides its own owner: on the shelf or out on a job."""
    if not product_ids:
        return {}
    owners: dict[int, set[int]] = defaultdict(set)
    shelves = select(StockLevel.product_id, StockLevel.owner_crew_id).where(
        StockLevel.product_id.in_(product_ids), StockLevel.owner_crew_id.is_not(None), StockLevel.on_hand > 0
    )
    ledger = job_ledger()
    out, _consumed = _job_balance_columns(ledger)
    jobs = (
        select(ledger.c.product_id, ledger.c.owner_crew_id)
        .where(
            ledger.c.product_id.in_(product_ids),
            ledger.c.owner_crew_id.is_not(None),
            ledger.c.reason.in_(("scan_out", *JOB_RETURN_REASONS)),
        )
        .group_by(ledger.c.product_id, ledger.c.owner_crew_id, ledger.c.job_id)
        .having(out > 0)
    )
    for product_id, owner in [*db.execute(shelves).all(), *db.execute(jobs).all()]:
        owners[product_id].add(owner)
    return {product_id: sorted(ids) for product_id, ids in owners.items()}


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
    with_owners = products_with_owners(db, products)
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
                "last_zone_id": last_out_zone(db, product.id, job_id),
                "owners": out_owner_reads(db, product, job_id) if product.id in with_owners else [],
            }
        )
    lines.sort(key=lambda line: line["product_name"].lower())
    return lines


def out_owner_reads(db: Session, product: Product, job_id: int) -> list[dict]:
    """Whose units of the product are out on the job, for a client."""
    return owner_reads(db, by_real_owner(product, out_per_owner(db, product.id, job_id).items()), product)


def last_out_zone(db: Session, product_id: int, job_id: int, *owner: int | None) -> int | None:
    """Where units were last taken from for the job; with a stored owner, that owner's units first."""
    owned = [StockMovement.owner_crew_id.is_not_distinct_from(stored) for stored in owner]
    zone_id = db.scalar(
        select(StockMovement.from_zone_id)
        .where(
            *owned,
            StockMovement.product_id == product_id,
            StockMovement.to_job_id == job_id,
            StockMovement.reason == "scan_out",
            StockMovement.device_id.is_(None),
        )
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(1)
    )
    if zone_id is None:
        # They came straight from another job: the place they left before that one.
        zone_id = _zone_before_move(db, product_id, job_id, owned)
    if zone_id is None and owner:
        # The units went out under another owner, or nobody had their own then.
        return last_out_zone(db, product_id, job_id)
    return zone_id


def _zone_before_move(db: Session, product_id: int, job_id: int, owned: list) -> int | None:
    """Where units that were moved to the job from other jobs were taken from, the last move first."""
    seen = {job_id}
    waiting = [job_id]
    while waiting:
        current = waiting.pop(0)
        if current != job_id:
            zone_id = db.scalar(
                select(StockMovement.from_zone_id)
                .where(
                    *owned,
                    StockMovement.product_id == product_id,
                    StockMovement.to_job_id == current,
                    StockMovement.reason == "scan_out",
                    StockMovement.device_id.is_(None),
                    StockMovement.from_zone_id.is_not(None),
                )
                .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
                .limit(1)
            )
            if zone_id is not None:
                return zone_id
        sources = db.scalars(
            select(StockMovement.from_job_id)
            .where(
                *owned,
                StockMovement.product_id == product_id,
                StockMovement.to_job_id == current,
                StockMovement.reason == "job_move",
                StockMovement.device_id.is_(None),
                StockMovement.from_job_id.is_not(None),
            )
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        ).all()
        for source in sources:
            if source not in seen:
                seen.add(source)
                waiting.append(source)
    return None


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
    """The shelf row of a product in a zone, locked. It is made when there is none."""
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


def _require_shelf_for(product: Product, zone: Zone, level: StockLevel, stored: int | None) -> None:
    """The units of a product in one zone have one owner, so other units can't join them."""
    if level.on_hand and real_owner(product, level.owner_crew_id) != real_owner(product, stored):
        raise ScanError(
            409,
            f"{product.name} in {zone.path} belongs to somebody else; choose another location or move those units first",
            "bulk_zone_other_owner",
            {"product": product.name, "zone": zone.path},
        )


def _add_to_shelf(db: Session, product: Product, zone: Zone, quantity: int, stored: int | None) -> None:
    level = _level(db, product.id, zone.id)
    _require_shelf_for(product, zone, level, stored)
    if not level.on_hand:
        level.owner_crew_id = stored
    level.on_hand += quantity


def zone_to_return_to(db: Session, product: Product, zone_id: int | None, stored: int | None) -> int | None:
    """Where units of an owner go back to: the zone they left, or when it holds somebody else's by now,
    the zone at that site with the most of theirs."""
    db.flush()  # units of another owner may have gone back just before
    levels = levels_for_product(db, product.id)
    mine = [level for level in levels if real_owner(product, level.owner_crew_id) == real_owner(product, stored)]
    if zone_id is None or zone_id not in {level.zone_id for level in levels} - {level.zone_id for level in mine}:
        return zone_id
    site = site_of_zone_id(db, zone_id)
    return next((level.zone_id for level in mine if site_of_zone_id(db, level.zone_id) == site), zone_id)


def _shelf(db: Session, product: Product, zone_id: int | None = None, owner: int | None = None) -> list[StockLevel]:
    """The rows with units on the shelf, locked: in one zone or all, of the chosen owner or all."""
    db.flush()
    query = select(StockLevel).where(StockLevel.product_id == product.id, StockLevel.on_hand > 0)
    if zone_id is not None:
        query = query.where(StockLevel.zone_id == zone_id)
    # Lock in the same order everywhere, so two changes at once cannot deadlock.
    levels = db.scalars(
        query.order_by(StockLevel.zone_id, StockLevel.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    return [level for level in levels if belongs_to(product, level.owner_crew_id, owner)]


def _owned(levels: list[StockLevel]) -> list[tuple[int | None, int]]:
    return [(level.owner_crew_id, int(level.on_hand)) for level in levels]


def _in_order(db: Session, product: Product, levels: list[StockLevel], job: Job | None = None) -> list[StockLevel]:
    """The order to empty shelves in: see ``owner_ranks``, then the zone holding the most."""
    ranks = owner_ranks(db, product, _owned(levels), job)
    return sorted(
        levels,
        key=lambda level: (ranks[real_owner(product, level.owner_crew_id)], -level.on_hand, level.zone_id, level.id),
    )


def _take(levels: list[StockLevel], quantity: int) -> list[tuple[StockLevel, int]]:
    """Take units off the shelves in the order given. The caller checked that there are enough."""
    taken = []
    for level in levels:
        units = min(int(level.on_hand), quantity)
        if units <= 0:
            continue
        level.on_hand -= units
        quantity -= units
        taken.append((level, units))
    return taken


def _take_from_zone(db: Session, product: Product, zone: Zone, quantity: int) -> int | None:
    """Take units off a zone's shelf. Returns their stored owner."""
    level = _level(db, product.id, zone.id)
    if level.on_hand < quantity:
        raise ScanError(
            409,
            f"Only {level.on_hand} of {product.name} in {zone.path}",
            "bulk_not_enough_in_zone",
            {"product": product.name, "zone": zone.path, "on_hand": int(level.on_hand)},
        )
    level.on_hand -= quantity
    return level.owner_crew_id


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
    owner: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Put units into stock (from a supplier or a first count).

    Without an owner they get the owner of the units already there, or in an empty zone the product's.
    """
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, zone_id)
    level = _level(db, product.id, zone.id)
    stored = level.owner_crew_id if owner is None and level.on_hand else owner_to_store(db, product, owner)
    _add_to_shelf(db, product, zone, quantity, stored)
    return record_movement(
        db,
        reason="receive",
        product_id=product.id,
        owner_crew_id=stored,
        quantity=quantity,
        to_zone_id=zone.id,
        user_id=user_id,
        scan=scan,
    )


def _correct_shelf(
    db: Session,
    product: Product,
    zone: Zone,
    owner: int | None,
    reason: str,
    target,
    *,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement | None:
    """Set what a zone holds to ``target(units now)``, and log the difference.

    ``to_zone_id`` is set on the movement when units were found, ``from_zone_id`` when units
    were missing. ``owner`` is whose the units found in an empty zone are.
    """
    level = _level(db, product.id, zone.id)
    if owner is not None:
        _require_shelf_for(product, zone, level, owner_to_store(db, product, owner))
    delta = target(int(level.on_hand)) - int(level.on_hand)
    if delta == 0:
        return None
    if not level.on_hand:
        level.owner_crew_id = owner_to_store(db, product, owner)
    level.on_hand += delta
    return record_movement(
        db,
        reason=reason,
        product_id=product.id,
        owner_crew_id=level.owner_crew_id,
        quantity=abs(delta),
        from_zone_id=zone.id if delta < 0 else None,
        to_zone_id=zone.id if delta > 0 else None,
        user_id=user_id,
        scan=scan,
    )


def count(
    db: Session,
    product: Product,
    zone_id: int | None,
    counted: int,
    *,
    owner: int | None = None,
    user_id: int | None = None,
) -> StockMovement | None:
    """Set the units on the shelf in a zone to what was counted. Returns None when it already matched."""
    _require_bulk(product)
    if counted is None or int(counted) < 0:
        raise ScanError(400, "The counted quantity can't be below zero", "bulk_quantity_invalid")
    zone = _require_zone(db, zone_id)
    return _correct_shelf(db, product, zone, owner, "adjust", lambda now: int(counted), user_id=user_id)


def apply_count(
    db: Session,
    product: Product,
    zone_id: int,
    counted: int,
    expected: int,
    *,
    owner: int | None = None,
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
    difference = int(counted) - int(expected)
    return _correct_shelf(
        db, product, zone, owner, "stocktake", lambda now: max(now + difference, 0), user_id=user_id, scan=scan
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
    """Move units to another zone. They keep their owner."""
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    source = _require_zone(db, from_zone_id)
    target = _require_zone(db, to_zone_id)
    if source.id == target.id:
        raise ScanError(400, "Choose another location to move to", "bulk_move_same_zone")
    ensure_same_site(db, source.id, target.id)
    stored = _take_from_zone(db, product, source, quantity)
    _add_to_shelf(db, product, target, quantity, stored)
    return record_movement(
        db,
        reason="move",
        product_id=product.id,
        owner_crew_id=stored,
        quantity=quantity,
        from_zone_id=source.id,
        to_zone_id=target.id,
        user_id=user_id,
        scan=scan,
    )


def change_owner(
    db: Session, product: Product, zone_id: int | None, owner: int, *, user_id: int | None = None
) -> None:
    """Give the units in a zone to another owner. Logged as units leaving one owner and joining the other."""
    _require_bulk(product)
    zone = _require_zone(db, zone_id)
    target = owner_to_store(db, product, owner)
    level = _level(db, product.id, zone.id)
    if not level.on_hand:
        raise ScanError(
            409,
            f"Only 0 of {product.name} in {zone.path}",
            "bulk_not_enough_in_zone",
            {"product": product.name, "zone": zone.path, "on_hand": 0},
        )
    if real_owner(product, level.owner_crew_id) == real_owner(product, target):
        raise ScanError(400, "Choose another owner to give them to", "bulk_owner_same")
    for stored, zones in ((level.owner_crew_id, {"from_zone_id": zone.id}), (target, {"to_zone_id": zone.id})):
        record_movement(
            db,
            reason="change_owner",
            product_id=product.id,
            owner_crew_id=stored,
            quantity=int(level.on_hand),
            user_id=user_id,
            **zones,
        )
    level.owner_crew_id = target


def pack_for_transfer(
    db: Session, product: Product, quantity: int, zone_id: int | None, *, user_id: int | None = None
) -> StockMovement:
    """Take units off a zone's shelf and onto a transfer. They are on no shelf until received."""
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, zone_id)
    return record_movement(
        db,
        reason="transfer",
        product_id=product.id,
        owner_crew_id=_take_from_zone(db, product, zone, quantity),
        quantity=quantity,
        from_zone_id=zone.id,
        user_id=user_id,
    )


def put_on_shelf(
    db: Session,
    product: Product,
    quantity: int,
    zone_id: int | None,
    stored: int | None,
    reason: str,
    *,
    from_job_id: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> StockMovement:
    """Put units back on a zone's shelf under the owner stored with them: from a job, a transfer, or found again."""
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, zone_id)
    _add_to_shelf(db, product, zone, quantity, stored)
    return record_movement(
        db,
        reason=reason,
        product_id=product.id,
        owner_crew_id=stored,
        quantity=quantity,
        from_job_id=from_job_id,
        to_zone_id=zone.id,
        user_id=user_id,
        scan=scan,
    )


def send_out(
    db: Session,
    product: Product,
    job: Job,
    quantity: int,
    *,
    from_zone_id: int | None = None,
    owner: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> list[StockMovement]:
    """Take units off the shelf and out on a job.

    With ``from_zone_id`` all units come from that zone, and with ``owner`` all are that owner's.
    Otherwise the job owner's units go first, then the product owner's, then the others', each
    from the zones holding the most first, so one scan can empty two bins. With several sites, the
    shelves of the site that supplies the job go before all others, as on the pick list.
    """
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    zone = _require_zone(db, from_zone_id) if from_zone_id is not None else None
    levels = _shelf(db, product, from_zone_id, owner)
    available = sum(level.on_hand for level in levels)
    if available < quantity and zone is not None:
        raise ScanError(
            409,
            f"Only {available} of {product.name} in {zone.path}",
            "bulk_not_enough_in_zone",
            {"product": product.name, "zone": zone.path, "on_hand": available},
        )
    if available < quantity:
        raise ScanError(
            409,
            f"Only {available} of {product.name} on hand",
            "bulk_not_enough_on_hand",
            {"product": product.name, "on_hand": available},
        )
    scope = site_scope(db, job_site_id(db, job)) if zone is None else None
    if scope is None:
        levels = _in_order(db, product, levels, job)
    else:
        # Ordered apart: who has the most elsewhere says nothing about this site.
        here = [level for level in levels if level.zone_id in scope.zone_ids]
        elsewhere = [level for level in levels if level.zone_id not in scope.zone_ids]
        levels = [*_in_order(db, product, here, job), *_in_order(db, product, elsewhere, job)]
    # One time for all of them: together they are one trip.
    now = datetime.now(UTC)
    movements = [
        record_movement(
            db,
            reason="scan_out",
            product_id=product.id,
            owner_crew_id=level.owner_crew_id,
            quantity=units,
            from_zone_id=level.zone_id,
            to_job_id=job.id,
            user_id=user_id,
            scan=scan,
        )
        for level, units in _take(levels, quantity)
    ]
    for movement in movements:
        movement.created_at = now
    return movements


def split_out_units(
    db: Session, product: Product, job: Job, quantity: int, owner: int | None, *, ask_owner: bool
) -> list[tuple[int | None, int]]:
    """Which units still out on a job a quantity is, as (stored owner, units).

    Without a chosen owner, several owners' units need one, unless it is all of them or
    ``ask_owner`` is off: then the order is the one they go out in.
    """
    out = [
        (stored, units)
        for stored, units in out_per_owner(db, product.id, job.id).items()
        if belongs_to(product, stored, owner)
    ]
    total = sum(units for _stored, units in out)
    if quantity > total:
        raise ScanError(
            409,
            f"Only {total} of {product.name} out on job {job.job_code}",
            "bulk_more_than_out",
            {"product": product.name, "job": job.job_code, "out": total},
        )
    if ask_owner and quantity < total:
        require_choice(product, out, owner)
    ranks = owner_ranks(db, product, out, job)
    out.sort(key=lambda row: (ranks[real_owner(product, row[0])], row[0] or 0))
    split = []
    for stored, units in out:
        part = min(units, quantity)
        if part > 0:
            split.append((stored, part))
            quantity -= part
    return split


def bring_back(
    db: Session,
    product: Product,
    job: Job,
    quantity: int,
    *,
    to_zone_id: int | None = None,
    owner: int | None = None,
    ask_owner: bool = False,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> list[StockMovement]:
    """Count units back in from a job, onto the shelf in ``to_zone_id``.

    Without a zone they go back where that owner's units were last taken from for this job.
    """
    _require_bulk(product)
    quantity = _require_quantity(quantity)
    split = split_out_units(db, product, job, quantity, owner, ask_owner=ask_owner)
    if to_zone_id is not None:
        # One location can't hold units of several owners.
        require_choice(product, split, owner)
    return [
        put_on_shelf(
            db,
            product,
            units,
            to_zone_id
            if to_zone_id is not None
            else zone_to_return_to(db, product, last_out_zone(db, product.id, job.id, stored), stored),
            stored,
            "scan_in",
            from_job_id=job.id,
            user_id=user_id,
            scan=scan,
        )
        for stored, units in split
    ]


def take_off_job(
    db: Session,
    product: Product,
    job: Job,
    quantity: int,
    reason: str,
    *,
    owner: int | None = None,
    user_id: int | None = None,
) -> list[StockMovement]:
    """Book units out on a job as not coming back: used up, missing or handed to the supplier."""
    return [
        record_movement(
            db,
            reason=reason,
            product_id=product.id,
            owner_crew_id=stored,
            quantity=units,
            from_job_id=job.id,
            user_id=user_id,
        )
        for stored, units in split_out_units(db, product, job, quantity, owner, ask_owner=True)
    ]


def move_between_jobs(
    db: Session,
    product: Product,
    from_job: Job,
    to_job: Job,
    quantity: int,
    *,
    owner: int | None = None,
    user_id: int | None = None,
    scan: InventoryAuditLog | None = None,
) -> list[StockMovement]:
    """Send units that are out on a job straight to another job. No shelf changes, and they keep their owner.

    Also for sub-rented units, which have no device rows either. Without an owner, units go in
    the order they go out in.
    """
    quantity = _require_quantity(quantity)
    return [
        record_movement(
            db,
            reason="job_move",
            product_id=product.id,
            owner_crew_id=stored,
            quantity=units,
            from_job_id=from_job.id,
            to_job_id=to_job.id,
            user_id=user_id,
            scan=scan,
        )
        for stored, units in split_out_units(db, product, from_job, quantity, owner, ask_owner=False)
    ]


def settle_consumable(
    db: Session,
    product: Product,
    job: Job,
    returned: int,
    *,
    to_zone_id: int | None = None,
    owner: int | None = None,
    user_id: int | None = None,
) -> tuple[int, int]:
    """Close a consumable's return for a job: ``returned`` units go back on the
    shelf, and whatever is still out after that is booked as used.

    With ``owner`` only that owner's units are settled. Returns (returned, consumed).
    Returning nothing is valid and books it all as used.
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
    if returned:
        bring_back(
            db, product, job, returned, to_zone_id=to_zone_id, owner=owner, ask_owner=True, user_id=user_id
        )
        db.flush()
    consumed = sum(
        units
        for stored, units in out_per_owner(db, product.id, job.id).items()
        if belongs_to(product, stored, owner)
    )
    if consumed:
        take_off_job(db, product, job, consumed, "consume", owner=owner, user_id=user_id)
    return returned, consumed


def release_owner(db: Session, crew_member_id: int) -> set[int]:
    """Before a crew member is deleted: their units become the product owner's. Returns the products."""
    mine = StockLevel.owner_crew_id == crew_member_id
    product_ids = set(db.scalars(select(StockLevel.product_id).where(mine)).all())
    for product_id in sorted(product_ids):
        lock_product(db, product_id)
    db.execute(update(StockLevel).where(mine).values(owner_crew_id=None))
    db.execute(
        update(StockMovement).where(StockMovement.owner_crew_id == crew_member_id).values(owner_crew_id=None)
    )
    return product_ids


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
            .distinct()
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
