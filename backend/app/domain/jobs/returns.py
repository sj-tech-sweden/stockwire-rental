"""Return check-in: what came back from a job, and what to do about what didn't.

A job's check-in compares everything that went out on it with what came back,
from the stock movements ledger. Each line can get an exception:

* ``missing``: it did not come back. A device becomes ``missing``; bulk and
  sub-rental units are written off the job. It stays on the follow-up list
  until it is found (a device by scanning it in, units with "found" on the
  follow-up) or written off for good.
* ``damaged``: a device came back with a defect. It is scanned in if it is still
  out, and a defect report moves it to maintenance.
* ``consumed``: units of a consumable were used up on the job.
* ``partner_return``: sub-rented units went straight from the job back to the
  supplier, so they never return to the warehouse.
* ``return_later``: the job was closed while it was still out. It stays out on
  the job and on the follow-up list until it is scanned in.

A job cannot be completed or cancelled with gear still out unless each item is
marked missing or expected later (see :func:`settle_before_close`), so nothing is left in
limbo. All changes go through the inventory movement helpers; the caller commits.
"""

from __future__ import annotations

from collections import defaultdict
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.inventory import bulk_stock, stock_owners
from app.domain.inventory.device_status import DeviceStatus, transition_device
from app.domain.inventory.models import DefectReport, Device, Product, StockMovement
from app.domain.inventory.movements import record_movement, scan_device_in
from app.domain.inventory.scan_errors import ScanError
from app.domain.finance.models import FinancialTransaction
from app.domain.jobs.models import FOLLOW_UP_KINDS, Job, JobRequirement, ReturnException
from app.domain.settings.models import AppSetting

logger = logging.getLogger(__name__)

CLOSED_JOB_STATUSES = frozenset({"completed", "cancelled"})
CLOSE_CHOICES = frozenset({"mark_missing", "return_later"})

# Product-level movements that change what is out on a job.
_PRODUCT_JOB_REASONS = ("scan_out", "scan_in", "consume", "write_off", "return_supplier")


def _now() -> datetime:
    return datetime.now(UTC)


def is_subrental(product: Product | None) -> bool:
    return product is not None and (bool(product.is_rental_product) or product.product_type == "rental")


def _device_label(device: Device) -> str:
    return device.asset_tag or device.serial_number or f"Device #{device.id}"


def _reduce_picked(db: Session, job_id: int, product_id: int | None, quantity: int) -> None:
    """Lower the job's picked count: these units are no longer out on it."""
    if product_id is None or quantity <= 0:
        return
    req = db.scalar(
        select(JobRequirement)
        .where(JobRequirement.job_id == job_id, JobRequirement.product_id == product_id)
        .with_for_update()
    )
    if req is not None:
        req.quantity_picked = max(int(req.quantity_picked or 0) - int(quantity), 0)


def _open_rows(db: Session, job_id: int | None = None, kinds=FOLLOW_UP_KINDS) -> list[ReturnException]:
    query = select(ReturnException).where(ReturnException.resolved_at.is_(None), ReturnException.kind.in_(kinds))
    if job_id is not None:
        query = query.where(ReturnException.job_id == job_id)
    return list(db.scalars(query.order_by(ReturnException.id)).all())


def _resolve(row: ReturnException, resolution: str, user_id: int | None) -> None:
    row.resolved_at = _now()
    row.resolution = resolution
    row.resolved_by_user_id = user_id


def _record(
    db: Session,
    job: Job,
    kind: str,
    *,
    device: Device | None = None,
    product_id: int | None = None,
    owner_crew_id: int | None = None,
    quantity: int = 1,
    notes: str | None = None,
    defect_report_id: int | None = None,
    user_id: int | None = None,
) -> ReturnException:
    row = ReturnException(
        job_id=job.id,
        device_id=device.id if device is not None else None,
        product_id=product_id if product_id is not None else (device.product_id if device is not None else None),
        owner_crew_id=owner_crew_id,
        quantity=quantity,
        kind=kind,
        notes=(notes or "").strip() or None,
        defect_report_id=defect_report_id,
        created_by_user_id=user_id,
        created_at=_now(),
    )
    if kind not in FOLLOW_UP_KINDS:
        row.resolved_at = row.created_at
        row.resolved_by_user_id = user_id
    db.add(row)
    # The session does not autoflush: later queries in the same request must see it.
    db.flush()
    return row


# --- What went out and what came back ------------------------------------------


def _device_ids_for_job(db: Session, job_id: int) -> list[int]:
    out_ids = db.scalars(
        select(StockMovement.device_id)
        .where(
            StockMovement.to_job_id == job_id,
            StockMovement.reason.in_(("scan_out", "job_move")),
            StockMovement.device_id.is_not(None),
        )
        .distinct()
    ).all()
    current_ids = db.scalars(select(Device.id).where(Device.current_job_id == job_id)).all()
    exception_ids = db.scalars(
        select(ReturnException.device_id)
        .where(ReturnException.job_id == job_id, ReturnException.device_id.is_not(None))
        .distinct()
    ).all()
    return sorted({int(i) for i in (*out_ids, *current_ids, *exception_ids)})


def devices_for_job(db: Session, job_id: int) -> list[Device]:
    """Every device that went out on the job, also the ones that are back."""
    device_ids = _device_ids_for_job(db, job_id)
    return list(db.scalars(select(Device).where(Device.id.in_(device_ids))).all()) if device_ids else []


