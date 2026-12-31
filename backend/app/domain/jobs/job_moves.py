"""Gear that goes straight from one job to the next, without coming home in between.

A scan out names the job the gear comes from (``from_job``). On that job it then counts as returned,
and on the new one as picked, in one transaction and with one ``job_move`` in the stock movements.
A case takes along everything that was packed in it for the first job, and it all stays in the same
case, broken gear too. Something broken that is scanned on its own stays on the first job.

The caller commits.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.inventory import bulk_stock
from app.domain.inventory.inventory_rules import RESOLVED_DEFECT_STATUSES
from app.domain.inventory.models import DefectReport, Device, Product, StockMovement
from app.domain.inventory.movements import move_device_to_job
from app.domain.inventory.scan_errors import ScanError
from app.domain.jobs import case_packing, returns
from app.domain.jobs.models import Job, JobCaseItem, JobRequirement


def find_source(db: Session, code: str | None, job: Job) -> Job | None:
    """The job that gear for ``job`` comes from, when the scan names one."""
    code = (code or "").strip()
    if not code or code == job.job_code:
        return None
    source = db.scalar(select(Job).where(Job.job_code == code))
    if source is None:
        raise ScanError(404, "Job not found", "job_not_found")
    return source


def jobs_overlap(source: Job, job: Job) -> bool:
    """Whether the next job starts before the first one ends. The day they share is for moving the gear."""
    if None in (source.start_date, source.end_date, job.start_date, job.end_date):
        return False
    return source.end_date > job.start_date and source.start_date <= job.end_date


def broken_devices(db: Session, device_ids: Iterable[int]) -> set[int]:
    """Devices with a defect that nobody has solved."""
    ids = set(device_ids)
    if not ids:
        return set()
    return set(
        db.scalars(
            select(DefectReport.device_id).where(
                DefectReport.device_id.in_(ids), DefectReport.status.notin_(RESOLVED_DEFECT_STATUSES)
            )
        ).all()
    )


def case_contents(db: Session, source: Job, device: Device) -> list[Device]:
    """What is out on the job in the case, also in cases inside it. Nothing when it isn't a case."""
    if not case_packing.is_case(db, device):
        return []
    links = case_packing.case_links(db, source.id, returns.devices_for_job(db, source.id))
    inside = [
        device_id
        for device_id in links
        if device_id != device.id and case_packing.is_within(links, device_id, device.id)
    ]
    if not inside:
        return []
    return list(
        db.scalars(select(Device).where(Device.id.in_(inside), Device.current_job_id == source.id)).all()
    )


