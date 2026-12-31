"""In which vehicle a job's gear is, on the way out and on the way home.

A row is for one thing that was scanned into a vehicle, or a number of units. What is in a case goes
where the outermost case goes, so its own row, if it has one, doesn't count as long as it is in there.

It needs no route: any vehicle can be loaded, or none. On the way home the gear stays out on the job.
A load then says only that it is no longer left at the venue.

The caller commits.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.inventory import bulk_stock
from app.domain.inventory.models import Device, Product
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.scan_support import _device_label
from app.domain.jobs import case_packing, returns
from app.domain.jobs.models import Job, JobCaseItem, JobVehicleLoad
from app.domain.route_planner.models import Vehicle

OUT = "out"
HOME = "home"


def find_vehicle(db: Session, vehicle_id: int | None) -> Vehicle | None:
    """The vehicle a client is loading. One that was deleted since is no reason to refuse the scan."""
    return db.get(Vehicle, vehicle_id) if vehicle_id is not None else None


def _device_row(db: Session, job_id: int, direction: str, device_id: int) -> JobVehicleLoad | None:
    return db.scalar(
        select(JobVehicleLoad).where(
            JobVehicleLoad.job_id == job_id, JobVehicleLoad.direction == direction, JobVehicleLoad.device_id == device_id
        )
    )


def outermost(db: Session, job: Job, device: Device) -> Device:
    """The case that holds the device on this job and is in no case itself, or the device."""
    devices = list(db.scalars(select(Device).where(Device.current_job_id == job.id)).all())
    links = case_packing.case_links(db, job.id, devices)
    here = {row.id: row for row in devices}
    current, seen = device.id, {device.id}
    while (parent := links.get(current)) in here and parent not in seen:
        seen.add(parent)
        current = parent
    return here.get(current, device)


def load_device(
    db: Session, job: Job, device: Device, vehicle: Vehicle | None, direction: str, user_id: int | None
) -> bool:
    """Put the device's outermost case, or the device, in the vehicle. False when it was there already."""
    root = outermost(db, job, device)
    row = _device_row(db, job.id, direction, root.id)
    vehicle_id = vehicle.id if vehicle is not None else None
    if row is not None and row.vehicle_id == vehicle_id:
        return False
    if row is None:
        row = JobVehicleLoad(job_id=job.id, direction=direction, device_id=root.id, product_id=root.product_id, quantity=1)
        db.add(row)
    row.vehicle_id = vehicle_id
    row.loaded_by_user_id = user_id
    db.flush()
    return True


def load_units(
    db: Session, job: Job, product_id: int, quantity: int, vehicle: Vehicle | None, direction: str, user_id: int | None
) -> None:
    """Put loose units in the vehicle. The caller has locked the product."""
    vehicle_id = vehicle.id if vehicle is not None else None
    row = db.scalar(
        select(JobVehicleLoad).where(
            JobVehicleLoad.job_id == job.id,
            JobVehicleLoad.direction == direction,
            JobVehicleLoad.device_id.is_(None),
            JobVehicleLoad.product_id == product_id,
            JobVehicleLoad.vehicle_id.is_not_distinct_from(vehicle_id),
        )
    )
    if row is None:
        db.add(
            JobVehicleLoad(
                job_id=job.id, direction=direction, vehicle_id=vehicle_id, product_id=product_id,
                quantity=quantity, loaded_by_user_id=user_id,
            )
        )
    else:
        row.quantity += quantity
        row.loaded_by_user_id = user_id
    db.flush()


def forget(db: Session, job_id: int, device_ids: Collection[int]) -> None:
    """Devices leave the warehouse again, or this job: where they were loaded before says nothing now."""
    if device_ids:
        db.execute(
            delete(JobVehicleLoad).where(JobVehicleLoad.job_id == job_id, JobVehicleLoad.device_id.in_(device_ids))
        )


