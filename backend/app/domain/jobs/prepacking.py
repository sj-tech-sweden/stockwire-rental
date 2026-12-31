"""Prepack a job, load it, and unpack what came back.

Packing a job can take two steps. First gear is **prepacked**: it gets a place in a case for the job,
but stays in the warehouse and is not out. Later the case is **loaded**: one scan of it sends out the
case and all that is in it. Check-in can take two steps too: the case is **unloaded** with everything
in it, and **unpacked** when there is time.

What lies in a case in between is in ``PackedItem``. Once it is out, it is in ``JobCaseItem`` (see
case_packing.py). What a case normally holds (``Device.case_device_id``) never changes here, and where
something belongs (``Device.location_zone_id``) doesn't either.

Counted units leave their shelf when they are prepacked, and are back on one when they are unpacked.
Sub-rented units have no shelf: they stay "on hand", and the rows here say how many are spoken for.

A case is packed for one job at a time. When the job is closed, its gear stays in the case, to be
unpacked, and another job can take it.

The caller commits.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.inventory import bulk_stock
from app.domain.inventory.models import Device, Product, StockMovement, Zone
from app.domain.inventory.movements import record_movement, record_rental_scan, scan_device_out
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.scan_support import (
    CLOSED_JOB_STATUSES,
    SCAN_OUT_STATUSES,
    _collect_case_devices,
    _device_label,
    _ensure_job_requirement,
    _job_out_blocker,
    _lock_devices_for_update,
)
from app.domain.inventory.scan_lookup import AmbiguousScanCodeError, _find_device_by_scan_code
from app.domain.jobs import case_packing
from app.domain.jobs.models import Job, JobRequirement, PackedItem

PREPACKED = "prepacked"
UNLOADED = "unloaded"
TAKEN = "taken"


# --- Finding rows -----------------------------------------------------------------


def item_of(db: Session, device_id: int) -> PackedItem | None:
    return db.scalar(select(PackedItem).where(PackedItem.device_id == device_id, PackedItem.state != TAKEN))


def items_of(db: Session, device_ids: Collection[int]) -> dict[int, PackedItem]:
    if not device_ids:
        return {}
    rows = db.scalars(select(PackedItem).where(PackedItem.device_id.in_(device_ids), PackedItem.state != TAKEN))
    return {row.device_id: row for row in rows}


def holder(db: Session, item: PackedItem | None) -> Job | None:
    """The job something is held for, or None when anybody can take it."""
    if item is None or item.state != PREPACKED or item.job_id is None:
        return None
    job = db.get(Job, item.job_id)
    return job if job is not None and job.status not in CLOSED_JOB_STATUSES else None


def rows_inside(db: Session, case_id: int, *, usual: bool = False) -> list[PackedItem]:
    """Every row for something in the case, also in cases inside it.

    With ``usual`` it also looks in the cases that normally are in it and have no row themselves,
    as a case that came home in the case where it lives.
    """
    rows: list[PackedItem] = []
    seen = {case_id}
    frontier = [case_id]
    while frontier:
        found = db.scalars(
            select(PackedItem)
            .where(PackedItem.case_device_id.in_(frontier), PackedItem.state != TAKEN)
            .order_by(PackedItem.id)
        ).all()
        inside = [row.device_id for row in found if row.device_id is not None]
        if usual:
            at_home = db.scalars(
                select(Device.id).where(Device.case_device_id.in_(frontier), Device.current_job_id.is_(None))
            ).all()
            placed = items_of(db, at_home)
            inside += [device_id for device_id in at_home if device_id not in placed]
        rows += found
        frontier = [device_id for device_id in inside if device_id not in seen]
        seen.update(frontier)
    return rows


def _links(db: Session, job_id: int) -> case_packing.CaseLinks:
    rows = db.execute(
        select(PackedItem.device_id, PackedItem.case_device_id).where(
            PackedItem.job_id == job_id, PackedItem.state == PREPACKED, PackedItem.device_id.is_not(None)
        )
    ).all()
    return {device_id: case_id for device_id, case_id in rows}


def prepacked_counts(db: Session, job_ids: Collection[int]) -> dict[int, dict[int, int]]:
    """``{job: {product: units}}`` that are prepacked and can go out. Something broken doesn't count."""
    counts: dict[int, dict[int, int]] = {job_id: {} for job_id in job_ids}
    if not job_ids:
        return counts
    rows = db.execute(
        select(PackedItem.job_id, PackedItem.product_id, func.sum(PackedItem.quantity))
        .outerjoin(Device, Device.id == PackedItem.device_id)
        .where(
            PackedItem.job_id.in_(job_ids),
            PackedItem.state == PREPACKED,
            PackedItem.device_id.is_(None) | Device.status.in_(SCAN_OUT_STATUSES),
        )
        .group_by(PackedItem.job_id, PackedItem.product_id)
    ).all()
    for job_id, product_id, units in rows:
        counts[job_id][product_id] = int(units)
    return counts


