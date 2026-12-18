from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.inventory.bulk_stock import out_totals, total_on_hand
from app.domain.inventory.models import Device, Product, Site
from app.domain.inventory.sites import SiteScope, site_scope
from app.domain.jobs.models import (
    Job,
    JobRequirement,
    PartnerSubrentalItem,
    PartnerSubrentalRequest,
)


def _device_in_site(scope: SiteScope):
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


def accepted_subrental_quantity(db: Session, job_id: int, product_id: int) -> int:
    quantity = db.scalar(
        select(func.coalesce(func.sum(PartnerSubrentalItem.quantity), 0))
        .join(
            PartnerSubrentalRequest,
            PartnerSubrentalRequest.id == PartnerSubrentalItem.request_id,
        )
        .where(
            PartnerSubrentalRequest.job_id == job_id,
            PartnerSubrentalRequest.direction == "outbound",
            PartnerSubrentalRequest.status == "accepted",
            PartnerSubrentalItem.product_id == product_id,
        )
    )
    return int(quantity or 0)


class MissingProductsError(ValueError):
    def __init__(self, product_ids: list[int]) -> None:
        self.product_ids = product_ids
        super().__init__(f"Product(s) not found: {product_ids}")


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

    active_buffers = buffers or {}
    pre_days = max(int(active_buffers.get("pre_days", 0)), 0)
    post_days = max(int(active_buffers.get("post_days", 0)), 0)

    scope = site_scope(db, site_id)
    existing_ids = set(db.scalars(select(Product.id).where(Product.id.in_(product_ids))).all())
    missing_ids = [product_id for product_id in product_ids if product_id not in existing_ids]
    if missing_ids:
        raise MissingProductsError(missing_ids)

    device_counts = {
        product_id: int(quantity)
        for product_id, quantity in db.execute(
            select(Device.product_id, func.count())
            .where(
                Device.product_id.in_(product_ids),
                Device.status.in_(["available", "reserved", "in_use"]),
                or_(Device.condition.is_(None), Device.condition != "damaged"),
                *([_device_in_site(scope)] if scope is not None else []),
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
        else:
            on_hand = total_on_hand(db, bulk_ids, zone_ids=set(scope.zone_ids))
            site_jobs = set(db.scalars(select(Job.id).where(_job_in_site(scope))).all())
            out = out_totals(db, bulk_ids, active_jobs_only=True, job_ids=site_jobs)
        for product_id in bulk_ids:
            device_counts[product_id] = on_hand.get(product_id, 0) + out.get(product_id, 0)

    reservation_query = (
        select(
            JobRequirement.product_id,
            Job.start_date,
            Job.end_date,
            JobRequirement.quantity_required,
        )
        .join(JobRequirement, JobRequirement.job_id == Job.id)
        .where(
            JobRequirement.product_id.in_(product_ids),
            Job.status.notin_(["cancelled", "completed"]),
            Job.start_date.is_not(None),
            Job.end_date.is_not(None),
            Job.start_date <= end_date + timedelta(days=pre_days),
            Job.end_date >= start_date - timedelta(days=post_days),
        )
    )
    if scope is not None:
        reservation_query = reservation_query.where(_job_in_site(scope))
    if exclude_job_id is not None:
        reservation_query = reservation_query.where(Job.id != exclude_job_id)
    reservations = db.execute(reservation_query).all()

    reservation_changes: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for product_id, job_start, job_end, quantity_required in reservations:
        if product_id is None or job_start is None or job_end is None:
            continue
        quantity = max(int(quantity_required or 0), 0)
        if quantity == 0:
            continue
        effective_start = job_start - timedelta(days=pre_days)
        effective_end = job_end + timedelta(days=post_days)
        overlap_start = max(effective_start, start_date)
        overlap_end = min(effective_end, end_date)
        if overlap_start > overlap_end:
            continue
        reservation_changes[product_id][overlap_start] += quantity
        reservation_changes[product_id][overlap_end + timedelta(days=1)] -= quantity

    availability: list[dict[str, int | date]] = []
    for product_id in product_ids:
        max_reserved_quantity = 0
        reserved_quantity = 0
        for change_date in sorted(reservation_changes[product_id]):
            if change_date > end_date:
                break
            reserved_quantity += reservation_changes[product_id][change_date]
            max_reserved_quantity = max(max_reserved_quantity, reserved_quantity)

        total_quantity = device_counts.get(product_id, 0)
        availability.append(
            {
                "product_id": product_id,
                "start_date": start_date,
                "end_date": end_date,
                "total_quantity": total_quantity,
                "max_reserved_quantity": max_reserved_quantity,
                "available_quantity": max(total_quantity - max_reserved_quantity, 0),
            }
        )

    return availability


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
