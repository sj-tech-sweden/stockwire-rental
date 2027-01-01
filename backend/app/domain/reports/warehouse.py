"""Warehouse reports: utilisation, payback, idle stock, shrinkage, maintenance.

Every figure about where stock was comes from ``stock_movements`` (the ledger
from #1004), never from the scan audit log. A device is *out* from a movement
that sends it to a job (``to_job_id``) until the next movement that takes it off
that job (``from_job_id``: scanned in, marked missing on return). Order is
``(created_at, id)``, as the ledger requires.

Money comes from the job lines (rate x days x quantity, as on the quote),
``devices.purchase_price``, ``products.replace_cost`` and
``device_maintenance.cost``. Defects and maintenance come from their own tables.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.inventory.bulk_stock import TrackingMode, is_consumable, job_ledger, out_totals, total_on_hand
from app.domain.inventory.device_status import DeviceStatus
from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    Product,
    StockMovement,
)
from app.domain.jobs.models import Job, JobRequirement

DEFAULT_PERIOD_DAYS = 365
DEFAULT_IDLE_MONTHS = 6
# A device in one of these is no longer stock you own.
GONE_STATUSES = frozenset({DeviceStatus.MISSING, DeviceStatus.RETIRED, DeviceStatus.SOLD})
# Disposals you chose (retired, sold) are not shrinkage; going missing is.
DISPOSED_STATUSES = frozenset({DeviceStatus.RETIRED, DeviceStatus.SOLD})
CANCELLED_JOB_STATUS = "cancelled"
SECONDS_PER_DAY = 86400

ZERO = Decimal(0)


# --- Period ------------------------------------------------------------------------


@dataclass(frozen=True)
class Period:
    date_from: date
    date_to: date

    @property
    def start(self) -> datetime:
        return datetime.combine(self.date_from, time.min, tzinfo=UTC)

    @property
    def end(self) -> datetime:
        """Exclusive end: midnight after ``date_to``."""
        return datetime.combine(self.date_to + timedelta(days=1), time.min, tzinfo=UTC)

    @property
    def days(self) -> int:
        return (self.date_to - self.date_from).days + 1


def resolve_period(date_from: date | None, date_to: date | None, today: date | None = None) -> Period:
    """The report window: the given dates, or the last 365 days up to today."""
    date_to = date_to or today or datetime.now(UTC).date()
    date_from = date_from or (date_to - timedelta(days=DEFAULT_PERIOD_DAYS - 1))
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    return Period(date_from, date_to)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _as_datetime(value: date | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _aware(value)
    return datetime.combine(value, time.min, tzinfo=UTC)


def _overlap_days(start: datetime, end: datetime, period: Period) -> float:
    lo = max(start, period.start)
    hi = min(end, period.end)
    if hi <= lo:
        return 0.0
    return (hi - lo).total_seconds() / SECONDS_PER_DAY


def _ratio(numerator: float, denominator: float) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator, 4)


def _money(value) -> Decimal:
    if value is None:
        return ZERO
    return Decimal(str(value)).quantize(Decimal("0.01"))


# --- Device history from the ledger ------------------------------------------------


@dataclass
class DeviceHistory:
    """What the ledger says about one device."""

    # (start, end, job_id); end is None while it is still out.
    trips: list[tuple[datetime, datetime | None, int | None]] = field(default_factory=list)
    first_movement: datetime | None = None
    # Spans when it was missing, retired or sold: (start, end); end None while still gone.
    gone_spans: list[list] = field(default_factory=list)

    @property
    def last_out(self) -> datetime | None:
        return self.trips[-1][0] if self.trips else None

    @property
    def last_back(self) -> datetime | None:
        """When it came back from its last trip (None if it never went out, or is still out)."""
        return self.trips[-1][1] if self.trips else None

    def trips_before(self, moment: datetime) -> list[tuple[datetime, datetime | None, int | None]]:
        """Trips that had started by ``moment``, cut off there (end None: still out then)."""
        return [(start, end if end is not None and end <= moment else None, job) for start, end, job in self.trips if start < moment]


def device_histories(db: Session, device_ids: list[int] | None = None) -> dict[int, DeviceHistory]:
    """Trips out to jobs and the spans each device was written off, from stock_movements.

    Reads the whole ledger: a write-off after a report's period still says the
    device was owned until then.
    """
    query = select(
        StockMovement.device_id,
        StockMovement.created_at,
        StockMovement.id,
        StockMovement.reason,
        StockMovement.to_job_id,
        StockMovement.from_job_id,
        StockMovement.to_status,
    ).where(StockMovement.device_id.is_not(None))
    if device_ids is not None:
        if not device_ids:
            return {}
        query = query.where(StockMovement.device_id.in_(device_ids))
    query = query.order_by(StockMovement.device_id, StockMovement.created_at, StockMovement.id)

    histories: dict[int, DeviceHistory] = defaultdict(DeviceHistory)
    open_trip: dict[int, tuple[datetime, int | None]] = {}
    for device_id, created_at, _id, reason, to_job_id, from_job_id, to_status in db.execute(query):
        at = _aware(created_at)
        history = histories[device_id]
        if history.first_movement is None:
            history.first_movement = at
        if to_job_id is not None:
            if reason == "job_move" and device_id in open_trip:
                # Straight on to the next job: one trip ends and another starts.
                started = open_trip.pop(device_id)
                history.trips.append((started[0], at, started[1]))
            if device_id not in open_trip:
                open_trip[device_id] = (at, to_job_id)
        elif from_job_id is not None or reason == "scan_in":
            started = open_trip.pop(device_id, None)
            if started is not None:
                history.trips.append((started[0], at, started[1]))
        if to_status is not None:
            gone_now = bool(history.gone_spans) and history.gone_spans[-1][1] is None
            if to_status in GONE_STATUSES and not gone_now:
                history.gone_spans.append([at, None])
            elif to_status not in GONE_STATUSES and gone_now:
                history.gone_spans[-1][1] = at
    for device_id, (start, job_id) in open_trip.items():
        histories[device_id].trips.append((start, None, job_id))
    return dict(histories)


def _owned_since(device: Device, history: DeviceHistory | None) -> datetime | None:
    """When you got the device: its purchase date, when it was added, or its first movement."""
    starts = [
        _as_datetime(device.purchase_date),
        _aware(device.created_at),
        history.first_movement if history is not None else None,
    ]
    return min((value for value in starts if value is not None), default=None)


def _gone_spans(device: Device, history: DeviceHistory | None, owned_since: datetime) -> list[list]:
    """Spans the device was written off. A device gone now with nothing in the ledger
    to say since when (gone before the ledger began) is gone from its retire date,
    else for its whole life."""
    spans = [list(span) for span in history.gone_spans] if history is not None else []
    still_gone = bool(spans) and spans[-1][1] is None
    if device.status in GONE_STATUSES and not still_gone:
        spans.append([_as_datetime(device.retire_date) or owned_since, None])
    return spans


def _days_owned(device: Device, history: DeviceHistory | None, period: Period) -> float:
    """Days in the period you owned the device, leaving out the spans it was written off."""
    since = _owned_since(device, history)
    if since is None:
        return 0.0
    days = _overlap_days(since, period.end, period)
    for start, end in _gone_spans(device, history, since):
        days -= _overlap_days(max(start, since), end or period.end, period)
    return max(days, 0.0)


def _days_out(history: DeviceHistory | None, period: Period) -> tuple[float, int]:
    """Days out in the period and the number of trips that started in it."""
    if history is None:
        return 0.0, 0
    days = 0.0
    trips = 0
    for start, end, _job in history.trips:
        days += _overlap_days(start, end or period.end, period)
        if period.start <= start < period.end:
            trips += 1
    return days, trips


def _products_by_id(db: Session, ids) -> dict[int, Product]:
    ids = {int(value) for value in ids if value is not None}
    if not ids:
        return {}
    return {row.id: row for row in db.scalars(select(Product).where(Product.id.in_(ids))).all()}


def _owned_devices(db: Session, product_id: int | None = None) -> list[Device]:
    query = select(Device)
    if product_id is not None:
        query = query.where(Device.product_id == product_id)
    return list(db.scalars(query.order_by(Device.product_id, Device.asset_tag)).all())


# --- Utilisation ------------------------------------------------------------------


def utilisation_report(
    db: Session, period: Period, *, product_id: int | None = None, include_devices: bool = True
) -> dict:
    """Days out over days owned, per device and per product, in the period.

    Serialized products sum their devices. Bulk products (not consumables) use
    unit-days: units out on jobs over time, against the units owned now (on the
    shelf plus out on jobs) for every day of the period.
    """
    devices = _owned_devices(db, product_id)
    histories = device_histories(db, [d.id for d in devices])
    products = _products_by_id(db, {d.product_id for d in devices})

    device_rows: list[dict] = []
    by_product: dict[int, dict] = defaultdict(lambda: {"days_out": 0.0, "days_owned": 0.0, "trips": 0, "devices": 0})
    for device in devices:
        history = histories.get(device.id)
        days_owned = _days_owned(device, history, period)
        if days_owned <= 0:
            continue
        days_out, trips = _days_out(history, period)
        days_out = min(days_out, days_owned)
        bucket = by_product[device.product_id]
        bucket["days_out"] += days_out
        bucket["days_owned"] += days_owned
        bucket["trips"] += trips
        bucket["devices"] += 1
        if include_devices:
            product = products.get(device.product_id)
            device_rows.append(
                {
                    "device_id": device.id,
                    "asset_tag": device.asset_tag,
                    "product_id": device.product_id,
                    "product_name": product.name if product else None,
                    "sku": product.sku if product else None,
                    "status": device.status,
                    "days_out": round(days_out, 1),
                    "days_owned": round(days_owned, 1),
                    "trips": trips,
                    "utilisation": _ratio(days_out, days_owned),
                }
            )

    product_rows = [
        {
            "product_id": pid,
            "product_name": products[pid].name if pid in products else None,
            "sku": products[pid].sku if pid in products else None,
            "tracking_mode": TrackingMode.SERIALIZED.value,
            "units": info["devices"],
            "days_out": round(info["days_out"], 1),
            "days_owned": round(info["days_owned"], 1),
            "trips": info["trips"],
            "utilisation": _ratio(info["days_out"], info["days_owned"]),
        }
        for pid, info in by_product.items()
    ]
    product_rows.extend(_bulk_utilisation(db, period, product_id))
    product_rows.sort(key=lambda row: (row["utilisation"] is None, -(row["utilisation"] or 0), (row["product_name"] or "").lower()))
    device_rows.sort(key=lambda row: (-(row["utilisation"] or 0), row["asset_tag"] or ""))

    total_out = sum(row["days_out"] for row in product_rows)
    total_owned = sum(row["days_owned"] for row in product_rows)
    return {
        "date_from": period.date_from,
        "date_to": period.date_to,
        "utilisation": _ratio(total_out, total_owned),
        "products": product_rows,
        "devices": device_rows,
    }


def _bulk_utilisation(db: Session, period: Period, product_id: int | None) -> list[dict]:
    query = select(Product).where(Product.tracking_mode == TrackingMode.BULK)
    if product_id is not None:
        query = query.where(Product.id == product_id)
    products = [p for p in db.scalars(query).all() if not is_consumable(p)]
    if not products:
        return []
    ids = [p.id for p in products]
    owned_now = defaultdict(int)
    for pid, units in total_on_hand(db, ids).items():
        owned_now[pid] += units
    for pid, units in out_totals(db, ids).items():
        owned_now[pid] += units

    ledger = job_ledger()
    movements = db.execute(
        select(ledger.c.product_id, ledger.c.created_at, ledger.c.reason, ledger.c.quantity, ledger.c.job_id)
        .where(
            ledger.c.product_id.in_(ids),
            ledger.c.reason.in_(("scan_out", "scan_in", "consume", "write_off", "return_supplier")),
            ledger.c.created_at < period.end,
        )
        # A move between jobs is there twice: back from one job before it is out on the next.
        .order_by(ledger.c.product_id, ledger.c.created_at, ledger.c.id, ledger.c.reason)
    ).all()
    unit_days: dict[int, float] = defaultdict(float)
    # One scan can take units of several owners or bins: those movements share job and time.
    trips: dict[int, set[tuple]] = defaultdict(set)
    out_now: dict[int, int] = defaultdict(int)
    since: dict[int, datetime] = {}
    for pid, created_at, reason, quantity, job_id in movements:
        at = _aware(created_at)
        if pid in since and out_now[pid] > 0:
            unit_days[pid] += out_now[pid] * _overlap_days(since[pid], at, period)
        since[pid] = at
        if reason == "scan_out":
            out_now[pid] += int(quantity or 0)
            if period.start <= at < period.end:
                trips[pid].add((job_id, at))
        else:
            out_now[pid] = max(out_now[pid] - int(quantity or 0), 0)
    for pid, start in since.items():
        if out_now[pid] > 0:
            unit_days[pid] += out_now[pid] * _overlap_days(start, period.end, period)

    rows = []
    for product in products:
        owned = owned_now.get(product.id, 0)
        if owned <= 0 and not unit_days.get(product.id):
            continue
        days_owned = float(owned * period.days)
        days_out = min(unit_days.get(product.id, 0.0), days_owned) if days_owned else unit_days.get(product.id, 0.0)
        rows.append(
            {
                "product_id": product.id,
                "product_name": product.name,
                "sku": product.sku,
                "tracking_mode": TrackingMode.BULK.value,
                "units": owned,
                "days_out": round(days_out, 1),
                "days_owned": round(days_owned, 1),
                "trips": len(trips.get(product.id, ())),
                "utilisation": _ratio(days_out, days_owned),
            }
        )
    return rows


# --- Payback ----------------------------------------------------------------------


def _rental_days(job: Job) -> int:
    if job.start_date and job.end_date:
        return max(1, (job.end_date - job.start_date).days + 1)
    return 1


def device_revenue(db: Session, period: Period) -> tuple[dict[int, Decimal], dict[int, Decimal]]:
    """Rental revenue earned by each device: lifetime up to the period end, and in the period.

    A job line earns rate x days x quantity (the line's price, else the product's
    day rate), as on the quote. It is shared by the devices of that product the
    ledger shows going out on the job: each gets ``line / max(quantity, devices)``,
    so a spare that went along doesn't inflate the total, and units that never
    went out (sub-rented, short-shipped) earn nothing here. Cancelled jobs earn
    nothing. A job counts in the period when it starts in it.
    """
    trips = db.execute(
        select(StockMovement.device_id, StockMovement.product_id, StockMovement.to_job_id)
        .where(
            StockMovement.device_id.is_not(None),
            StockMovement.to_job_id.is_not(None),
            StockMovement.created_at < period.end,
        )
        .distinct()
    ).all()
    devices_on_job: dict[tuple[int, int], set[int]] = defaultdict(set)
    for device_id, product_id, job_id in trips:
        if product_id is not None:
            devices_on_job[(job_id, product_id)].add(device_id)
    if not devices_on_job:
        return {}, {}
    job_ids = {job_id for job_id, _ in devices_on_job}
    jobs = {
        job.id: job
        for job in db.scalars(
            select(Job).where(Job.id.in_(job_ids), or_(Job.status.is_(None), Job.status != CANCELLED_JOB_STATUS))
        ).all()
    }
    lines = db.execute(
        select(JobRequirement.job_id, JobRequirement.product_id, JobRequirement.unit_price, JobRequirement.quantity_required, Product.daily_rate)
        .join(Product, Product.id == JobRequirement.product_id)
        .where(JobRequirement.job_id.in_(list(jobs)))
    ).all()
    line_totals: dict[tuple[int, int], list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
    for job_id, product_id, unit_price, quantity, daily_rate in lines:
        rate = Decimal(str(unit_price)) if unit_price is not None else Decimal(str(daily_rate or 0))
        qty = Decimal(int(quantity or 0))
        entry = line_totals[(job_id, product_id)]
        entry[0] += rate * _rental_days(jobs[job_id]) * qty
        entry[1] += qty

    lifetime: dict[int, Decimal] = defaultdict(lambda: ZERO)
    in_period: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for (job_id, product_id), device_ids in devices_on_job.items():
        job = jobs.get(job_id)
        total, qty = line_totals.get((job_id, product_id), (ZERO, ZERO))
        if job is None or total <= 0:
            continue
        share = total / max(qty, Decimal(len(device_ids)))
        counts_in_period = job.start_date is not None and period.date_from <= job.start_date <= period.date_to
        for device_id in device_ids:
            lifetime[device_id] += share
            if counts_in_period:
                in_period[device_id] += share
    return dict(lifetime), dict(in_period)


def payback_report(db: Session, period: Period, *, product_id: int | None = None) -> dict:
    """Revenue each device has earned against what it cost (``purchase_price``)."""
    devices = _owned_devices(db, product_id)
    products = _products_by_id(db, {d.product_id for d in devices})
    lifetime, in_period = device_revenue(db, period)

    device_rows = []
    by_product: dict[int, dict] = defaultdict(
        lambda: {
            "revenue": ZERO,
            "period_revenue": ZERO,
            "purchase_price": ZERO,
            "priced_revenue": ZERO,
            "devices": 0,
            "priced_devices": 0,
            "paid_back": 0,
        }
    )
    for device in devices:
        revenue = _money(lifetime.get(device.id))
        period_revenue = _money(in_period.get(device.id))
        price = _money(device.purchase_price) if device.purchase_price is not None else None
        paid_back = price is not None and price > 0 and revenue >= price
        product = products.get(device.product_id)
        device_rows.append(
            {
                "device_id": device.id,
                "asset_tag": device.asset_tag,
                "product_id": device.product_id,
                "product_name": product.name if product else None,
                "sku": product.sku if product else None,
                "status": device.status,
                "purchase_date": device.purchase_date,
                "purchase_price": price,
                "revenue": revenue,
                "period_revenue": period_revenue,
                "payback": _ratio(float(revenue), float(price)) if price else None,
                "paid_back": paid_back,
                "remaining": max(price - revenue, ZERO) if price is not None else None,
            }
        )
        bucket = by_product[device.product_id]
        bucket["revenue"] += revenue
        bucket["period_revenue"] += period_revenue
        bucket["devices"] += 1
        if price:
            # Payback compares like with like: only devices with a price count.
            bucket["purchase_price"] += price
            bucket["priced_revenue"] += revenue
            bucket["priced_devices"] += 1
        bucket["paid_back"] += 1 if paid_back else 0

    product_rows = [
        {
            "product_id": pid,
            "product_name": products[pid].name if pid in products else None,
            "sku": products[pid].sku if pid in products else None,
            **info,
            "payback": _ratio(float(info["priced_revenue"]), float(info["purchase_price"])),
        }
        for pid, info in by_product.items()
    ]
    product_rows.sort(key=lambda row: (row["payback"] is None, row["payback"] or 0, (row["product_name"] or "").lower()))
    device_rows.sort(key=lambda row: (row["payback"] is None, row["payback"] or 0, row["asset_tag"] or ""))
    return {
        "date_from": period.date_from,
        "date_to": period.date_to,
        "revenue": sum((row["revenue"] for row in product_rows), ZERO),
        "period_revenue": sum((row["period_revenue"] for row in product_rows), ZERO),
        "purchase_price": sum((row["purchase_price"] for row in product_rows), ZERO),
        "products": product_rows,
        "devices": device_rows,
    }


# --- Idle stock -------------------------------------------------------------------


def idle_report(db: Session, *, months: int = DEFAULT_IDLE_MONTHS, today: date | None = None) -> dict:
    """Stock you own that hasn't been out on a job for ``months`` months: candidates to sell.

    Judged as of the end of ``today`` from the ledger: devices out on a job then,
    written off then (missing, retired, sold) or got within the window are left
    out. Bulk products (not consumables) are listed when units sit on the shelf
    and none went out in the window; their units are counted as they are now.
    """
    months = max(int(months or DEFAULT_IDLE_MONTHS), 1)
    today = today or datetime.now(UTC).date()
    cutoff_day = _months_before(today, months)
    cutoff = datetime.combine(cutoff_day, time.min, tzinfo=UTC)
    now = datetime.combine(today + timedelta(days=1), time.min, tzinfo=UTC)

    devices = _owned_devices(db)
    histories = device_histories(db, [d.id for d in devices])
    products = _products_by_id(db, {d.product_id for d in devices})
    device_rows = []
    for device in devices:
        history = histories.get(device.id) or DeviceHistory()
        owned_from = _owned_since(device, history)
        if owned_from is None or owned_from >= cutoff:
            continue
        if any(start <= now and (end is None or now < end) for start, end in _gone_spans(device, history, owned_from)):
            continue
        trips = history.trips_before(now)
        if trips and trips[-1][1] is None:
            continue  # out on a job then
        last_out = trips[-1][0] if trips else None
        if last_out is not None and last_out >= cutoff:
            continue
        product = products.get(device.product_id)
        since = (trips[-1][1] if trips else None) or owned_from
        device_rows.append(
            {
                "device_id": device.id,
                "asset_tag": device.asset_tag,
                "product_id": device.product_id,
                "product_name": product.name if product else None,
                "sku": product.sku if product else None,
                "status": device.status,
                "last_out": last_out,
                "idle_days": max((now - since).days, 0),
                "purchase_price": _money(device.purchase_price) if device.purchase_price is not None else None,
                "value": _unit_value(product, device),
            }
        )
    device_rows.sort(key=lambda row: (-row["idle_days"], row["asset_tag"] or ""))

    product_rows = _idle_bulk(db, cutoff, now)
    return {
        "months": months,
        "cutoff": cutoff_day,
        "devices": device_rows,
        "products": product_rows,
        "device_count": len(device_rows),
        "value": sum((row["value"] for row in device_rows), ZERO) + sum((row["value"] for row in product_rows), ZERO),
    }


def _idle_bulk(db: Session, cutoff: datetime, now: datetime) -> list[dict]:
    products = [
        p for p in db.scalars(select(Product).where(Product.tracking_mode == TrackingMode.BULK)).all() if not is_consumable(p)
    ]
    if not products:
        return []
    on_shelf = total_on_hand(db, [p.id for p in products])
    last_out = dict(
        db.execute(
            select(StockMovement.product_id, func.max(StockMovement.created_at))
            .where(
                StockMovement.device_id.is_(None),
                StockMovement.reason.in_(("scan_out", "job_move")),
                StockMovement.product_id.in_([p.id for p in products]),
                StockMovement.created_at < now,
            )
            .group_by(StockMovement.product_id)
        ).all()
    )
    first_seen = dict(
        db.execute(
            select(StockMovement.product_id, func.min(StockMovement.created_at))
            .where(StockMovement.product_id.in_([p.id for p in products]), StockMovement.created_at < now)
            .group_by(StockMovement.product_id)
        ).all()
    )
    rows = []
    for product in products:
        units = on_shelf.get(product.id, 0)
        if units <= 0:
            continue
        last = _aware(last_out.get(product.id))
        if last is not None and last >= cutoff:
            continue
        since = last or _aware(first_seen.get(product.id)) or _aware(product.created_at)
        if since is None or (last is None and since >= cutoff):
            continue
        rows.append(
            {
                "product_id": product.id,
                "product_name": product.name,
                "sku": product.sku,
                "units": units,
                "last_out": last,
                "idle_days": max((now - since).days, 0),
                "value": _unit_value(product) * units,
            }
        )
    rows.sort(key=lambda row: (-row["idle_days"], (row["product_name"] or "").lower()))
    return rows


def _months_before(day: date, months: int) -> date:
    month = day.month - months
    year = day.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    # Clamp to the last day of a shorter month.
    for candidate in range(day.day, 27, -1):
        try:
            return day.replace(year=year, month=month, day=candidate)
        except ValueError:
            continue
    return day.replace(year=year, month=month, day=min(day.day, 28))


# --- Shrinkage --------------------------------------------------------------------

# Where a loss or find was booked: a stocktake, a job's return check-in, or anything
# else (by hand, a transfer closed short).
SHRINKAGE_SOURCES = ("stocktake", "check_in", "other")


def _unit_value(product: Product | None, device: Device | None = None) -> Decimal:
    """What one unit is worth when it goes missing: the replacement cost, else what the device cost."""
    if product is not None and product.replace_cost is not None:
        return _money(product.replace_cost)
    if device is not None and device.purchase_price is not None:
        return _money(device.purchase_price)
    return ZERO


def _shrinkage_kind(movement: StockMovement) -> tuple[str, str] | None:
    """('lost' | 'found', source) for a movement that is shrinkage, else None."""
    reason = movement.reason
    if movement.device_id is not None:
        if movement.to_status == DeviceStatus.MISSING and movement.from_status != DeviceStatus.MISSING:
            kind = "lost"
        elif (
            movement.from_status == DeviceStatus.MISSING
            and movement.to_status is not None
            and movement.to_status not in GONE_STATUSES
        ):
            kind = "found"
        else:
            return None
    elif reason in ("stocktake", "adjust"):
        if movement.from_zone_id is not None and movement.to_zone_id is None:
            kind = "lost"
        elif movement.to_zone_id is not None and movement.from_zone_id is None:
            kind = "found"
        else:
            return None
    elif reason == "write_off":
        kind = "lost"
    else:
        return None
    if reason == "stocktake":
        source = "stocktake"
    elif movement.from_job_id is not None or movement.to_job_id is not None:
        source = "check_in"
    else:
        source = "other"
    return kind, source


def shrinkage_report(
    db: Session,
    date_from: date | None,
    date_to: date | None,
    *,
    sources: tuple[str, ...] | None = None,
) -> dict:
    """Stock that went missing and was found again, per month, product and source.

    Losses: devices marked missing (on return check-in, by a stocktake or by
    hand), bulk units written off a job as missing, and bulk counts (stocktake or
    by hand) below the shelf. Finds are the reverse. Retiring or selling is a
    disposal, not shrinkage, and moves between zones are left out. Consumables
    used up on a job are booked as ``consume`` and are not shrinkage either.
    ``sources`` keeps only some sources (the stocktake page shows stocktakes only).
    """
    reasons = ["stocktake", "write_off", "adjust", "status_change", "scan_in", "move"]
    query = select(StockMovement).where(StockMovement.reason.in_(reasons))
    if date_from is not None:
        query = query.where(StockMovement.created_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to is not None:
        query = query.where(StockMovement.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC))
    movements = list(db.scalars(query.order_by(StockMovement.created_at, StockMovement.id)).all())
    kinds = []
    for movement in movements:
        kind = _shrinkage_kind(movement)
        if kind is None or movement.product_id is None:
            continue
        if sources is not None and kind[1] not in sources:
            continue
        kinds.append((movement, *kind))

    products = _products_by_id(db, {m.product_id for m, _k, _s in kinds})
    device_ids = {m.device_id for m, _k, _s in kinds if m.device_id is not None}
    devices = {d.id: d for d in db.scalars(select(Device).where(Device.id.in_(device_ids))).all()} if device_ids else {}

    def blank() -> dict:
        return {"lost": 0, "found": 0, "lost_value": ZERO, "found_value": ZERO}

    by_period: dict[str, dict] = defaultdict(blank)
    by_product: dict[int, dict] = defaultdict(blank)
    by_source: dict[str, dict] = defaultdict(blank)
    for movement, kind, source in kinds:
        quantity = int(movement.quantity or 0)
        value = _unit_value(products.get(movement.product_id), devices.get(movement.device_id)) * quantity
        period = _aware(movement.created_at).strftime("%Y-%m") if movement.created_at else "unknown"
        for bucket in (by_period[period], by_product[movement.product_id], by_source[source]):
            bucket[kind] += quantity
            bucket[f"{kind}_value"] += value

    def with_net(info: dict) -> dict:
        return {**info, "net": info["found"] - info["lost"], "net_value": info["found_value"] - info["lost_value"]}

    product_rows = []
    for product_id, info in by_product.items():
        product = products.get(product_id)
        product_rows.append(
            {
                "product_id": product_id,
                "product_name": product.name if product is not None else None,
                "sku": product.sku if product is not None else None,
                **with_net(info),
            }
        )
    product_rows.sort(key=lambda row: (row["net_value"], row["net"], (row["product_name"] or "").lower()))
    periods = [{"period": period, **with_net(info)} for period, info in sorted(by_period.items())]
    source_rows = [{"source": source, **with_net(by_source[source])} for source in SHRINKAGE_SOURCES if source in by_source]
    totals = blank()
    for info in by_period.values():
        for key in totals:
            totals[key] += info[key]
    return {"periods": periods, "products": product_rows, "sources": source_rows, "totals": with_net(totals)}


# --- Maintenance cost and defect rate ---------------------------------------------


def maintenance_report(db: Session, period: Period, *, product_id: int | None = None) -> dict:
    """Maintenance cost and defect rate per product in the period.

    Maintenance counts when it was completed in the period (or, not completed,
    scheduled in it). The defect rate is defects reported per rental: trips out
    to jobs, from the ledger.
    """
    maintenance_query = (
        select(Device.product_id, func.count(DeviceMaintenance.id), func.coalesce(func.sum(DeviceMaintenance.cost), 0))
        .join(Device, Device.id == DeviceMaintenance.device_id)
        .where(
            or_(
                DeviceMaintenance.completed_date.between(period.date_from, period.date_to),
                (DeviceMaintenance.completed_date.is_(None))
                & DeviceMaintenance.scheduled_date.between(period.date_from, period.date_to),
            )
        )
        .group_by(Device.product_id)
    )
    defect_query = (
        select(Device.product_id, func.count(DefectReport.id))
        .join(Device, Device.id == DefectReport.device_id)
        .where(DefectReport.created_at >= period.start, DefectReport.created_at < period.end)
        .group_by(Device.product_id)
    )
    rental_query = (
        select(StockMovement.product_id, func.count(StockMovement.id))
        .where(
            StockMovement.device_id.is_not(None),
            StockMovement.reason.in_(("scan_out", "job_move")),
            StockMovement.created_at >= period.start,
            StockMovement.created_at < period.end,
        )
        .group_by(StockMovement.product_id)
    )
    device_query = select(Device.product_id, func.count(Device.id)).group_by(Device.product_id)
    if product_id is not None:
        maintenance_query = maintenance_query.where(Device.product_id == product_id)
        defect_query = defect_query.where(Device.product_id == product_id)
        rental_query = rental_query.where(StockMovement.product_id == product_id)
        device_query = device_query.where(Device.product_id == product_id)

    maintenance = {pid: (int(count), _money(cost)) for pid, count, cost in db.execute(maintenance_query).all()}
    defects = {pid: int(count) for pid, count in db.execute(defect_query).all()}
    rentals = {pid: int(count) for pid, count in db.execute(rental_query).all() if pid is not None}
    device_counts = {pid: int(count) for pid, count in db.execute(device_query).all()}

    ids = set(maintenance) | set(defects)
    products = _products_by_id(db, ids)
    rows = []
    for pid in ids:
        product = products.get(pid)
        jobs_count, cost = maintenance.get(pid, (0, ZERO))
        defect_count = defects.get(pid, 0)
        trips = rentals.get(pid, 0)
        devices = device_counts.get(pid, 0)
        rows.append(
            {
                "product_id": pid,
                "product_name": product.name if product else None,
                "sku": product.sku if product else None,
                "devices": devices,
                "maintenance_count": jobs_count,
                "maintenance_cost": cost,
                "cost_per_device": _money(cost / devices) if devices else None,
                "defects": defect_count,
                "rentals": trips,
                "defect_rate": _ratio(defect_count, trips),
                "defects_per_device": _ratio(defect_count, devices),
            }
        )
    rows.sort(key=lambda row: (-row["maintenance_cost"], -row["defects"], (row["product_name"] or "").lower()))
    return {
        "date_from": period.date_from,
        "date_to": period.date_to,
        "maintenance_cost": sum((row["maintenance_cost"] for row in rows), ZERO),
        "defects": sum(row["defects"] for row in rows),
        "products": rows,
    }


# --- Dashboard summary ------------------------------------------------------------

SUMMARY_LIMIT = 5


def dashboard_summary(db: Session, *, today: date | None = None, idle_months: int = DEFAULT_IDLE_MONTHS) -> dict:
    """The figures the dashboard widgets show: last 90 days of utilisation, idle stock, this year's shrinkage."""
    today = today or datetime.now(UTC).date()
    window = resolve_period(today - timedelta(days=89), today)
    utilisation = utilisation_report(db, window, include_devices=False)
    ranked = [row for row in utilisation["products"] if row["utilisation"] is not None]
    idle = idle_report(db, months=idle_months, today=today)
    shrinkage = shrinkage_report(db, date(today.year, 1, 1), today)
    return {
        "utilisation": {
            "date_from": window.date_from,
            "date_to": window.date_to,
            "utilisation": utilisation["utilisation"],
            "top": ranked[:SUMMARY_LIMIT],
            "bottom": list(reversed(ranked[-SUMMARY_LIMIT:])) if len(ranked) > SUMMARY_LIMIT else [],
        },
        "idle": {
            "months": idle["months"],
            "device_count": idle["device_count"],
            "bulk_count": len(idle["products"]),
            "value": idle["value"],
            "items": idle["devices"][:SUMMARY_LIMIT],
        },
        "shrinkage": {
            "year": today.year,
            "totals": shrinkage["totals"],
            "periods": shrinkage["periods"],
            "products": [row for row in shrinkage["products"] if row["net"] < 0][:SUMMARY_LIMIT],
        },
    }