def progress(db: Session, job_ids: Collection[int]) -> dict[int, dict[str, int]]:
    """Units needed, prepacked and loaded for each job. More than is needed doesn't count."""
    packed = prepacked_counts(db, job_ids)
    result = {job_id: {"needed": 0, "prepacked": 0, "loaded": 0} for job_id in job_ids}
    for requirement in db.scalars(select(JobRequirement).where(JobRequirement.job_id.in_(job_ids))).all():
        needed = int(requirement.quantity_required or 0)
        loaded = min(int(requirement.quantity_picked or 0), needed)
        totals = result[requirement.job_id]
        totals["needed"] += needed
        totals["loaded"] += loaded
        totals["prepacked"] += min(packed[requirement.job_id].get(requirement.product_id, 0), needed - loaded)
    return result


# --- Whose it is ------------------------------------------------------------------


def _refusal(db: Session, device: Device, item: PackedItem) -> ScanError:
    label = _device_label(device)
    held_for = holder(db, item)
    job = held_for or (db.get(Job, item.job_id) if item.job_id is not None else None)
    case = db.get(Device, item.case_device_id) if item.case_device_id is not None else None
    params = {"device": label, "job": job.job_code if job else "", "case": _device_label(case) if case else ""}
    if held_for is not None:
        where = f" in {params['case']}" if case else ""
        return ScanError(409, f"{label} is packed for job {held_for.job_code}{where}", "prepacked_for_other_job", params)
    return ScanError(409, f"{label} still holds gear from another job", "case_not_unpacked", params)


def require_free(db: Session, job: Job, device: Device, is_case: bool, take: bool) -> None:
    """Refuse a device that is packed for another job, or a case that holds another job's gear.

    ``take`` is the answer of somebody who saw that refusal: take it, with all that is in the case.
    """
    if take:
        return
    own = item_of(db, device.id)
    held_for = holder(db, own)
    if held_for is not None and held_for.id != job.id:
        raise _refusal(db, device, own)
    if is_case:
        others = [row for row in rows_inside(db, device.id, usual=True) if row.job_id != job.id]
        if others:
            raise _refusal(db, device, next((row for row in others if holder(db, row)), others[0]))


def _note_taken(db: Session, item: PackedItem, by_job: Job) -> None:
    """Leave a note for the job that something was packed for, so that it shows there what is gone."""
    held_for = holder(db, item)
    if held_for is None or held_for.id == by_job.id:
        return
    db.add(
        PackedItem(
            job_id=held_for.id,
            state=TAKEN,
            case_device_id=item.case_device_id,
            device_id=item.device_id,
            product_id=item.product_id,
            quantity=item.quantity,
            taken_by_job_id=by_job.id,
        )
    )


def replaced(db: Session, job_id: int, product_id: int, quantity: int) -> None:
    """Units of a product were packed for the job: as many notes that some were taken are settled."""
    notes = db.scalars(
        select(PackedItem)
        .where(PackedItem.job_id == job_id, PackedItem.product_id == product_id, PackedItem.state == TAKEN)
        .order_by(PackedItem.id)
    ).all()
    for note in notes:
        if quantity <= 0:
            break
        used = min(quantity, note.quantity)
        quantity -= used
        if used == note.quantity:
            db.delete(note)
        else:
            note.quantity -= used


def leave_case(db: Session, device_ids: Collection[int]) -> None:
    """Devices were put somewhere else by hand: they are no longer waiting to be unpacked.

    What is packed for a job stays so: changing where something belongs says nothing about that.
    """
    for item in items_of(db, device_ids).values():
        if holder(db, item) is None:
            db.delete(item)
    db.flush()