def _loose_out(db: Session, job: Job) -> dict[int, int]:
    """Units out on the job that are in no case, for each product."""
    out = {
        product_id: returns.outstanding_quantity(balance) for product_id, balance in returns.product_balances(db, job.id).items()
    }
    for product_id, units in db.execute(
        select(JobCaseItem.product_id, JobCaseItem.quantity).where(
            JobCaseItem.job_id == job.id, JobCaseItem.device_id.is_(None), JobCaseItem.case_device_id.is_not(None)
        )
    ).all():
        out[product_id] = out.get(product_id, 0) - units
    return {product_id: units for product_id, units in out.items() if units > 0}


def units_left_at_venue(db: Session, job: Job, product_id: int) -> int:
    """Loose units that are out on the job and in no vehicle on the way home."""
    loaded = db.scalars(
        select(JobVehicleLoad.quantity).where(
            JobVehicleLoad.job_id == job.id,
            JobVehicleLoad.direction == HOME,
            JobVehicleLoad.device_id.is_(None),
            JobVehicleLoad.product_id == product_id,
        )
    ).all()
    return max(_loose_out(db, job).get(product_id, 0) - sum(loaded), 0)


def is_loaded_home(db: Session, job: Job, device: Device) -> bool:
    return _device_row(db, job.id, HOME, outermost(db, job, device).id) is not None


def undo(db: Session, job: Job, direction: str, device_id: int | None, product_id: int | None) -> None:
    """Take something out of its vehicle again."""
    query = delete(JobVehicleLoad).where(JobVehicleLoad.job_id == job.id, JobVehicleLoad.direction == direction)
    if device_id is not None:
        db.execute(query.where(JobVehicleLoad.device_id == device_id))
    else:
        db.execute(query.where(JobVehicleLoad.device_id.is_(None), JobVehicleLoad.product_id == product_id))


def set_vehicle(
    db: Session, job: Job, direction: str, device_id: int | None, product_id: int | None, vehicle_id: int | None, user_id: int | None
) -> None:
    """Say afterwards in which vehicle something is, for all of the product's loose units at once."""
    vehicle = find_vehicle(db, vehicle_id)
    if vehicle_id is not None and vehicle is None:
        raise ScanError(404, "Vehicle not found", "vehicle_not_found")
    if device_id is not None:
        device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
        if device is None or device.current_job_id != job.id:
            label = _device_label(device) if device is not None else f"#{device_id}"
            raise ScanError(
                409, f"{label} is not out on job {job.job_code}", "device_not_on_job", {"device": label, "job": job.job_code}
            )
        load_device(db, job, device, vehicle, direction, user_id)
        return
    if bulk_stock.lock_product(db, product_id) is None:
        raise ScanError(404, "Product not found", "device_not_found")
    units = _loose_out(db, job).get(product_id, 0)
    undo(db, job, direction, None, product_id)
    if units:
        load_units(db, job, product_id, units, vehicle, direction, user_id)


# --- Reading ----------------------------------------------------------------------


def _volume_m3(product: Product) -> Decimal:
    if not (product.height_cm and product.width_cm and product.depth_cm):
        return Decimal(0)
    return Decimal(product.height_cm) * Decimal(product.width_cm) * Decimal(product.depth_cm) / Decimal(1000000)


def _spread(units: int, rows: Iterable[JobVehicleLoad]) -> list[dict]:
    """Which of the units that are still out are in which vehicle. The newest loads count first."""
    spread = []
    for row in sorted(rows, key=lambda row: row.id, reverse=True):
        part = min(units, row.quantity)
        if part > 0:
            spread.append({"vehicle_id": row.vehicle_id, "quantity": part})
            units -= part
    return spread


