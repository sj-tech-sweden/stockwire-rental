from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.inventory.bulk_stock import out_totals, packed_totals, total_on_hand
from app.domain.inventory.models import Device, Product, Site
from app.domain.inventory.sites import SiteScope, site_scope
from app.domain.jobs.models import (
    Job,
    JobRequirement,
    PartnerSubrentalItem,
    PartnerSubrentalRequest,
)


def device_in_site(scope: SiteScope):
    """A device is at the site its zone is in; one with no zone counts as the default site's."""
    in_zones = Device.location_zone_id.in_(scope.zone_ids) if scope.zone_ids else Device.id.is_(None)
    if scope.is_default:
        return or_(in_zones, Device.location_zone_id.is_(None))
    return in_zones


def _job_in_site(scope: SiteScope):
    """A job draws on its own site's stock; one with no site draws on the default site's."""
    if scope.is_default:
        return or_(Job.site_id == scope.site_id, Job.site_id.is_(None))
    return Job.site_id == scope.site_id


def accepted_subrentals(db: Session, job_ids: Collection[int]) -> dict[tuple[int, int], int]:
    """Units that partners have agreed to lend, by job id and product id."""
    rows = db.execute(
        select(PartnerSubrentalRequest.job_id, PartnerSubrentalItem.product_id, func.sum(PartnerSubrentalItem.quantity))
        .join(PartnerSubrentalRequest, PartnerSubrentalRequest.id == PartnerSubrentalItem.request_id)
        .where(
            PartnerSubrentalRequest.job_id.in_(job_ids),
            PartnerSubrentalRequest.direction == "outbound",
            PartnerSubrentalRequest.status == "accepted",
        )
        .group_by(PartnerSubrentalRequest.job_id, PartnerSubrentalItem.product_id)
    )
    return {(job_id, product_id): int(quantity or 0) for job_id, product_id, quantity in rows}


def accepted_subrental_quantity(db: Session, job_id: int, product_id: int) -> int:
    return accepted_subrentals(db, [job_id]).get((job_id, product_id), 0)


class MissingProductsError(ValueError):
    def __init__(self, product_ids: list[int]) -> None:
        self.product_ids = product_ids
        super().__init__(f"Product(s) not found: {product_ids}")


def _stock_totals(db: Session, product_ids: Collection[int], scope: SiteScope | None) -> dict[int, int]:
    """Each product's usable units, whatever the dates."""
    device_counts = {
        product_id: int(quantity)
        for product_id, quantity in db.execute(
            select(Device.product_id, func.count())
            .where(
                Device.product_id.in_(product_ids),
                Device.status.in_(["available", "reserved", "in_use"]),
                or_(Device.condition.is_(None), Device.condition != "damaged"),
                *([device_in_site(scope)] if scope is not None else []),
                # Still out on a job that is already closed (expected back later):
                # no reservation covers it, so it must not count as free stock.
                or_(
                    Device.current_job_id.is_(None),
                    Device.current_job_id.not_in(select(Job.id).where(Job.status.in_(["cancelled", "completed"]))),
                ),
            )
            .group_by(Device.product_id)
        )
    }

    # Bulk products have no devices: what they own is on the shelf plus what is
    # out on jobs that are still running (and so covered by their reservations).
    bulk_ids = list(
        db.scalars(select(Product.id).where(Product.id.in_(product_ids), Product.tracking_mode == "bulk")).all()
    )
    if bulk_ids:
        if scope is None:
            on_hand = total_on_hand(db, bulk_ids)
            out = out_totals(db, bulk_ids, active_jobs_only=True)
            packed = packed_totals(db, bulk_ids)
        else:
            on_hand = total_on_hand(db, bulk_ids, zone_ids=set(scope.zone_ids))
            site_jobs = set(db.scalars(select(Job.id).where(_job_in_site(scope))).all())
            out = out_totals(db, bulk_ids, active_jobs_only=True, job_ids=site_jobs)
            packed = packed_totals(db, bulk_ids, zone_ids=set(scope.zone_ids))
        for product_id in bulk_ids:
            device_counts[product_id] = on_hand.get(product_id, 0) + out.get(product_id, 0) + packed.get(product_id, 0)
    return device_counts


@dataclass(frozen=True)
class _Reservation:
    job_id: int
    start_date: date
    end_date: date
    quantity: int


def _reservations(
    db: Session, product_ids: Collection[int], start_date: date, end_date: date, scope: SiteScope | None
) -> dict[int, list[_Reservation]]:
    """What active jobs that overlap the dates need, by product."""
    query = (
        select(JobRequirement.product_id, Job.id, Job.start_date, Job.end_date, JobRequirement.quantity_required)
        .join(JobRequirement, JobRequirement.job_id == Job.id)
        .where(
            JobRequirement.product_id.in_(product_ids),
            Job.status.notin_(["cancelled", "completed"]),
            Job.start_date.is_not(None),
            Job.end_date.is_not(None),
            Job.start_date <= end_date,
            Job.end_date >= start_date,
        )
    )
    if scope is not None:
        query = query.where(_job_in_site(scope))
    result: dict[int, list[_Reservation]] = defaultdict(list)
    for product_id, job_id, job_start, job_end, quantity in db.execute(query):
        if int(quantity or 0) > 0:
            result[product_id].append(_Reservation(job_id, job_start, job_end, int(quantity)))
    return result