# --- Prepacking -------------------------------------------------------------------


@dataclass
class Packed:
    """What one scan prepacked or loaded."""

    devices: list[Device] = field(default_factory=list)
    # For each device that went out, its movement; and those of the units.
    movements: dict[int, StockMovement] = field(default_factory=dict)
    unit_movements: list[StockMovement] = field(default_factory=list)
    # In the case, but it can't go along.
    left: list[Device] = field(default_factory=list)


def _usable(device: Device) -> bool:
    return device.current_job_id is None and device.status in SCAN_OUT_STATUSES


def lock_with_contents(db: Session, device: Device) -> list[Device]:
    """The device, what it normally holds and what is packed in it, locked."""
    rows = {row.id: row for row in _collect_case_devices(db, device)}
    inside = [row.device_id for row in rows_inside(db, device.id, usual=True) if row.device_id is not None]
    for extra in db.scalars(select(Device).where(Device.id.in_(inside))).all() if inside else ():
        rows.setdefault(extra.id, extra)
    return _lock_devices_for_update(db, list(rows.values()))


def claim(db: Session, job: Job, device: Device, case_id: int | None, user_id: int | None) -> Packed:
    """Give the device a place for the job, and with a case all that is in it.

    The caller locked the devices and checked :func:`require_free`.
    """
    result = Packed()
    rows = rows_inside(db, device.id, usual=True)
    own = item_of(db, device.id)
    for row in rows if own is None else [own, *rows]:
        _note_taken(db, row, job)
        if row.job_id != job.id or row.state != PREPACKED:
            replaced(db, job.id, row.product_id, row.quantity)
        row.job_id = job.id
        row.state = PREPACKED
        row.packed_by_user_id = user_id
    if own is None:
        own = PackedItem(job_id=job.id, state=PREPACKED, device_id=device.id, product_id=device.product_id, quantity=1)
        own.packed_by_user_id = user_id
        db.add(own)
        replaced(db, job.id, device.product_id, 1)
    own.case_device_id = case_id
    own.waiting_zone_id = None
    db.flush()

    contents = [row for row in _collect_case_devices(db, device) if row.id != device.id]
    placed = items_of(db, [row.id for row in contents])
    in_case = {device.id} | {row.device_id for row in rows if row.device_id is not None}
    for row in contents:
        item = placed.get(row.id)
        if item is not None and row.id in in_case:
            continue
        inside = row.case_device_id if row.case_device_id in in_case else None
        if item is not None and item.job_id == job.id and item.state == PREPACKED:
            # Prepacked before its case: when it was loose, it is in its usual case after all.
            if item.case_device_id is None and inside is not None:
                item.case_device_id = inside
                in_case.add(row.id)
            continue
        if item is not None or not _usable(row) or inside is None:
            result.left.append(row)
            continue
        db.add(
            PackedItem(
                job_id=job.id,
                state=PREPACKED,
                case_device_id=inside,
                device_id=row.id,
                product_id=row.product_id,
                quantity=1,
                packed_by_user_id=user_id,
            )
        )
        replaced(db, job.id, row.product_id, 1)
        in_case.add(row.id)
        result.devices.append(row)
    db.flush()
    result.devices.insert(0, device)
    return result


def open_case(db: Session, job: Job, code: str | None, take: bool, user_id: int | None) -> Device | None:
    """The case a client packs in, prepacked for the job. None when the code is no case at all."""
    if not code:
        return None
    case = case_packing.find_open_case(db, code)
    if case is None:
        return None
    if case.current_job_id is not None:
        raise ScanError(
            409, f"{_device_label(case)} is already loaded; close it first", "case_already_loaded", {"case": _device_label(case)}
        )
    item = item_of(db, case.id)
    if item is None or item.job_id != job.id or item.state != PREPACKED:
        lock_with_contents(db, case)
        require_free(db, job, case, True, take)
        claim(db, job, case, None, user_id)
    return case


def move_in(db: Session, job: Job, item: PackedItem, case_id: int | None) -> None:
    """Put something that is prepacked in another case of the job, or make it loose."""
    if item.device_id is not None and case_packing.is_within(_links(db, job.id), case_id, item.device_id):
        raise ScanError(400, "A case cannot be packed in a case inside it", "move_into_itself")
    item.case_device_id = case_id
    item.waiting_zone_id = None
    db.flush()


