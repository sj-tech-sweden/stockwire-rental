"""What is in which case on a job.

While packing, a client can have a case open. Every scan out it sends then names that case
(``into_case``), and what is scanned goes in it, other cases included. The client keeps track of
which case is open, so two people can each pack their own case, and scans taken offline still end
up in the right one.

The result is stored for the job alone (``JobCaseItem``). What a case normally holds
(``Device.case_device_id``) stays as it is: it decides what comes along when the case itself is
scanned, and is where a device on the job is taken to be when it has no row, which is so for what
went out before this existed.

The caller commits.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.models import Device, Product
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.scan_lookup import AmbiguousScanCodeError, _find_device_by_scan_code
from app.domain.jobs import returns
from app.domain.jobs.models import Job, JobCaseItem

# In which case each device is; None is loose.
CaseLinks = dict[int, int | None]


def is_case(db: Session, device: Device) -> bool:
    product = db.get(Product, device.product_id)
    return product is not None and product.product_type == "case"


def find_open_case(db: Session, code: str | None) -> Device | None:
    """The case a client has open, or None when the code isn't one.

    That is no reason to refuse the scan: it can have been taken offline, where nothing could
    check the case, and the gear did go out.
    """
    try:
        device = _find_device_by_scan_code(db, code or "")
    except AmbiguousScanCodeError:
        return None
    return device if device is not None and is_case(db, device) else None


def stored_links(db: Session, job_id: int) -> CaseLinks:
    rows = db.execute(
        select(JobCaseItem.device_id, JobCaseItem.case_device_id).where(
            JobCaseItem.job_id == job_id, JobCaseItem.device_id.is_not(None)
        )
    ).all()
    return {int(device_id): case_id for device_id, case_id in rows}


def case_links(db: Session, job_id: int, devices: list[Device]) -> CaseLinks:
    """In which case each of the job's devices is."""
    stored = stored_links(db, job_id)
    return {device.id: stored.get(device.id, device.case_device_id) for device in devices}


def is_within(links: CaseLinks, case_id: int | None, device_id: int) -> bool:
    """Whether the case is the device, or is inside it."""
    seen: set[int] = set()
    while case_id is not None and case_id not in seen:
        if case_id == device_id:
            return True
        seen.add(case_id)
        case_id = links.get(case_id)
    return False


def _refuse_loop(db: Session, job: Job, case: Device, device: Device) -> None:
    if is_within(case_links(db, job.id, returns.devices_for_job(db, job.id)), case.id, device.id):
        raise ScanError(400, "A case cannot be packed in a case inside it", "move_into_itself")


def place_device(db: Session, job: Job, device: Device, case_id: int | None, user_id: int | None) -> None:
    row = db.scalar(select(JobCaseItem).where(JobCaseItem.job_id == job.id, JobCaseItem.device_id == device.id))
    if row is None:
        db.add(
            JobCaseItem(
                job_id=job.id,
                device_id=device.id,
                product_id=device.product_id,
                case_device_id=case_id,
                packed_by_user_id=user_id,
            )
        )
    elif row.case_device_id != case_id:
        row.case_device_id = case_id
        row.packed_by_user_id = user_id
    db.flush()


def move_to_case(db: Session, job: Job, device: Device, case: Device | None, user_id: int | None) -> None:
    """Put a device that is out on the job in another case, or make it loose."""
    if case is not None:
        _refuse_loop(db, job, case, device)
    place_device(db, job, device, case.id if case is not None else None, user_id)