def product_balances(db: Session, job_id: int) -> dict[int, dict[str, int]]:
    """Units of each product without device rows (bulk or sub-rental) that went
    out on the job, and where they went: back in, used, missing or to the partner.
    Units that went straight on to another job count as back in."""
    ledger = bulk_stock.job_ledger()
    rows = db.execute(
        select(ledger.c.product_id, ledger.c.reason, func.coalesce(func.sum(ledger.c.quantity), 0))
        .where(ledger.c.reason.in_(_PRODUCT_JOB_REASONS), ledger.c.job_id == job_id)
        .group_by(ledger.c.product_id, ledger.c.reason)
    ).all()
    balances: dict[int, dict[str, int]] = defaultdict(
        lambda: {"scan_out": 0, "scan_in": 0, "consume": 0, "write_off": 0, "return_supplier": 0}
    )
    for product_id, reason, quantity in rows:
        balances[int(product_id)][reason] += int(quantity)
    return dict(balances)


def _outstanding_quantity(balance: dict[str, int]) -> int:
    taken_off = balance["scan_in"] + balance["consume"] + balance["write_off"] + balance["return_supplier"]
    return max(balance["scan_out"] - taken_off, 0)


outstanding_quantity = _outstanding_quantity


def product_outstanding(db: Session, job_id: int, product_id: int) -> int:
    balance = product_balances(db, job_id).get(product_id)
    return _outstanding_quantity(balance) if balance else 0


def _device_state(device: Device, job_id: int, lost_devices: set[int]) -> str:
    if device.id in lost_devices:
        return "missing"
    if device.current_job_id == job_id:
        return "out"
    return "returned"


def _lost_device_ids(rows: list[ReturnException]) -> set[int]:
    """Missing from the job and not found again (still open, or written off)."""
    return {
        row.device_id
        for row in rows
        if row.kind == "missing" and row.device_id is not None and row.resolution != "found"
    }


def device_states(db: Session, job_id: int, devices: list[Device]) -> dict[int, str]:
    """``out``, ``returned`` or ``missing`` for each of the job's devices."""
    rows = list(db.scalars(select(ReturnException).where(ReturnException.job_id == job_id)).all())
    lost = _lost_device_ids(rows)
    return {device.id: _device_state(device, job_id, lost) for device in devices}


def check_in_view(db: Session, job: Job) -> dict:
    """Expected against returned for a job, grouped by case, with its exceptions."""
    open_rows = _open_rows(db, job.id)
    open_by_device = {row.device_id: row for row in open_rows if row.device_id is not None}
    later_by_product = {
        row.product_id: row for row in open_rows if row.device_id is None and row.kind == "return_later"
    }
    all_rows = list(
        db.scalars(select(ReturnException).where(ReturnException.job_id == job.id).order_by(ReturnException.id)).all()
    )
    damaged_devices = {row.device_id for row in all_rows if row.kind == "damaged" and row.device_id is not None}
    lost_devices = _lost_device_ids(all_rows)

    from app.domain.jobs.case_packing import case_links
    from app.domain.jobs.job_moves import moved_on

    moved = moved_on(db, job.id)
    devices = devices_for_job(db, job.id)
    links = case_links(db, job.id, devices)
    case_ids = {case_id for case_id in links.values() if case_id is not None}
    product_ids = {device.product_id for device in devices}
    balances = product_balances(db, job.id)
    product_ids |= set(balances)
    cases = {case.id: case for case in db.scalars(select(Device).where(Device.id.in_(case_ids))).all()} if case_ids else {}
    product_ids |= {case.product_id for case in cases.values()}
    products = (
        {product.id: product for product in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()}
        if product_ids
        else {}
    )

    groups: dict[int | None, dict] = {}
    expected = returned = 0
    for device in devices:
        state = _device_state(device, job.id, lost_devices)
        product = products.get(device.product_id)
        # A case is its own group: it holds the devices packed in it.
        is_case = product is not None and product.product_type == "case"
        group_key = device.id if is_case else links[device.id]
        if group_key not in groups:
            case_device = device if is_case else cases.get(group_key)
            case_product = products.get(case_device.product_id) if case_device is not None else None
            groups[group_key] = {
                "case_device_id": group_key,
                "label": (
                    f"{case_product.name if case_product else ''} {_device_label(case_device)}".strip()
                    if case_device is not None
                    else None
                ),
                "lines": [],
            }
        row = open_by_device.get(device.id)
        groups[group_key]["lines"].append(
            {
                "device_id": device.id,
                "product_id": device.product_id,
                "product_name": product.name if product else "",
                "label": _device_label(device),
                "state": state,
                "status": device.status,
                "damaged": device.id in damaged_devices,
                "expected_later": row is not None and row.kind == "return_later",
                "is_case": is_case,
                "moved_to_job_code": moved.devices.get(device.id) if state == "returned" else None,
            }
        )
        expected += 1
        if state == "returned":
            returned += 1

    for group in groups.values():
        group["lines"].sort(key=lambda line: (not line["is_case"], line["product_name"].lower(), line["label"]))
    ordered_groups = sorted(
        groups.values(), key=lambda group: (group["case_device_id"] is None, (group["label"] or "").lower())
    )

    with_owners = stock_owners.products_with_owners(db, balances)
    product_lines = []
    for product_id, balance in sorted(balances.items()):
        product = products.get(product_id)
        if product is None or balance["scan_out"] <= 0:
            continue
        outstanding = _outstanding_quantity(balance)
        kind = (
            "consumable"
            if bulk_stock.is_consumable(product)
            else "subrental"
            if is_subrental(product)
            else "bulk"
        )
        product_lines.append(
            {
                "product_id": product.id,
                "product_name": product.name,
                "sku": product.sku,
                "kind": kind,
                "out_quantity": balance["scan_out"],
                "returned_quantity": balance["scan_in"],
                "consumed_quantity": balance["consume"],
                "missing_quantity": balance["write_off"],
                "partner_returned_quantity": balance["return_supplier"],
                "outstanding_quantity": outstanding,
                "owners": bulk_stock.out_owner_reads(db, product, job.id) if product.id in with_owners else [],
                "expected_later": product.id in later_by_product,
                "moved_on": moved.units.get(product.id, []),
            }
        )
        expected += balance["scan_out"]
        returned += balance["scan_in"]
    product_lines.sort(key=lambda line: line["product_name"].lower())

    outstanding_devices = sum(1 for group in groups.values() for line in group["lines"] if line["state"] == "out")
    outstanding_units = outstanding_devices + sum(line["outstanding_quantity"] for line in product_lines)
    accounted = sum(1 for group in groups.values() for line in group["lines"] if line["state"] == "missing") + sum(
        line["consumed_quantity"] + line["missing_quantity"] + line["partner_returned_quantity"]
        for line in product_lines
    )
    return {
        "job_id": job.id,
        "job_code": job.job_code,
        "job_status": job.status,
        "expected_units": expected,
        "returned_units": returned,
        "accounted_units": accounted,
        "outstanding_units": outstanding_units,
        "groups": ordered_groups,
        "product_lines": product_lines,
        "exceptions": [exception_read(db, row, products=products) for row in all_rows],
    }