def job_loads(db: Session, job: Job) -> dict:
    """Everything out on the job that is in no other case, with its vehicles, weight and volume.

    A case weighs what it and everything in it weighs, and takes the room of its outside.
    """
    devices = {row.id: row for row in db.scalars(select(Device).where(Device.current_job_id == job.id)).all()}
    links = case_packing.case_links(db, job.id, list(devices.values()))
    loose = _loose_out(db, job)
    in_cases = db.execute(
        select(JobCaseItem.case_device_id, JobCaseItem.product_id, JobCaseItem.quantity).where(
            JobCaseItem.job_id == job.id, JobCaseItem.device_id.is_(None), JobCaseItem.case_device_id.in_(devices)
        )
    ).all() if devices else []
    product_ids = {row.product_id for row in devices.values()} | set(loose) | {row[1] for row in in_cases}
    products = (
        {row.id: row for row in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()} if product_ids else {}
    )

    def root_of(device_id: int) -> int:
        seen = {device_id}
        while (parent := links.get(device_id)) in devices and parent not in seen:
            seen.add(parent)
            device_id = parent
        return device_id

    contents: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for device in devices.values():
        root = root_of(device.id)
        if root != device.id:
            contents[root].append((device.product_id, 1))
    for case_id, product_id, quantity in in_cases:
        contents[root_of(case_id)].append((product_id, quantity))

    by_device: dict[tuple[str, int], JobVehicleLoad] = {}
    by_product: dict[tuple[str, int], list[JobVehicleLoad]] = defaultdict(list)
    for row in db.scalars(select(JobVehicleLoad).where(JobVehicleLoad.job_id == job.id)).all():
        if row.device_id is not None:
            by_device[(row.direction, row.device_id)] = row
        else:
            by_product[(row.direction, row.product_id)].append(row)

    def entry(product: Product, quantity: int, inside: list[tuple[int, int]], **fields) -> dict:
        parts = [(product.id, quantity), *inside]
        missing = {products[pid].name for pid, _units in parts if not products[pid].weight_kg}
        volume = _volume_m3(product)
        if not volume:
            missing.add(product.name)
        return {
            "product_id": product.id,
            "product_name": product.name,
            "quantity": quantity,
            "is_case": product.product_type == "case",
            "contents": sum(units for _pid, units in inside),
            "weight_kg": sum((Decimal(products[pid].weight_kg or 0) * units for pid, units in parts), Decimal(0)),
            "volume_m3": volume * quantity,
            "unmeasured": sorted(missing),
            **fields,
        }

    entries = []
    for device in devices.values():
        if root_of(device.id) != device.id:
            continue
        rows = {direction: by_device.get((direction, device.id)) for direction in (OUT, HOME)}
        entries.append(
            entry(
                products[device.product_id], 1, contents[device.id], device_id=device.id, asset_tag=device.asset_tag,
                **{direction: _spread(1, [row] if row else []) for direction, row in rows.items()},
            )
        )
    for product_id, units in loose.items():
        if product_id in products:
            entries.append(
                entry(
                    products[product_id], units, [], device_id=None, asset_tag=None,
                    **{direction: _spread(units, by_product[(direction, product_id)]) for direction in (OUT, HOME)},
                )
            )
    entries.sort(key=lambda row: (not row["is_case"], row["product_name"].lower(), row["asset_tag"] or ""))
    return {
        "job_id": job.id,
        "entries": entries,
        "left_at_venue": sum(row["quantity"] - sum(part["quantity"] for part in row[HOME]) for row in entries),
        "anything_loaded_home": any(row[HOME] for row in entries),
    }


def vehicle_totals(views: Iterable[dict], direction: str = OUT) -> dict[int | None, dict]:
    """Weight and volume in each vehicle, for the loads of one or more jobs. None is no vehicle."""
    totals: dict[int | None, dict] = {}
    for view in views:
        for row in view["entries"]:
            per_unit = Decimal(1) / row["quantity"]
            parts = [(part["vehicle_id"], part["quantity"]) for part in row[direction]]
            rest = row["quantity"] - sum(units for _vehicle, units in parts)
            if rest and direction == OUT:
                parts.append((None, rest))
            for vehicle_id, units in parts:
                total = totals.setdefault(
                    vehicle_id, {"units": 0, "weight_kg": Decimal(0), "volume_m3": Decimal(0), "unmeasured": set()}
                )
                total["units"] += units + (row["contents"] if row["device_id"] is not None else 0)
                total["weight_kg"] += row["weight_kg"] * per_unit * units
                total["volume_m3"] += row["volume_m3"] * per_unit * units
                total["unmeasured"] |= set(row["unmeasured"])
    return totals