def place_scanned_out(
    db: Session,
    job: Job,
    device: Device,
    contents: list[Device],
    left_out: list[Device],
    case: Device | None,
    user_id: int | None,
) -> None:
    """Store where everything is that one scan sent out.

    ``contents`` went out with the scanned ``device``, a case. ``left_out`` is what the case
    normally holds that didn't go out with it, for example because it was scanned before.
    """
    with_scan = {device.id, *(row.id for row in contents)}
    if case is not None and case.id != device.id:
        parent_id = case.id
    else:
        usual = db.get(Device, device.case_device_id) if device.case_device_id is not None else None
        # Scanned by itself, it goes in its usual case only if that is on the job too.
        parent_id = usual.id if usual is not None and usual.current_job_id == job.id else None
    # Before the contents: the case that is open can be one that this case normally holds.
    place_device(db, job, device, parent_id, user_id)
    for row in contents:
        place_device(db, job, row, row.case_device_id if row.case_device_id in with_scan else device.id, user_id)

    stored = stored_links(db, job.id)
    for row in left_out:
        # Scanned before its case, and not put in another one: it is in its usual case after all.
        if (
            row.current_job_id == job.id
            and stored.get(row.id) is None
            and row.case_device_id in with_scan
            and not is_within(stored, row.case_device_id, row.id)
        ):
            place_device(db, job, row, row.case_device_id, user_id)
            stored[row.id] = row.case_device_id


def add_units(db: Session, job_id: int, product_id: int, case_id: int, quantity: int, user_id: int | None) -> None:
    """Put units of a product without devices in a case. The caller has locked the product."""
    row = _units_row(db, job_id, product_id, case_id)
    if row is None:
        db.add(
            JobCaseItem(
                job_id=job_id, product_id=product_id, case_device_id=case_id, quantity=quantity, packed_by_user_id=user_id
            )
        )
    else:
        row.quantity += quantity
        row.packed_by_user_id = user_id
    db.flush()


def _units_row(db: Session, job_id: int, product_id: int, case_id: int) -> JobCaseItem | None:
    return db.scalar(
        select(JobCaseItem).where(
            JobCaseItem.job_id == job_id,
            JobCaseItem.product_id == product_id,
            JobCaseItem.case_device_id == case_id,
            JobCaseItem.device_id.is_(None),
        )
    )


def _unit_rows(db: Session, job_id: int) -> list[JobCaseItem]:
    return list(
        db.scalars(
            select(JobCaseItem)
            .where(
                JobCaseItem.job_id == job_id,
                JobCaseItem.device_id.is_(None),
                JobCaseItem.case_device_id.is_not(None),
            )
            .order_by(JobCaseItem.id)
        ).all()
    )


def _units_out(db: Session, job_id: int) -> dict[int, int]:
    return {
        product_id: returns.outstanding_quantity(balance)
        for product_id, balance in returns.product_balances(db, job_id).items()
    }


def _loose_units(out: dict[int, int], in_cases: list[JobCaseItem]) -> dict[int, int]:
    """Units still out on the job that are in no case, for each product."""
    loose = dict(out)
    for row in in_cases:
        loose[row.product_id] = loose.get(row.product_id, 0) - row.quantity
    return {product_id: units for product_id, units in loose.items() if units > 0}


def trim_units(db: Session, job_id: int, product_id: int, out: int) -> None:
    """Units left the job without saying from which case: at most ``out`` can still be in its cases.

    Loose units are taken to leave first, then those in the case packed last."""
    rows = [row for row in _unit_rows(db, job_id) if row.product_id == product_id]
    too_many = sum(row.quantity for row in rows) - out
    for row in reversed(rows):
        if too_many <= 0:
            break
        gone = min(row.quantity, too_many)
        too_many -= gone
        if gone == row.quantity:
            db.delete(row)
        else:
            row.quantity -= gone
    db.flush()


def move_units(
    db: Session,
    job: Job,
    product_id: int,
    quantity: int | None,
    from_case_id: int | None,
    to_case: Device | None,
    user_id: int | None,
) -> None:
    """Move units between two cases of the job, or in or out of one. The caller has locked the product."""
    row = None
    if from_case_id is not None:
        row = _units_row(db, job.id, product_id, from_case_id)
        available = row.quantity if row is not None else 0
    else:
        available = _loose_units(_units_out(db, job.id), _unit_rows(db, job.id)).get(product_id, 0)
    quantity = quantity if quantity is not None else available
    if not 0 < quantity <= available:
        raise ScanError(409, f"Only {available} can be moved from here", "case_units_too_many", {"count": available})
    if (to_case.id if to_case is not None else None) == from_case_id:
        return
    if row is not None:
        if row.quantity == quantity:
            db.delete(row)
        else:
            row.quantity -= quantity
        db.flush()
    if to_case is not None:
        add_units(db, job.id, product_id, to_case.id, quantity, user_id)