def _unit_rows(db: Session, job_id: int, product_id: int) -> list[PackedItem]:
    return list(
        db.scalars(
            select(PackedItem)
            .where(
                PackedItem.job_id == job_id,
                PackedItem.product_id == product_id,
                PackedItem.device_id.is_(None),
                PackedItem.state == PREPACKED,
            )
            .order_by(PackedItem.id)
        ).all()
    )


def _add_units(
    db: Session,
    job_id: int | None,
    product_id: int,
    quantity: int,
    *,
    state: str,
    case_id: int | None,
    owner: int | None,
    zone_id: int | None,
    user_id: int | None,
) -> None:
    row = db.scalar(
        select(PackedItem).where(
            PackedItem.job_id.is_not_distinct_from(job_id),
            PackedItem.product_id == product_id,
            PackedItem.state == state,
            PackedItem.device_id.is_(None),
            PackedItem.case_device_id.is_not_distinct_from(case_id),
            PackedItem.owner_crew_id.is_not_distinct_from(owner),
            PackedItem.from_zone_id.is_not_distinct_from(zone_id),
            PackedItem.waiting_zone_id.is_(None),
        )
    )
    if row is None:
        db.add(
            PackedItem(
                job_id=job_id,
                state=state,
                case_device_id=case_id,
                product_id=product_id,
                quantity=quantity,
                owner_crew_id=owner,
                from_zone_id=zone_id,
                packed_by_user_id=user_id,
            )
        )
    else:
        row.quantity += quantity
        row.packed_by_user_id = user_id
    db.flush()


def prepack_units(
    db: Session,
    job: Job,
    product: Product,
    quantity: int,
    case_id: int | None,
    *,
    from_zone_id: int | None = None,
    owner: int | None = None,
    user_id: int | None = None,
) -> list[StockMovement]:
    """Take counted units off their shelf and pack them. The caller has locked the product."""
    movements = bulk_stock.send_out(
        db, product, job, quantity, from_zone_id=from_zone_id, owner=owner, reason="prepack", user_id=user_id
    )
    for movement in movements:
        _add_units(
            db, job.id, product.id, movement.quantity, state=PREPACKED, case_id=case_id,
            owner=movement.owner_crew_id, zone_id=movement.from_zone_id, user_id=user_id,
        )
    replaced(db, job.id, product.id, quantity)
    return movements


def rentals_spoken_for(db: Session, product_id: int, *, but_loose_for: int | None = None) -> int:
    """Sub-rented units on hand that are prepacked. Those loose for one job can be left out."""
    query = select(func.coalesce(func.sum(PackedItem.quantity), 0)).where(
        PackedItem.product_id == product_id, PackedItem.device_id.is_(None), PackedItem.state == PREPACKED
    )
    if but_loose_for is not None:
        query = query.where(
            (PackedItem.job_id != but_loose_for) | PackedItem.job_id.is_(None) | PackedItem.case_device_id.is_not(None)
        )
    return int(db.scalar(query) or 0)


def prepack_rental(db: Session, job: Job, product: Product, quantity: int, case_id: int | None, user_id: int | None) -> None:
    """Pack sub-rented units. The caller has locked the product."""
    if int(product.rental_on_hand or 0) - rentals_spoken_for(db, product.id) < quantity:
        raise ScanError(400, "No received rental units are available for this product", "rental_none_on_hand")
    _add_units(
        db, job.id, product.id, quantity, state=PREPACKED, case_id=case_id, owner=None, zone_id=None, user_id=user_id
    )
    replaced(db, job.id, product.id, quantity)


# --- Loading ----------------------------------------------------------------------


def _add_picked(db: Session, job: Job, product_id: int, quantity: int) -> None:
    _ensure_job_requirement(db, job.id, product_id)
    requirement = db.scalar(
        select(JobRequirement)
        .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product_id)
        .with_for_update()
    )
    requirement.quantity_picked = int(requirement.quantity_picked or 0) + quantity