def exception_read(db: Session, row: ReturnException, *, products: dict | None = None, jobs: dict | None = None) -> dict:
    product = (products or {}).get(row.product_id) if row.product_id else None
    if product is None and row.product_id is not None:
        product = db.get(Product, row.product_id)
    device = db.get(Device, row.device_id) if row.device_id is not None else None
    # Units that are only expected later can be several owners'.
    owner_id = None
    if product is not None and device is None and row.kind != "return_later":
        if stock_owners.products_with_owners(db, [product.id]):
            owner_id = stock_owners.real_owner(product, row.owner_crew_id)
    job = (jobs or {}).get(row.job_id) or db.get(Job, row.job_id)
    created = row.created_at
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return {
        "id": row.id,
        "job_id": row.job_id,
        "job_code": job.job_code if job else None,
        "device_id": row.device_id,
        "device_label": _device_label(device) if device is not None else None,
        "product_id": row.product_id,
        "product_name": product.name if product else None,
        "owner_crew_id": owner_id,
        "owner_name": stock_owners.owner_names(db, [owner_id]).get(owner_id),
        "quantity": row.quantity,
        "kind": row.kind,
        "notes": row.notes,
        "defect_report_id": row.defect_report_id,
        "created_at": row.created_at,
        "resolved_at": row.resolved_at,
        "resolution": row.resolution,
        "days_open": max((_now() - created).days, 0) if created is not None else 0,
        **_charge_fields(db, row, product),
    }


def owners_view(db: Session, job_id: int) -> list[dict]:
    """Whose gear went out on the job and how much came back, devices and counted units together.

    What follows its product's owner is counted for the owner saved on the job line, so that a
    finished job doesn't change when the product gets another owner.
    """
    totals: dict[int | None, dict[str, int]] = defaultdict(lambda: {"went_out": 0, "came_back": 0, "still_out": 0})
    product_owners = dict(
        db.execute(
            select(JobRequirement.product_id, JobRequirement.snapshot_owner_crew_id).where(
                JobRequirement.job_id == job_id, JobRequirement.product_id.is_not(None)
            )
        ).all()
    )

    def total(product_id: int | None, stored: int | None) -> dict[str, int]:
        if stored is None and product_id not in product_owners:
            product = db.get(Product, product_id) if product_id is not None else None
            product_owners[product_id] = product.owner_crew_id if product is not None else None
        return totals[stored if stored is not None else product_owners[product_id]]

    devices = devices_for_job(db, job_id)
    states = device_states(db, job_id, devices)
    for device in devices:
        row = total(device.product_id, device.owner_crew_id)
        row["went_out"] += 1
        row["came_back"] += states[device.id] == "returned"
        row["still_out"] += states[device.id] == "out"

    ledger = bulk_stock.job_ledger()
    rows = db.execute(
        select(
            ledger.c.product_id,
            ledger.c.owner_crew_id,
            ledger.c.reason,
            func.coalesce(func.sum(ledger.c.quantity), 0),
        )
        .where(ledger.c.reason.in_(_PRODUCT_JOB_REASONS), ledger.c.job_id == job_id)
        .group_by(ledger.c.product_id, ledger.c.owner_crew_id, ledger.c.reason)
    ).all()
    for product_id, stored, reason, quantity in rows:
        row = total(product_id, stored)
        units = int(quantity)
        row["still_out"] += units if reason == "scan_out" else -units
        if reason == "scan_out":
            row["went_out"] += units
        elif reason == "scan_in":
            row["came_back"] += units

    names = stock_owners.owner_names(db, totals)
    return sorted(
        (
            {"owner_crew_id": real, "owner_name": names.get(real), **row, "still_out": max(row["still_out"], 0)}
            for real, row in totals.items()
            if row["went_out"]
        ),
        key=lambda row: (-row["went_out"], row["owner_name"] or ""),
    )