def job_cases_view(db: Session, job: Job) -> dict:
    """Everything that went out on the job, by the case it is in."""
    from app.domain.jobs.job_moves import moved_on

    devices = {device.id: device for device in returns.devices_for_job(db, job.id)}
    links = case_links(db, job.id, list(devices.values()))
    unit_rows = _unit_rows(db, job.id)
    states = returns.device_states(db, job.id, list(devices.values()))
    moved_to = moved_on(db, job.id).devices

    extra_ids = {case_id for case_id in links.values() if case_id is not None} | {row.case_device_id for row in unit_rows}
    extra_ids -= set(devices)
    others = (
        {device.id: device for device in db.scalars(select(Device).where(Device.id.in_(extra_ids))).all()}
        if extra_ids
        else {}
    )
    units_out = _units_out(db, job.id)
    loose_units = _loose_units(units_out, unit_rows)
    product_ids = {device.product_id for device in (*devices.values(), *others.values())}
    product_ids |= {row.product_id for row in unit_rows} | set(loose_units)
    products = (
        {product.id: product for product in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()}
        if product_ids
        else {}
    )

    def name(product_id: int) -> str:
        product = products.get(product_id)
        return product.name if product is not None else ""

    def holds_things(device: Device) -> bool:
        product = products.get(device.product_id)
        return product is not None and product.product_type == "case"

    cases: dict[int, dict] = {}
    for device in (*devices.values(), *others.values()):
        # A case that nothing is known to be out from (a normal place of something scanned out
        # by itself before cases were stored for jobs) is still where that thing belongs.
        if device.id not in others and not holds_things(device):
            continue
        parent_id = links.get(device.id)
        cases[device.id] = {
            "case_device_id": device.id,
            "asset_tag": device.asset_tag,
            "product_name": name(device.product_id),
            # Two people packing at once could put two cases in each other: neither is then inside.
            "parent_case_device_id": None if _in_loop(links, device.id) else parent_id,
            "state": states.get(device.id, "not_out"),
            "moved_to_job_code": moved_to.get(device.id),
            "lines": [],
        }

    loose: list[dict] = []

    def lines_of(case_id: int | None) -> list[dict]:
        return cases[case_id]["lines"] if case_id in cases else loose

    for device in devices.values():
        parent_id = cases[device.id]["parent_case_device_id"] if device.id in cases else links[device.id]
        lines_of(parent_id).append(
            {
                "device_id": device.id,
                "asset_tag": device.asset_tag,
                "product_id": device.product_id,
                "product_name": name(device.product_id),
                "quantity": 1,
                "is_case": device.id in cases,
                "state": states[device.id],
                "moved_to_job_code": moved_to.get(device.id),
            }
        )
    for product_id, quantity, case_id in (
        *((row.product_id, row.quantity, row.case_device_id) for row in unit_rows),
        *((product_id, quantity, None) for product_id, quantity in loose_units.items()),
    ):
        lines_of(case_id).append(
            {
                "product_id": product_id,
                "product_name": name(product_id),
                "quantity": quantity,
                "state": "out" if units_out.get(product_id) else "returned",
            }
        )

    for lines in (loose, *(case["lines"] for case in cases.values())):
        lines.sort(key=lambda line: (not line.get("is_case"), line["product_name"].lower(), line.get("asset_tag") or ""))
    return {
        "job_id": job.id,
        "cases": sorted(cases.values(), key=lambda case: (case["product_name"].lower(), case["asset_tag"])),
        "loose": loose,
    }


def _in_loop(links: CaseLinks, device_id: int) -> bool:
    return is_within(links, links.get(device_id), device_id)


def packed_elsewhere(db: Session, case: Device, contents: list[Device]) -> set[int]:
    """What the case normally holds, but which is somewhere else on the job the case is out on.

    A scan of the case back in must leave that out.
    """
    if case.current_job_id is None:
        return set()
    stored = stored_links(db, case.current_job_id)
    links = {device.id: stored.get(device.id, device.case_device_id) for device in contents}
    return {
        device.id
        for device in contents
        if device.current_job_id == case.current_job_id and not is_within(links, device.id, case.id)
    }