def _units_leave(
    db: Session, job: Job, item: PackedItem, quantity: int, case_id: int | None, user_id: int | None
) -> list[StockMovement]:
    """Prepacked units go out on the job."""
    product = bulk_stock.lock_product(db, item.product_id)
    now = _still_there(db, [item.id])
    if not now:
        return []
    quantity = min(quantity, now[0].quantity)
    if bulk_stock.is_bulk(product):
        movements = [
            record_movement(
                db,
                reason="scan_out",
                product_id=product.id,
                owner_crew_id=item.owner_crew_id,
                quantity=quantity,
                to_job_id=job.id,
                user_id=user_id,
            )
        ]
    else:
        movements = [
            record_rental_scan(db, product, "rental_job_out", job_id=job.id, user_id=user_id) for _unit in range(quantity)
        ]
    _add_picked(db, job, item.product_id, quantity)
    if case_id is not None:
        case_packing.add_units(db, job.id, item.product_id, case_id, quantity, user_id)
    if quantity == item.quantity:
        db.delete(item)
    else:
        item.quantity -= quantity
    db.flush()
    return movements


def load_device(db: Session, job: Job, device: Device, into: Device | None, user_id: int | None) -> Packed:
    """Send out a prepacked device, and with a case everything that is packed in it.

    What can't go out (broken since it was packed, for example) stays on the list of what is prepacked.
    The caller locked the devices.
    """
    result = Packed()
    own = item_of(db, device.id)
    rows = rows_inside(db, device.id)
    devices = {
        row.id: row
        for row in db.scalars(select(Device).where(Device.id.in_([r.device_id for r in rows if r.device_id is not None]))).all()
    }
    if into is not None and into.id != device.id:
        parent_id = into.id
    else:
        usual = db.get(Device, own.case_device_id) if own.case_device_id is not None else None
        parent_id = usual.id if usual is not None and usual.current_job_id == job.id else None

    def send(row: PackedItem, item: Device, case_id: int | None) -> None:
        _add_picked(db, job, item.product_id, 1)
        result.movements[item.id] = scan_device_out(db, item, job.id, user_id=user_id)
        case_packing.place_device(db, job, item, case_id, user_id)
        result.devices.append(item)
        db.delete(row)

    send(own, device, parent_id)
    for row in rows:
        if row.device_id is None:
            result.unit_movements += _units_leave(db, job, row, row.quantity, row.case_device_id, user_id)
            continue
        item = devices[row.device_id]
        if _usable(item):
            send(row, item, row.case_device_id)
        else:
            result.left.append(item)
    db.flush()
    return result


def load_loose_units(
    db: Session, job: Job, product: Product, quantity: int, into_id: int | None, owner: int | None, user_id: int | None
) -> tuple[int, list[StockMovement]]:
    """Send out units that are prepacked without a case, before more are taken off a shelf.

    Returns how many there were, at most ``quantity``. The caller has locked the product.
    """
    taken = 0
    movements: list[StockMovement] = []
    for row in _unit_rows(db, job.id, product.id):
        if row.case_device_id is not None or not bulk_stock.belongs_to(product, row.owner_crew_id, owner):
            continue
        units = min(row.quantity, quantity - taken)
        if units <= 0:
            break
        gone = _units_leave(db, job, row, units, into_id, user_id)
        movements += gone
        taken += sum(movement.quantity for movement in gone)
    return taken, movements


def drop_loose_unit(db: Session, job_id: int, product_id: int) -> None:
    """One loose sub-rented unit went out by a scan of its own."""
    row = next((row for row in _unit_rows(db, job_id, product_id) if row.case_device_id is None), None)
    if row is None:
        return
    if row.quantity == 1:
        db.delete(row)
    else:
        row.quantity -= 1
    db.flush()


def loose_units(db: Session, job_id: int, product_id: int) -> int:
    return sum(row.quantity for row in _unit_rows(db, job_id, product_id) if row.case_device_id is None)


# --- Unloading and unpacking ------------------------------------------------------


def on_job_inside(db: Session, job: Job, case: Device) -> tuple[list[Device], case_packing.CaseLinks]:
    """What is out on the job and in the case, with in which case each is."""
    devices = list(db.scalars(select(Device).where(Device.current_job_id == job.id).order_by(Device.id)).all())
    links = case_packing.case_links(db, job.id, devices)
    inside = [row for row in devices if row.id != case.id and case_packing.is_within(links, links[row.id], case.id)]
    return inside, links