def follow_ups(db: Session) -> list[dict]:
    """Open missing and expected-later items, oldest first."""
    rows = _open_rows(db)
    jobs = {job.id: job for job in db.scalars(select(Job).where(Job.id.in_({r.job_id for r in rows}))).all()} if rows else {}
    return [exception_read(db, row, jobs=jobs) for row in rows]


# --- Exceptions ------------------------------------------------------------------


def _device_on_job(db: Session, job: Job, device_id: int | None) -> Device:
    if device_id is None:
        raise ScanError(400, "Pick a device", "return_device_required")
    device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
    if device is None:
        raise ScanError(404, "Device not found", "device_not_found")
    if device.id not in set(_device_ids_for_job(db, job.id)):
        raise ScanError(
            409,
            f"{_device_label(device)} did not go out on job {job.job_code}",
            "return_device_not_on_job",
            {"device": _device_label(device), "job": job.job_code},
        )
    return device


def _product_on_job(db: Session, job: Job, product_id: int | None, quantity: int | None) -> tuple[Product, int]:
    if product_id is None:
        raise ScanError(400, "Pick a product", "return_product_required")
    product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        raise ScanError(404, "Product not found", "product_not_found")
    quantity = int(quantity or 0)
    if quantity <= 0:
        raise ScanError(400, "The quantity must be at least 1", "bulk_quantity_invalid")
    out = product_outstanding(db, job.id, product.id)
    if quantity > out:
        raise ScanError(
            409,
            f"Only {out} of {product.name} out on job {job.job_code}",
            "bulk_more_than_out",
            {"product": product.name, "job": job.job_code, "out": out},
        )
    return product, quantity


def _resolve_open(
    db: Session,
    job_id: int,
    *,
    device_id: int | None = None,
    product_id: int | None = None,
    resolution: str,
    user_id: int | None,
    kinds=FOLLOW_UP_KINDS,
) -> None:
    for row in _open_rows(db, job_id, kinds):
        if device_id is not None:
            matches = row.device_id == device_id
        else:
            matches = product_id is not None and row.device_id is None and row.product_id == product_id
        if matches:
            _resolve(row, resolution, user_id)


def _mark_device_missing(db: Session, job: Job, device: Device, user_id: int | None, notes: str | None = None) -> ReturnException:
    if device.status == DeviceStatus.MISSING:
        raise ScanError(
            409, f"{_device_label(device)} is already missing", "return_already_missing", {"device": _device_label(device)}
        )
    if device.current_job_id != job.id:
        raise ScanError(
            409,
            f"{_device_label(device)} is not out on job {job.job_code}",
            "return_device_not_out",
            {"device": _device_label(device), "job": job.job_code},
        )
    before = device.status
    transition_device(device, DeviceStatus.MISSING)
    device.current_job_id = None
    _reduce_picked(db, job.id, device.product_id, 1)
    record_movement(
        db,
        reason="write_off",
        device=device,
        from_job_id=job.id,
        from_zone_id=device.location_zone_id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
    )
    _resolve_open(db, job.id, device_id=device.id, resolution="missing", user_id=user_id)
    return _record(db, job, "missing", device=device, notes=notes, user_id=user_id)


def _take_product_off_job(
    db: Session,
    job: Job,
    product: Product,
    quantity: int,
    reason: str,
    kind: str,
    user_id: int | None,
    notes: str | None = None,
    owner: int | None = None,
) -> ReturnException:
    """Units that won't come back. There is one exception for each owner; the first is returned."""
    movements = bulk_stock.take_off_job(db, product, job, quantity, reason, owner=owner, user_id=user_id)
    _reduce_picked(db, job.id, product.id, quantity)
    db.flush()
    if product_outstanding(db, job.id, product.id) == 0:
        # Only an expected-later row closes here; an earlier missing row stays open.
        _resolve_open(
            db,
            job.id,
            product_id=product.id,
            resolution="missing" if kind == "missing" else "returned",
            user_id=user_id,
            kinds=("return_later",),
        )
    per_owner = stock_owners.by_real_owner(product, [(m.owner_crew_id, m.quantity) for m in movements])
    rows = [
        _record(
            db,
            job,
            kind,
            product_id=product.id,
            owner_crew_id=stock_owners.stored_owner(product, real),
            quantity=units,
            notes=notes,
            user_id=user_id,
        )
        for real, units in per_owner.items()
    ]
    return rows[0]


def _check_in_device(db: Session, job: Job, device: Device, zone_id: int | None, user_id: int | None) -> None:
    """Scan a device in from the job (as a return scan would) when it is still out."""
    if device.current_job_id != job.id:
        return
    _reduce_picked(db, job.id, device.product_id, 1)
    scan_device_in(db, device, to_zone_id=zone_id, user_id=user_id)
    _resolve_open(db, job.id, device_id=device.id, resolution="returned", user_id=user_id)