# --- Report generator context -----------------------------------------------------


def _parse_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _pct(value: float | None) -> str | None:
    return None if value is None else f"{value * 100:.1f} %"


def _plain(value):
    """Numbers as the report generator prints them: money with two decimals."""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, datetime):
        return _aware(value).date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _rows(rows: list[dict], ratio_keys: tuple[str, ...] = ()) -> list[dict]:
    out = []
    for row in rows:
        item = {key: _plain(value) for key, value in row.items()}
        for key in ratio_keys:
            item[f"{key}_pct"] = _pct(row.get(key))
        out.append(item)
    return out


def report_context(db: Session, params: dict | None = None) -> dict:
    """Template context for the ``warehouse_report`` data source of the report generator.

    ``params`` may hold ``date_from``, ``date_to`` (ISO dates) and ``idle_months``.
    """
    params = params or {}
    period = resolve_period(_parse_date(params.get("date_from")), _parse_date(params.get("date_to")))
    try:
        idle_months = int(params.get("idle_months") or DEFAULT_IDLE_MONTHS)
    except (TypeError, ValueError):
        idle_months = DEFAULT_IDLE_MONTHS
    utilisation = utilisation_report(db, period)
    payback = payback_report(db, period)
    idle = idle_report(db, months=idle_months, today=period.date_to)
    shrinkage = shrinkage_report(db, period.date_from, period.date_to)
    maintenance = maintenance_report(db, period)
    return {
        "period": {
            "date_from": period.date_from.isoformat(),
            "date_to": period.date_to.isoformat(),
            "days": period.days,
            "idle_months": idle["months"],
        },
        "utilisation": {
            "overall_pct": _pct(utilisation["utilisation"]),
            "products": _rows(utilisation["products"], ("utilisation",)),
            "devices": _rows(utilisation["devices"], ("utilisation",)),
        },
        "payback": {
            "revenue": _plain(payback["revenue"]),
            "period_revenue": _plain(payback["period_revenue"]),
            "purchase_price": _plain(payback["purchase_price"]),
            "products": _rows(payback["products"], ("payback",)),
            "devices": _rows(payback["devices"], ("payback",)),
        },
        "idle": {
            "cutoff": idle["cutoff"].isoformat(),
            "device_count": idle["device_count"],
            "value": _plain(idle["value"]),
            "devices": _rows(idle["devices"]),
            "products": _rows(idle["products"]),
        },
        "shrinkage": {
            "totals": _rows([shrinkage["totals"]])[0],
            "periods": _rows(shrinkage["periods"]),
            "products": _rows(shrinkage["products"]),
            "sources": _rows(shrinkage["sources"]),
        },
        "maintenance": {
            "cost": _plain(maintenance["maintenance_cost"]),
            "defects": maintenance["defects"],
            "products": _rows(maintenance["products"], ("defect_rate",)),
        },
    }