def came_back(db: Session, job: Job, device: Device, case_id: int, user_id: int | None) -> None:
    """A device is back in a case. When it doesn't live there, it is to be unpacked."""
    if device.case_device_id == case_id:
        return
    db.add(
        PackedItem(
            job_id=job.id,
            state=UNLOADED,
            case_device_id=case_id,
            device_id=device.id,
            product_id=device.product_id,
            quantity=1,
            packed_by_user_id=user_id,
        )
    )
    db.flush()


def units_came_back(
    db: Session, job: Job, product: Product, quantity: int, case_id: int, user_id: int | None
) -> list[StockMovement]:
    """Units are back in a case, but on no shelf yet. The caller has locked the product."""
    if not bulk_stock.is_bulk(product):
        movements = [
            record_rental_scan(db, product, "rental_job_in", job_id=job.id, user_id=user_id) for _unit in range(quantity)
        ]
        _add_units(
            db, job.id, product.id, quantity, state=UNLOADED, case_id=case_id, owner=None, zone_id=None, user_id=user_id
        )
        return movements
    movements = []
    for stored, units in bulk_stock.split_out_units(db, product, job, quantity, None, ask_owner=False):
        zone_id = bulk_stock.last_out_zone(db, product.id, job.id, stored)
        movements.append(
            record_movement(
                db,
                reason="scan_in",
                product_id=product.id,
                owner_crew_id=stored,
                quantity=units,
                from_job_id=job.id,
                user_id=user_id,
            )
        )
        _add_units(
            db, job.id, product.id, units, state=UNLOADED, case_id=case_id, owner=stored, zone_id=zone_id, user_id=user_id
        )
    return movements