def record_exception(db: Session, job: Job, payload, user_id: int | None) -> ReturnException:
    """Apply one exception from the check-in screen. Raises ScanError when it can't."""
    kind = payload.kind
    if kind == "missing":
        if payload.device_id is not None:
            device = _device_on_job(db, job, payload.device_id)
            return _mark_device_missing(db, job, device, user_id, payload.notes)
        product, quantity = _product_on_job(db, job, payload.product_id, payload.quantity)
        return _take_product_off_job(
            db, job, product, quantity, "write_off", "missing", user_id, payload.notes, owner=payload.owner_crew_id
        )

    if kind == "damaged":
        device = _device_on_job(db, job, payload.device_id)
        title = (payload.defect_title or "").strip()
        if not title:
            raise ScanError(400, "Describe the damage", "defect_title_required")
        severity = (payload.defect_severity or "medium").strip()
        if device.status == DeviceStatus.MISSING:
            # It turned up after all, damaged: bring it back before reporting.
            find_missing_device(db, device, to_zone_id=payload.zone_id, user_id=user_id)
        if not payload.still_out:
            _check_in_device(db, job, device, payload.zone_id, user_id)
        report = DefectReport(
            device_id=device.id,
            title=title,
            description=(payload.defect_description or "").strip() or None,
            severity=severity,
            status="open",
            created_by_user_id=user_id,
        )
        db.add(report)
        db.flush()
        from app.domain.inventory.inventory_rules import _update_device_on_defect_change

        _update_device_on_defect_change(db, device.id)
        return _record(db, job, "damaged", device=device, defect_report_id=report.id, notes=payload.notes, user_id=user_id)

    if kind == "consumed":
        product, quantity = _product_on_job(db, job, payload.product_id, payload.quantity)
        if not bulk_stock.is_consumable(product):
            raise ScanError(
                400,
                f"{product.name} is not a consumable; count it back in instead",
                "product_not_consumable",
                {"product": product.name},
            )
        return _take_product_off_job(
            db, job, product, quantity, "consume", "consumed", user_id, payload.notes, owner=payload.owner_crew_id
        )

    if kind == "partner_return":
        product, quantity = _product_on_job(db, job, payload.product_id, payload.quantity)
        if not is_subrental(product):
            raise ScanError(
                400,
                f"{product.name} is not a sub-rental; only sub-rented gear goes back to a partner",
                "product_not_subrental",
                {"product": product.name},
            )
        return _take_product_off_job(db, job, product, quantity, "return_supplier", "partner_return", user_id, payload.notes)

    raise ScanError(400, f"Unknown exception {kind!r}", "return_exception_unknown")


# --- Found again, written off, released -------------------------------------------


def find_missing_device(
    db: Session, device: Device, *, to_zone_id: int | None = None, user_id: int | None = None
) -> ReturnException | None:
    """A missing device turned up: back in stock (or quarantine), follow-up closed.

    Returns the missing row it resolved. A device with no open missing row (set
    to missing by hand) is left alone and None is returned.
    """
    row = db.scalar(
        select(ReturnException)
        .where(
            ReturnException.device_id == device.id,
            ReturnException.kind == "missing",
            ReturnException.resolved_at.is_(None),
        )
        .order_by(ReturnException.id.desc())
    )
    if row is None:
        return None
    before = device.status
    product = db.get(Product, device.product_id)
    target = DeviceStatus.QUARANTINE if product is not None and product.inspect_on_return else DeviceStatus.AVAILABLE
    transition_device(device, target)
    if to_zone_id is not None:
        device.location_zone_id = to_zone_id
    record_movement(
        db,
        reason="scan_in",
        device=device,
        from_job_id=row.job_id,
        to_zone_id=device.location_zone_id,
        from_status=before,
        to_status=device.status,
        user_id=user_id,
    )
    _resolve(row, "found", user_id)
    _cancel_pending_charge(db, row)
    return row


def find_missing_units(
    db: Session, row: ReturnException, quantity: int, *, to_zone_id: int | None = None, user_id: int | None = None
) -> None:
    """Bulk or sub-rental units marked missing turned up: put them back in stock.

    They were written off the job, so they come back as an ``adjust`` into the
    zone they last went out from (bulk), or onto the sub-rental units on hand.
    Finding fewer than were missing keeps the rest on the follow-up list.
    """
    if row.resolved_at is not None:
        raise ScanError(409, "This follow-up is already closed", "return_follow_up_closed")
    if row.kind != "missing" or row.device_id is not None or row.product_id is None:
        raise ScanError(400, "Scan a missing device in to mark it found", "return_found_needs_scan")
    quantity = int(quantity or 0)
    if quantity <= 0 or quantity > row.quantity:
        raise ScanError(
            400,
            f"Enter a quantity from 1 to {row.quantity}",
            "return_found_quantity_invalid",
            {"max": row.quantity},
        )
    product = db.scalar(select(Product).where(Product.id == row.product_id).with_for_update())
    if product is None:
        raise ScanError(404, "Product not found", "product_not_found")
    if bulk_stock.is_bulk(product):
        zone_id = to_zone_id
        if zone_id is None:
            zone_id = bulk_stock.zone_to_return_to(
                db, product, bulk_stock.last_out_zone(db, product.id, row.job_id, row.owner_crew_id), row.owner_crew_id
            )
        bulk_stock.put_on_shelf(db, product, quantity, zone_id, row.owner_crew_id, "adjust", user_id=user_id)
    else:
        product.rental_on_hand = int(product.rental_on_hand or 0) + quantity
        record_movement(db, reason="adjust", product_id=product.id, quantity=quantity, user_id=user_id)
    if quantity == row.quantity:
        _resolve(row, "found", user_id)
        _cancel_pending_charge(db, row)
    else:
        _reduce_pending_charge(db, row, row.quantity - quantity)
        row.quantity -= quantity
    db.flush()