def _peak_reserved(
    reservations: Iterable[_Reservation],
    start_date: date,
    end_date: date,
    pre_days: int,
    post_days: int,
    exclude_job_id: int | None,
) -> int:
    """The most units reserved on any one day of the dates."""
    changes: dict[date, int] = defaultdict(int)
    for item in reservations:
        if item.job_id == exclude_job_id:
            continue
        overlap_start = max(item.start_date - timedelta(days=pre_days), start_date)
        overlap_end = min(item.end_date + timedelta(days=post_days), end_date)
        if overlap_start > overlap_end:
            continue
        changes[overlap_start] += item.quantity
        changes[overlap_end + timedelta(days=1)] -= item.quantity
    peak = reserved = 0
    for day in sorted(changes):
        reserved += changes[day]
        peak = max(peak, reserved)
    return peak


def _buffer_days(buffers: dict[str, int] | None) -> tuple[int, int]:
    active = buffers or {}
    return max(int(active.get("pre_days", 0)), 0), max(int(active.get("post_days", 0)), 0)


def calculate_product_availability(
    db: Session,
    product_ids: list[int],
    start_date: date,
    end_date: date,
    buffers: dict[str, int] | None = None,
    exclude_job_id: int | None = None,
    site_id: int | None = None,
) -> list[dict[str, int | date]]:
    """Return each product's minimum available quantity (devices, or bulk units) for an inclusive date range.

    With ``site_id`` (and more than one site) only that site counts: the devices and shelf
    units located there, against the jobs supplied from it. Stock in transit is nowhere.

    When ``buffers`` is provided, job windows are expanded by those pre/post-day
    buffers before the overlap sweep, so hand-over days count as contention.
    Existing callers remain unbuffered unless they opt in.
    """
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")

    pre_days, post_days = _buffer_days(buffers)

    scope = site_scope(db, site_id)
    existing_ids = set(db.scalars(select(Product.id).where(Product.id.in_(product_ids))).all())
    missing_ids = [product_id for product_id in product_ids if product_id not in existing_ids]
    if missing_ids:
        raise MissingProductsError(missing_ids)

    totals = _stock_totals(db, product_ids, scope)
    reservations = _reservations(
        db, product_ids, start_date - timedelta(days=post_days), end_date + timedelta(days=pre_days), scope
    )
    availability: list[dict[str, int | date]] = []
    for product_id in product_ids:
        total = totals.get(product_id, 0)
        reserved = _peak_reserved(
            reservations.get(product_id, ()), start_date, end_date, pre_days, post_days, exclude_job_id
        )
        availability.append(
            {
                "product_id": product_id,
                "start_date": start_date,
                "end_date": end_date,
                "total_quantity": total,
                "max_reserved_quantity": reserved,
                "available_quantity": max(total - reserved, 0),
            }
        )
    return availability


@dataclass(frozen=True)
class JobNeed:
    """What to look up for one job: its products, its dates and the site that supplies it."""

    job_id: int
    product_ids: Collection[int]
    start_date: date
    end_date: date
    site_id: int | None = None

    @property
    def days(self) -> tuple[date, date]:
        """First and last day. A job saved with its dates the wrong way round still needs its gear."""
        return min(self.start_date, self.end_date), max(self.start_date, self.end_date)


def available_for_jobs(
    db: Session, needs: Iterable[JobNeed], buffers: dict[str, int] | None = None
) -> dict[int, dict[int, int]]:
    """Units available to each job, by job id and product id, not counting its own reservations.

    The same figures as ``calculate_product_availability`` for every job, but the stock and
    the reservations are read once per site instead of once per job.
    """
    pre_days, post_days = _buffer_days(buffers)
    by_site: dict[int | None, list[JobNeed]] = defaultdict(list)
    for need in needs:
        by_site[need.site_id].append(need)
    result: dict[int, dict[int, int]] = {}
    for site_id, site_needs in by_site.items():
        scope = site_scope(db, site_id)
        product_ids = {product_id for need in site_needs for product_id in need.product_ids}
        totals = _stock_totals(db, product_ids, scope)
        reservations = _reservations(
            db,
            product_ids,
            min(need.days[0] for need in site_needs) - timedelta(days=post_days),
            max(need.days[1] for need in site_needs) + timedelta(days=pre_days),
            scope,
        )
        for need in site_needs:
            result[need.job_id] = {
                product_id: max(
                    totals.get(product_id, 0)
                    - _peak_reserved(
                        reservations.get(product_id, ()),
                        *need.days,
                        pre_days,
                        post_days,
                        need.job_id,
                    ),
                    0,
                )
                for product_id in need.product_ids
            }
    return result


def availability_by_site(
    db: Session,
    product_ids: list[int],
    start_date: date,
    end_date: date,
    buffers: dict[str, int] | None = None,
    exclude_job_id: int | None = None,
) -> dict[int, list[dict[str, int | bool | str]]]:
    """Each product's availability at every active site, plus units on their way to it.

    Empty when there is only one site: the global figure is then the site's figure.
    """
    from app.domain.inventory.sites import is_multi_site
    from app.domain.inventory.transfers import in_transit_quantity

    if not product_ids or not is_multi_site(db):
        return {}
    sites = list(db.scalars(select(Site).where(Site.is_active.is_(True)).order_by(Site.is_default.desc(), Site.name, Site.id)))
    result: dict[int, list[dict[str, int | bool | str]]] = {product_id: [] for product_id in product_ids}
    for site in sites:
        rows = calculate_product_availability(
            db, product_ids, start_date, end_date, buffers=buffers, exclude_job_id=exclude_job_id, site_id=site.id
        )
        for row in rows:
            product_id = int(row["product_id"])
            result[product_id].append(
                {
                    "site_id": site.id,
                    "site_name": site.name,
                    "is_default": bool(site.is_default),
                    "total_quantity": int(row["total_quantity"]),
                    "max_reserved_quantity": int(row["max_reserved_quantity"]),
                    "available_quantity": int(row["available_quantity"]),
                    "incoming_quantity": in_transit_quantity(db, product_id, to_site_id=site.id),
                }
            )
    return result