def _still_there(db: Session, item_ids: Collection[int]) -> list[PackedItem]:
    """The rows as they are now, locked. Somebody else can have loaded or unpacked some meanwhile.

    Lock the product of counted units first, as everything that changes their number does.
    """
    return list(
        db.scalars(
            select(PackedItem)
            .where(PackedItem.id.in_(item_ids))
            .order_by(PackedItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    )


def unpack(db: Session, items: Iterable[PackedItem], *, zone_id: int | None = None, user_id: int | None = None) -> None:
    """Take things out of their case. Counted units go on a shelf: ``zone_id``, or the one they came from."""
    items = list(items)
    products = {
        product_id: bulk_stock.lock_product(db, product_id)
        for product_id in sorted({item.product_id for item in items if item.device_id is None})
    }
    items = _still_there(db, [item.id for item in items])
    case_ids = {item.case_device_id for item in items} - {None}
    for item in items:
        if item.device_id is None:
            product = products[item.product_id]
            if bulk_stock.is_bulk(product):
                target = zone_id or bulk_stock.zone_to_return_to(db, product, item.from_zone_id, item.owner_crew_id)
                bulk_stock.put_on_shelf(
                    db, product, item.quantity, target, item.owner_crew_id, "unpack", from_job_id=item.job_id, user_id=user_id
                )
        db.delete(item)
        db.flush()
    for case_id in case_ids:
        _case_done(db, case_id)


def _case_done(db: Session, case_id: int) -> None:
    """A case is ready for something else once all that is left in it is what it normally holds."""
    own = item_of(db, case_id)
    rows = rows_inside(db, case_id)
    if own is None or own.case_device_id is not None or holder(db, own) is not None:
        return
    for row in rows:
        device = db.get(Device, row.device_id) if row.device_id is not None else None
        if device is None or device.case_device_id != row.case_device_id:
            return
    for row in [own, *rows]:
        db.delete(row)
    db.flush()


def loose_from_case(db: Session, job: Job, case: Device) -> bool:
    """Whether something that normally is in the case was prepacked for the job by itself."""
    contents = [row.id for row in _collect_case_devices(db, case) if row.id != case.id]
    return any(
        row.job_id == job.id and row.state == PREPACKED and row.case_device_id is None
        for row in items_of(db, contents).values()
    )


def with_contents(db: Session, items: Iterable[PackedItem]) -> list[PackedItem]:
    """The rows, and for a case the rows of all that is in it."""
    result = {item.id: item for item in items}
    for item in list(result.values()):
        if item.device_id is not None:
            result.update({row.id: row for row in rows_inside(db, item.device_id)})
    return list(result.values())


def find_for_unpacking(db: Session, code: str) -> tuple[Device | None, list[PackedItem]]:
    """What a scan while unpacking means: a thing in a case, or a case with all that is in it."""
    try:
        device = _find_device_by_scan_code(db, code)
    except AmbiguousScanCodeError as exc:
        raise ScanError(409, str(exc), "ambiguous_code", {"code": code, "tags": ""}) from None
    if device is None:
        return None, []
    own = item_of(db, device.id)
    rows = [] if own is None else [own]
    return device, [*rows, *rows_inside(db, device.id, usual=True)]


# --- For the app ------------------------------------------------------------------


@dataclass
class _Names:
    products: dict[int, Product]
    devices: dict[int, Device]
    zones: dict[int, str]
    jobs: dict[int, Job]


def _names(db: Session, rows: list[PackedItem]) -> _Names:
    def fetch(model, ids: set[int | None]) -> dict:
        ids.discard(None)
        return {row.id: row for row in db.scalars(select(model).where(model.id.in_(ids))).all()} if ids else {}

    devices = fetch(Device, {row.device_id for row in rows} | {row.case_device_id for row in rows})
    devices |= fetch(Device, {device.case_device_id for device in devices.values()} - set(devices))
    products = fetch(Product, {row.product_id for row in rows} | {device.product_id for device in devices.values()})
    zones = fetch(
        Zone,
        {row.from_zone_id for row in rows}
        | {row.waiting_zone_id for row in rows}
        | {device.location_zone_id for device in devices.values()},
    )
    jobs = fetch(Job, {row.job_id for row in rows} | {row.taken_by_job_id for row in rows})
    return _Names(products, devices, {zone_id: zone.path for zone_id, zone in zones.items()}, jobs)


def _case_read(names: _Names, case_id: int | None) -> dict:
    case = names.devices.get(case_id)
    product = names.products.get(case.product_id) if case is not None else None
    return {
        "case_device_id": case.id if case is not None else None,
        "case_tag": case.asset_tag if case is not None else None,
        "case_name": product.name if product is not None else None,
    }


def _line(names: _Names, row: PackedItem) -> dict:
    device = names.devices.get(row.device_id)
    product = names.products.get(row.product_id)
    return {
        "id": row.id,
        "device_id": row.device_id,
        "asset_tag": device.asset_tag if device is not None else None,
        "product_id": row.product_id,
        "product_name": product.name if product is not None else "",
        "quantity": row.quantity,
        "is_case": device is not None and product is not None and product.product_type == "case",
        **_case_read(names, row.case_device_id),
    }


def _sort_key(line: dict) -> tuple:
    return (not line["is_case"], line["product_name"].lower(), line["asset_tag"] or "", line["id"])


def job_view(db: Session, job: Job) -> dict:
    """What is prepacked for the job, and what was taken from it. A flat list: each line says its case."""
    rows = list(
        db.scalars(select(PackedItem).where(PackedItem.job_id == job.id, PackedItem.state.in_((PREPACKED, TAKEN)))).all()
    )
    names = _names(db, rows)
    needed = set(
        db.scalars(
            select(JobRequirement.product_id).where(JobRequirement.job_id == job.id, JobRequirement.quantity_required > 0)
        ).all()
    )
    lines = []
    taken = []
    for row in rows:
        line = _line(names, row)
        if row.state == TAKEN:
            by = names.jobs.get(row.taken_by_job_id)
            taken.append({**line, "taken_by_job_id": row.taken_by_job_id, "taken_by_job_code": by.job_code if by else ""})
            continue
        device = names.devices.get(row.device_id)
        lines.append(
            {
                **line,
                "needed": line["is_case"] or row.product_id in needed,
                # Why it can't go out, when it can't.
                "problem": device.status if device is not None and device.status not in SCAN_OUT_STATUSES else None,
                "waiting_zone_id": row.waiting_zone_id,
                "waiting_place": names.zones.get(row.waiting_zone_id),
            }
        )
    lines.sort(key=_sort_key)
    taken.sort(key=_sort_key)
    return {
        "job_id": job.id,
        "job_code": job.job_code,
        "job_status": job.status,
        "lines": lines,
        "taken": taken,
        **progress(db, [job.id])[job.id],
    }


def _at_home(names: _Names, row: PackedItem) -> bool:
    device = names.devices.get(row.device_id)
    return device is not None and row.case_device_id is not None and device.case_device_id == row.case_device_id


def to_unpack(db: Session) -> list[dict]:
    """Everything that lies in a case and is held for no job, with where each thing goes.

    A line without a place is a sub-rental, or something that has no location.
    """
    rows = list(
        db.scalars(
            select(PackedItem)
            .outerjoin(Job, Job.id == PackedItem.job_id)
            .where(
                (PackedItem.state == UNLOADED)
                | ((PackedItem.state == PREPACKED) & (Job.id.is_(None) | Job.status.in_(CLOSED_JOB_STATUSES)))
            )
        ).all()
    )
    names = _names(db, rows)
    groups: dict[tuple, dict] = {}
    # A case that is a group of its own is no line too, unless it has to come out of another case.
    has_contents = {row.case_device_id for row in rows if not _at_home(names, row)}
    for row in rows:
        if row.case_device_id is None and row.device_id in has_contents:
            continue
        line = _line(names, row)
        device = names.devices.get(row.device_id)
        home = names.devices.get(device.case_device_id) if device is not None else None
        if _at_home(names, row):
            continue  # it lives there: nothing to do, and unpacking the rest clears it
        if home is not None:
            product = names.products.get(home.product_id)
            place, kind = f"{product.name if product else ''} {home.asset_tag}".strip(), "case"
        else:
            place = names.zones.get(device.location_zone_id if device is not None else row.from_zone_id)
            kind = "zone" if place else None
        job = names.jobs.get(row.job_id)
        case = names.devices.get(row.case_device_id)
        group = groups.setdefault(
            (row.case_device_id, row.job_id),
            {
                **_case_read(names, row.case_device_id),
                "case_place": names.zones.get(case.location_zone_id) if case is not None else None,
                "job_id": row.job_id,
                "job_code": job.job_code if job is not None else None,
                "reason": UNLOADED if row.state == UNLOADED else (job.status if job is not None else "deleted"),
                "lines": [],
            },
        )
        group["lines"].append(
            {
                "id": line["id"],
                "device_id": line["device_id"],
                "asset_tag": line["asset_tag"],
                "product_id": line["product_id"],
                "product_name": line["product_name"],
                "quantity": line["quantity"],
                "place": place,
                "place_kind": kind,
            }
        )
    for group in groups.values():
        group["lines"].sort(key=lambda row: (row["place"] is None, row["place"] or "", row["product_name"].lower(), row["id"]))
    return sorted(groups.values(), key=lambda g: ((g["case_name"] or "").lower(), g["case_tag"] or "", g["job_code"] or ""))


def home_of(db: Session, device: Device) -> str | None:
    """Where a device belongs: the case it normally is in, or its location."""
    if device.case_device_id is not None:
        case = db.get(Device, device.case_device_id)
        product = db.get(Product, case.product_id) if case is not None else None
        return f"{product.name if product else ''} {_device_label(case)}".strip() if case is not None else None
    zone = db.get(Zone, device.location_zone_id) if device.location_zone_id is not None else None
    return zone.path if zone is not None else None


def packed_in(db: Session, device_ids: Collection[int]) -> dict[int, str]:
    """For each device that lies in a case until it is unpacked, or for a job, that case's tag."""
    items = items_of(db, device_ids)
    case_ids = {item.case_device_id for item in items.values()} - {None}
    tags = dict(db.execute(select(Device.id, Device.asset_tag).where(Device.id.in_(case_ids))).all()) if case_ids else {}
    return {device_id: tags.get(item.case_device_id, "") for device_id, item in items.items()}


def held_devices(db: Session, device_ids: Collection[int]) -> set[int]:
    """Which devices are prepacked for a job that still runs."""
    return {device_id for device_id, item in items_of(db, device_ids).items() if holder(db, item) is not None}


def check_can_leave(db: Session, device: Device) -> None:
    """Refuse something that is packed for a job, for example on a transfer to another site."""
    item = item_of(db, device.id)
    if holder(db, item) is not None:
        raise _refusal(db, device, item)


def blocker(db: Session, job: Job, device: Device) -> ScanError | None:
    if device.current_job_id == job.id:
        label = _device_label(device)
        return ScanError(409, f"{label} is already loaded", "already_loaded", {"device": label, "job": job.job_code})
    return _job_out_blocker(db, device, device.current_job_id)