def device_returned(db: Session, job_id: int | None, device_id: int, user_id: int | None) -> None:
    """A device was scanned in from a job, or went on to the next: close an expected-later follow-up."""
    if job_id is None:
        return
    _resolve_open(db, job_id, device_id=device_id, resolution="returned", user_id=user_id, kinds=("return_later",))
    _repair_if_reported(db, device_id)


def _repair_if_reported(db: Session, device_id: int) -> None:
    """A device that was reported broken while it was still out goes to maintenance when it is back.

    It can have been reported on an earlier job, and have gone on to the next in its case."""
    from app.domain.inventory.inventory_rules import RESOLVED_DEFECT_STATUSES, _update_device_on_defect_change

    device = db.get(Device, device_id)
    if device is None or device.current_job_id is not None:
        return
    reported = db.scalar(
        select(ReturnException.id)
        .join(DefectReport, DefectReport.id == ReturnException.defect_report_id)
        .where(
            ReturnException.device_id == device_id,
            ReturnException.kind == "damaged",
            DefectReport.status.notin_(RESOLVED_DEFECT_STATUSES),
        )
        .limit(1)
    )
    if reported is not None:
        _update_device_on_defect_change(db, device_id)


def product_returned(db: Session, job_id: int, product_id: int, user_id: int | None) -> None:
    """Units were counted back in: close the expected-later follow-up once none are out."""
    db.flush()
    if product_outstanding(db, job_id, product_id) == 0:
        _resolve_open(db, job_id, product_id=product_id, resolution="returned", user_id=user_id, kinds=("return_later",))


def write_off(db: Session, row: ReturnException, user_id: int | None) -> None:
    """Give up on a follow-up. A missing device is retired; units were already off the job."""
    if row.resolved_at is not None:
        raise ScanError(409, "This follow-up is already closed", "return_follow_up_closed")
    if row.kind == "return_later":
        job = db.get(Job, row.job_id)
        if row.device_id is not None:
            device = db.scalar(select(Device).where(Device.id == row.device_id).with_for_update())
            if device is not None and device.current_job_id == row.job_id:
                # Given up on: missing from the job, and written off at once.
                missing = _mark_device_missing(db, job, device, user_id)
                from app.domain.inventory.movements import set_device_status

                set_device_status(db, device, DeviceStatus.RETIRED, user_id=user_id)
                _resolve(missing, "written_off", user_id)
        elif row.product_id is not None:
            product = bulk_stock.lock_product(db, row.product_id)
            out = product_outstanding(db, row.job_id, row.product_id)
            if product is not None and out:
                reason = "consume" if bulk_stock.is_consumable(product) else "write_off"
                bulk_stock.take_off_job(db, product, job, out, reason, user_id=user_id)
                _reduce_picked(db, row.job_id, product.id, out)
        # Closed as written off, also when marking it missing above resolved it.
        _resolve(row, "written_off", user_id)
        db.flush()
        return
    if row.device_id is not None:
        device = db.get(Device, row.device_id)
        if device is not None and device.status == DeviceStatus.MISSING:
            from app.domain.inventory.movements import set_device_status

            set_device_status(db, device, DeviceStatus.RETIRED, user_id=user_id)
    _resolve(row, "written_off", user_id)


def release_quarantine(db: Session, device: Device, user_id: int | None) -> None:
    if device.status != DeviceStatus.QUARANTINE:
        raise ScanError(
            409, f"{_device_label(device)} is not in quarantine", "device_not_quarantined", {"device": _device_label(device)}
        )
    from app.domain.inventory.movements import set_device_status

    set_device_status(db, device, DeviceStatus.AVAILABLE, user_id=user_id)


# --- Closing a job with gear still out -------------------------------------------


def outstanding_items(db: Session, job: Job) -> dict:
    """Gear still out on the job, and how much of it is already expected later."""
    view = check_in_view(db, job)
    devices = [line for group in view["groups"] for line in group["lines"] if line["state"] == "out"]
    products = [line for line in view["product_lines"] if line["outstanding_quantity"] > 0]
    unflagged = sum(1 for line in devices if not line["expected_later"]) + sum(
        line["outstanding_quantity"] for line in products if not line["expected_later"]
    )
    return {"devices": devices, "products": products, "unflagged_units": unflagged, "view": view}


def settle_before_close(db: Session, job: Job, status: str, choice: str | None, user_id: int | None) -> int:
    """Before a job is completed or cancelled, decide what happens to gear still out.

    ``mark_missing``: devices become missing, bulk units are written off and
    consumables are booked as used. ``return_later``: they stay out on the job
    and on the follow-up list. Without a choice it fails when anything is out
    that is not already expected later. The caller sets the status and commits.
    Returns the units it marked missing or expected later.
    """
    if status not in CLOSED_JOB_STATUSES:
        raise ScanError(400, "A job can only be closed as completed or cancelled", "job_close_status_invalid")
    outstanding = outstanding_items(db, job)
    if outstanding["unflagged_units"] and choice not in CLOSE_CHOICES:
        raise ScanError(
            409,
            f"{outstanding['unflagged_units']} items are still out on job {job.job_code}; "
            "mark them missing or expected back later",
            "job_items_outstanding",
            {"job": job.job_code, "count": outstanding["unflagged_units"]},
        )
    if choice == "mark_missing":
        for line in outstanding["devices"]:
            device = db.scalar(select(Device).where(Device.id == line["device_id"]).with_for_update())
            if device is not None:
                _mark_device_missing(db, job, device, user_id)
        for line in outstanding["products"]:
            product = db.scalar(select(Product).where(Product.id == line["product_id"]).with_for_update())
            if product is None:
                continue
            quantity = product_outstanding(db, job.id, product.id)
            if not quantity:
                continue
            if bulk_stock.is_consumable(product):
                _take_product_off_job(db, job, product, quantity, "consume", "consumed", user_id)
            else:
                _take_product_off_job(db, job, product, quantity, "write_off", "missing", user_id)
    elif choice == "return_later":
        flag_return_later(db, job, user_id=user_id, outstanding=outstanding)
    db.flush()
    if choice not in CLOSE_CHOICES:
        return 0
    return len(outstanding["devices"]) + sum(line["outstanding_quantity"] for line in outstanding["products"])