def _change_picked(db: Session, source: Job, job: Job, units: dict[int, int]) -> None:
    """The units (by product) are returned on the first job and picked on the next."""
    wanted = [(job_id, product_id) for job_id in {source.id, job.id} for product_id in units]
    # Always in the same order, so that two moves at once can't wait for each other.
    for job_id, product_id in sorted(wanted):
        line = db.scalar(
            select(JobRequirement)
            .where(JobRequirement.job_id == job_id, JobRequirement.product_id == product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if job_id == job.id:
            if line is None:
                line = JobRequirement(job_id=job.id, product_id=product_id, quantity_required=0, quantity_picked=0)
                db.add(line)
            line.quantity_picked = int(line.quantity_picked or 0) + units[product_id]
        elif line is not None:
            line.quantity_picked = max(int(line.quantity_picked or 0) - units[product_id], 0)
    db.flush()


def _is_hired(db: Session, product_ids: Iterable[int]) -> bool:
    return any(returns.is_subrental(db.get(Product, product_id)) for product_id in product_ids)


@dataclass
class DeviceMove:
    movements: dict[int, StockMovement] = field(default_factory=dict)
    # Units of products without devices that were in the case.
    unit_movements: list[StockMovement] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)
    # Gear that was hired in for the first job.
    hired: bool = False


def move_devices(
    db: Session,
    source: Job,
    job: Job,
    device: Device,
    contents: list[Device],
    open_case: Device | None,
    user_id: int | None,
) -> DeviceMove:
    """Move a device, or a case with ``contents``, to the next job. The caller has locked them."""
    result = DeviceMove(devices=[device, *contents])
    moving = {row.id for row in result.devices}
    old_links = case_packing.stored_links(db, source.id)
    units: dict[int, int] = defaultdict(int)

    for row in result.devices:
        result.movements[row.id] = move_device_to_job(db, row, job.id, user_id=user_id)
        units[row.product_id] += 1
    db.flush()

    # First the devices: units are packed in cases that must be on the job.
    def usual_case(row: Device) -> int | None:
        return old_links.get(row.id, row.case_device_id)

    if open_case is not None and open_case.id not in moving:
        parent_id = open_case.id
    else:
        parent = db.get(Device, usual_case(device)) if usual_case(device) is not None else None
        parent_id = parent.id if parent is not None and parent.current_job_id == job.id else None
    case_packing.place_device(db, job, device, parent_id, user_id)
    for row in contents:
        case_id = usual_case(row)
        case_packing.place_device(db, job, row, case_id if case_id in moving else device.id, user_id)
    _join_their_case(db, job, old_links, moving, user_id)

    cases = [row.id for row in result.devices if case_packing.is_case(db, row)]
    for product_id, case_units in _units_in_cases(db, source, cases).items():
        product = bulk_stock.lock_product(db, product_id)
        left = returns.product_outstanding(db, source.id, product_id)
        for case_id, quantity in case_units:
            # Some of what was packed in the case can be checked in by now.
            quantity = min(quantity, left)
            if quantity <= 0:
                continue
            left -= quantity
            result.unit_movements += bulk_stock.move_between_jobs(db, product, source, job, quantity, user_id=user_id)
            db.flush()
            units[product_id] += quantity
            case_packing.add_units(db, job.id, product_id, case_id, quantity, user_id)
    _empty_cases(db, source, cases)

    _change_picked(db, source, job, units)
    for row in result.devices:
        returns.device_returned(db, source.id, row.id, user_id)
    for product_id in {movement.product_id for movement in result.unit_movements}:
        returns.product_returned(db, source.id, product_id, user_id)
    result.hired = _is_hired(db, units)
    return result


def _join_their_case(
    db: Session, job: Job, old_links: case_packing.CaseLinks, moved: set[int], user_id: int | None
) -> None:
    """What was moved on its own, before its case: it is in its case after all, unless it was put in another."""
    earlier = [device_id for device_id, case_id in old_links.items() if case_id in moved and device_id not in moved]
    if not earlier:
        return
    links = case_packing.stored_links(db, job.id)
    for row in db.scalars(select(Device).where(Device.id.in_(earlier), Device.current_job_id == job.id)).all():
        if row.id in links and links[row.id] is None and not case_packing.is_within(links, old_links[row.id], row.id):
            case_packing.place_device(db, job, row, old_links[row.id], user_id)
            links[row.id] = old_links[row.id]


def _units_in_cases(db: Session, source: Job, case_ids: list[int]) -> dict[int, list[tuple[int, int]]]:
    """Units without devices in the cases on the job: product -> [(case, quantity)], products in id order."""
    if not case_ids:
        return {}
    rows = db.execute(
        select(JobCaseItem.product_id, JobCaseItem.case_device_id, JobCaseItem.quantity)
        .where(
            JobCaseItem.job_id == source.id,
            JobCaseItem.device_id.is_(None),
            JobCaseItem.case_device_id.in_(case_ids),
        )
        .order_by(JobCaseItem.product_id, JobCaseItem.id)
    ).all()
    result: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for product_id, case_id, quantity in rows:
        result[product_id].append((case_id, quantity))
    return dict(result)


def _empty_cases(db: Session, source: Job, case_ids: list[int]) -> None:
    """The units left the first job in these cases, so nothing is in them there any more."""
    if not case_ids:
        return
    for row in db.scalars(
        select(JobCaseItem).where(
            JobCaseItem.job_id == source.id,
            JobCaseItem.device_id.is_(None),
            JobCaseItem.case_device_id.in_(case_ids),
        )
    ).all():
        db.delete(row)
    db.flush()


def move_units(
    db: Session,
    source: Job,
    job: Job,
    product: Product,
    quantity: int,
    *,
    owner: int | None = None,
    user_id: int | None = None,
) -> list[StockMovement]:
    """Move counted or sub-rented units to the next job. The caller has locked the product."""
    movements = bulk_stock.move_between_jobs(db, product, source, job, quantity, owner=owner, user_id=user_id)
    db.flush()
    case_packing.trim_units(db, source.id, product.id, returns.product_outstanding(db, source.id, product.id))
    _change_picked(db, source, job, {product.id: quantity})
    returns.product_returned(db, source.id, product.id, user_id)
    return movements


# --- What the two jobs show -------------------------------------------------------


@dataclass
class JobTrail:
    """Where a job's gear went straight on to, or came straight from."""

    # The job code, by device.
    devices: dict[int, str] = field(default_factory=dict)
    # Units without devices, by product: [{"job_code", "quantity"}].
    units: dict[int, list[dict]] = field(default_factory=dict)


def _codes(db: Session, job_ids: Iterable[int | None]) -> dict[int, str]:
    ids = {job_id for job_id in job_ids if job_id is not None}
    return dict(db.execute(select(Job.id, Job.job_code).where(Job.id.in_(ids))).all()) if ids else {}


def _units_moved(db: Session, this_job, other_job, job_id: int) -> list[tuple[int, int, int]]:
    return [
        (product_id, other_id, int(quantity))
        for product_id, other_id, quantity in db.execute(
            select(StockMovement.product_id, other_job, func.sum(StockMovement.quantity))
            .where(
                StockMovement.reason == "job_move",
                StockMovement.device_id.is_(None),
                StockMovement.product_id.is_not(None),
                this_job == job_id,
                other_job.is_not(None),
            )
            .group_by(StockMovement.product_id, other_job)
            .order_by(StockMovement.product_id, other_job)
        ).all()
    ]


def moved_on(db: Session, job_id: int) -> JobTrail:
    """What of the job's gear went straight on to other jobs."""
    last: dict[int, int | None] = {}
    for device_id, reason, from_job_id, to_job_id in db.execute(
        select(StockMovement.device_id, StockMovement.reason, StockMovement.from_job_id, StockMovement.to_job_id)
        .where(
            StockMovement.device_id.is_not(None),
            or_(StockMovement.from_job_id == job_id, StockMovement.to_job_id == job_id),
        )
        .order_by(StockMovement.created_at, StockMovement.id)
    ).all():
        last[device_id] = to_job_id if reason == "job_move" and from_job_id == job_id else None
    units = _units_moved(db, StockMovement.from_job_id, StockMovement.to_job_id, job_id)
    codes = _codes(db, [*last.values(), *(other_id for _product, other_id, _quantity in units)])
    trail = JobTrail(devices={device_id: codes[to_id] for device_id, to_id in last.items() if to_id in codes})
    for product_id, other_id, quantity in units:
        trail.units.setdefault(product_id, []).append({"job_code": codes[other_id], "quantity": quantity})
    return trail


def came_from(db: Session, job_id: int) -> dict[int, list[dict]]:
    """Gear out on the job that came straight from other jobs, by product: [{"job_code", "quantity"}]."""
    last: dict[int, tuple[int, int | None]] = {}
    for device_id, product_id, from_job_id in db.execute(
        select(Device.id, Device.product_id, StockMovement.from_job_id)
        .join(Device, Device.id == StockMovement.device_id)
        .where(StockMovement.to_job_id == job_id, Device.current_job_id == job_id)
        .order_by(StockMovement.created_at, StockMovement.id)
    ).all():
        last[device_id] = (product_id, from_job_id)
    totals: dict[tuple[int, int], int] = defaultdict(int)
    for product_id, from_job_id in last.values():
        if from_job_id is not None:
            totals[(product_id, from_job_id)] += 1
    units = _units_moved(db, StockMovement.to_job_id, StockMovement.from_job_id, job_id)
    if units:
        out = {
            product_id: returns.outstanding_quantity(balance)
            for product_id, balance in returns.product_balances(db, job_id).items()
        }
        for product_id, from_job_id, quantity in units:
            # Some can have left the job again.
            quantity = min(quantity, out.get(product_id, 0))
            if quantity > 0:
                out[product_id] -= quantity
                totals[(product_id, from_job_id)] += quantity
    codes = _codes(db, [from_job_id for _product, from_job_id in totals])
    result: dict[int, list[dict]] = defaultdict(list)
    for (product_id, from_job_id), quantity in sorted(totals.items()):
        if from_job_id in codes:
            result[product_id].append({"job_code": codes[from_job_id], "quantity": quantity})
    return dict(result)