def flag_return_later(db: Session, job: Job, *, user_id: int | None = None, outstanding: dict | None = None) -> int:
    """Put everything still out on the job on the follow-up list. Returns the units flagged.

    Also used when a job is closed without a person to ask (an integration).
    """
    outstanding = outstanding or outstanding_items(db, job)
    flagged = 0
    for line in outstanding["devices"]:
        if line["expected_later"]:
            continue
        device = db.get(Device, line["device_id"])
        _record(db, job, "return_later", device=device, user_id=user_id)
        flagged += 1
    for line in outstanding["products"]:
        if line["expected_later"]:
            continue
        _record(db, job, "return_later", product_id=line["product_id"], quantity=line["outstanding_quantity"], user_id=user_id)
        flagged += line["outstanding_quantity"]
    return flagged


def has_gear_out(db: Session, job_id: int) -> bool:
    """Cheap check before the full outstanding list: is anything out on the job?"""
    if db.scalar(select(Device.id).where(Device.current_job_id == job_id).limit(1)) is not None:
        return True
    return bool(
        db.scalar(
            select(func.coalesce(func.sum(JobRequirement.quantity_picked), 0)).where(JobRequirement.job_id == job_id)
        )
    ) or any(_outstanding_quantity(balance) for balance in product_balances(db, job_id).values())



def has_open_follow_ups(db: Session, job_id: int) -> bool:
    return db.scalar(
        select(ReturnException.id)
        .where(
            ReturnException.job_id == job_id,
            ReturnException.resolved_at.is_(None),
            ReturnException.kind.in_(FOLLOW_UP_KINDS),
        )
        .limit(1)
    ) is not None


# --- Charge-back to the customer -------------------------------------------------

CHARGEABLE_KINDS = frozenset({"missing", "damaged"})


def _suggested_charge(product: Product | None, quantity: int) -> Decimal | None:
    if product is None or product.replace_cost is None:
        return None
    cost = Decimal(str(product.replace_cost))
    return (cost * int(quantity or 1)).quantize(Decimal("0.01")) if cost > 0 else None


def _charge_fields(db: Session, row: ReturnException, product: Product | None) -> dict:
    tx = db.get(FinancialTransaction, row.charge_transaction_id) if row.charge_transaction_id else None
    return {
        "chargeable": row.kind in CHARGEABLE_KINDS and row.resolution != "found",
        "suggested_charge": _suggested_charge(product, row.quantity) if row.kind in CHARGEABLE_KINDS else None,
        "charge_transaction_id": tx.id if tx is not None else None,
        "charge_amount": Decimal(str(tx.amount)).quantize(Decimal("0.01")) if tx is not None else None,
        "charge_currency": tx.currency if tx is not None else None,
        "charge_status": tx.status if tx is not None else None,
    }


def add_charge_back(db: Session, row: ReturnException, amount: Decimal | None) -> FinancialTransaction:
    """Bill the customer for a lost or damaged item: a pending ``charge_back``
    transaction on the job. Without an amount the product's replace cost is used."""
    from app.domain.settings.accessors import get_company_profile_currency

    if row.kind not in CHARGEABLE_KINDS or row.resolution == "found":
        # A found item came back: nothing to bill (also for a charge queued offline).
        raise ScanError(409, "Only missing or damaged items can be charged", "charge_back_not_chargeable")
    existing = db.get(FinancialTransaction, row.charge_transaction_id) if row.charge_transaction_id else None
    if existing is not None and existing.status != "cancelled":
        raise ScanError(409, "This item is already charged to the customer", "charge_back_exists")
    product = db.get(Product, row.product_id) if row.product_id else None
    if amount is None:
        amount = _suggested_charge(product, row.quantity)
    if amount is None or Decimal(str(amount)) <= 0:
        raise ScanError(
            400,
            "Enter an amount: the product has no replace cost",
            "charge_back_amount_required",
            {"product": product.name if product else ""},
        )
    tx = FinancialTransaction(
        job_id=row.job_id,
        transaction_type="charge_back",
        status="pending",
        amount=Decimal(str(amount)).quantize(Decimal("0.01")),
        currency=get_company_profile_currency(db),
        transaction_date=_now(),
    )
    db.add(tx)
    db.flush()
    row.charge_transaction_id = tx.id
    db.flush()
    return tx


def _reduce_pending_charge(db: Session, row: ReturnException, still_missing: int) -> None:
    """Some of the missing units were found: bill only for the ones still missing."""
    if not row.charge_transaction_id or not row.quantity:
        return
    tx = db.get(FinancialTransaction, row.charge_transaction_id)
    if tx is not None and tx.status == "pending":
        tx.amount = (Decimal(str(tx.amount)) * still_missing / row.quantity).quantize(Decimal("0.01"))


def _cancel_pending_charge(db: Session, row: ReturnException) -> None:
    """Found again: a charge-back not yet billed no longer applies."""
    if not row.charge_transaction_id:
        return
    tx = db.get(FinancialTransaction, row.charge_transaction_id)
    if tx is not None and tx.status == "pending":
        tx.status = "cancelled"


# --- Settings and the overdue reminder ---------------------------------------------

SETTINGS_KEY = "returns.settings"
DEFAULT_FOLLOW_UP_DAYS = 7
OVERDUE_EVENT = "returns.follow_up_overdue"


def get_settings(db: Session) -> dict:
    """``follow_up_days``: days a follow-up may stay open before staff are reminded (0 = off)."""
    setting = db.scalar(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    data = {}
    if setting is not None and setting.value_json:
        try:
            data = json.loads(setting.value_json) or {}
        except (TypeError, ValueError):
            data = {}
    days = data.get("follow_up_days", DEFAULT_FOLLOW_UP_DAYS) if isinstance(data, dict) else DEFAULT_FOLLOW_UP_DAYS
    if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= 365:
        days = DEFAULT_FOLLOW_UP_DAYS
    return {"follow_up_days": days}


def save_settings(db: Session, follow_up_days: int) -> dict:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    value = json.dumps({"follow_up_days": int(follow_up_days)})
    if setting is None:
        db.add(AppSetting(key=SETTINGS_KEY, value_json=value))
    else:
        setting.value_json = value
    db.flush()
    return get_settings(db)


def _reminder_recipients(db: Session, job: Job) -> list:
    from app.domain.auth.models import User

    if job.owner_id:
        owner = db.get(User, job.owner_id)
        if owner is not None and owner.is_active:
            return [owner]
    return list(
        db.scalars(select(User).where(User.is_admin.is_(True), User.is_active.is_(True)).order_by(User.id)).all()
    )


def _item_text(db: Session, row: ReturnException) -> str:
    product = db.get(Product, row.product_id) if row.product_id else None
    device = db.get(Device, row.device_id) if row.device_id else None
    name = product.name if product else ""
    if device is not None:
        return f"{name} {_device_label(device)}".strip()
    return f"{row.quantity} × {name}"


def send_overdue_reminders(db: Session, now: datetime | None = None) -> int:
    """Remind staff once about follow-ups open longer than the set number of days.

    One notification per job, to the job owner (or the admins when it has
    none). Each job's rows are marked reminded and committed before sending, so
    a reminder goes out at most once. Returns how many follow-ups were reminded about.
    """
    from app.domain.notifications.service import send_notification

    days = get_settings(db)["follow_up_days"]
    if days <= 0:
        return 0
    now = now or _now()
    cutoff = now - timedelta(days=days)
    rows = [
        row
        for row in db.scalars(
            select(ReturnException)
            .where(
                ReturnException.resolved_at.is_(None),
                ReturnException.kind.in_(FOLLOW_UP_KINDS),
                ReturnException.notified_at.is_(None),
            )
            .order_by(ReturnException.job_id, ReturnException.id)
        ).all()
        if row.created_at is not None
        and (row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)) <= cutoff
    ]
    by_job: dict[int, list[ReturnException]] = defaultdict(list)
    for row in rows:
        by_job[row.job_id].append(row)
    reminded = 0
    for job_id, job_rows in by_job.items():
        job = db.get(Job, job_id)
        if job is None:
            continue
        missing = [_item_text(db, row) for row in job_rows if row.kind == "missing"]
        later = [_item_text(db, row) for row in job_rows if row.kind == "return_later"]
        context = {
            "job_code": job.job_code,
            "customer_name": job.company_name,
            "days": days,
            "missing_items": ", ".join(missing),
            "later_items": ", ".join(later),
            "item_count": len(job_rows),
        }
        recipient_ids = [user.id for user in _reminder_recipients(db, job)]
        # Claim the rows first and commit: a failure while sending must never
        # make the next run (a minute later) send the same reminder again.
        for row in job_rows:
            row.notified_at = now
        db.commit()
        reminded += len(job_rows)
        for user_id in recipient_ids:
            try:
                send_notification(
                    db,
                    {
                        "template_key": OVERDUE_EVENT,
                        "recipient_type": "staff",
                        "recipient_id": user_id,
                        "channel": "both",
                        "job_id": job_id,
                        "event_type": OVERDUE_EVENT,
                        "context": context,
                    },
                )
                db.commit()
            except Exception:  # noqa: BLE001 - one failed send must not stop the others
                db.rollback()
                logger.exception("Return follow-up reminder failed for job %s", job_id)
    return reminded


def run_overdue_reminders() -> None:
    """Scheduler entry point: its own session, committed."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        send_overdue_reminders(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def device_left_missing(db: Session, device: Device, user_id: int | None) -> None:
    """A device's status was changed away from missing by hand (not by a scan):
    close its open missing follow-up. Back in stock counts as found (and cancels
    a charge not yet billed); retired or sold counts as written off."""
    row = db.scalar(
        select(ReturnException)
        .where(
            ReturnException.device_id == device.id,
            ReturnException.kind == "missing",
            ReturnException.resolved_at.is_(None),
        )
        .order_by(ReturnException.id.desc())
    )
    if row is None:
        return
    if device.status in (DeviceStatus.RETIRED, DeviceStatus.SOLD):
        _resolve(row, "written_off", user_id)
    else:
        _resolve(row, "found", user_id)
        _cancel_pending_charge(db, row)
