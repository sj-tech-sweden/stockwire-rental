"""Sites (physical warehouses) and which one a zone belongs to.

Only a top-level zone carries ``site_id``; a sub-zone belongs to the site of its top-level
ancestor, so moving a shelf under another site's room moves its stock with it and the site is
never stored twice. A zone with no site anywhere up its chain counts as the default site.
"""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.inventory.models import Site, Zone


class SiteError(ValueError):
    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def default_site(db: Session) -> Site | None:
    site = db.scalar(select(Site).where(Site.is_default.is_(True)).limit(1))
    return site or db.scalar(select(Site).where(Site.is_active.is_(True)).order_by(Site.id).limit(1))


def effective_site_id(db: Session, zone: Zone | None) -> int | None:
    """The site a zone is in: its own, else its nearest ancestor's, else the default site."""
    seen: set[int] = set()
    current = zone
    while current is not None and current.id not in seen:
        if current.site_id is not None:
            return current.site_id
        seen.add(current.id)
        current = current.parent
    fallback = default_site(db)
    return fallback.id if fallback is not None else None


def site_of_zone_id(db: Session, zone_id: int | None) -> int | None:
    if zone_id is None:
        return None
    return effective_site_id(db, db.get(Zone, zone_id))


def zone_ids_of_site(db: Session, site_id: int) -> set[int]:
    """Every zone in a site, found by walking down from its top-level zones."""
    default = default_site(db)
    zones = db.execute(select(Zone.id, Zone.parent_id, Zone.site_id)).all()
    children: dict[int | None, list[int]] = {}
    for zone_id, parent_id, _ in zones:
        children.setdefault(parent_id, []).append(zone_id)
    include_unassigned = default is not None and default.id == site_id
    result: set[int] = set()
    stack = [
        zone_id
        for zone_id, parent_id, zone_site in zones
        if parent_id is None and (zone_site == site_id or (zone_site is None and include_unassigned))
    ]
    while stack:
        zone_id = stack.pop()
        if zone_id in result:
            continue
        result.add(zone_id)
        stack.extend(children.get(zone_id, []))
    return result


def settle_zone_site(db: Session, zone: Zone, *, inherited_site_id: int | None = None) -> None:
    """Make ``zone.site_id`` follow the rule: set on top-level zones only.

    A zone under a parent loses its own site. A top-level zone without one gets
    ``inherited_site_id`` (the site it was in before being moved out), else the default site.
    Raises ``SiteError`` for a site that does not exist or is inactive.
    """
    if zone.parent_id is not None:
        zone.site_id = None
        return
    if zone.site_id is not None:
        site = db.get(Site, zone.site_id)
        if site is None:
            raise SiteError("Site not found", 404)
        return
    if inherited_site_id is not None:
        zone.site_id = inherited_site_id
        return
    fallback = default_site(db)
    zone.site_id = fallback.id if fallback is not None else None


def ensure_same_site(db: Session, from_zone_id: int | None, to_zone_id: int | None) -> None:
    """Refuse a plain move between two sites: that is a transfer, which has an in-transit state."""
    if from_zone_id is None or to_zone_id is None or from_zone_id == to_zone_id:
        return
    if site_of_zone_id(db, from_zone_id) != site_of_zone_id(db, to_zone_id):
        from app.domain.inventory.scan_errors import ScanError

        raise ScanError(
            409,
            "That location is at another site; move gear between sites with a transfer order",
            "transfer_required",
        )


@dataclass(frozen=True)
class SiteScope:
    """What counts as one site's stock when availability is worked out per site."""

    site_id: int
    zone_ids: frozenset[int]
    is_default: bool


def is_multi_site(db: Session) -> bool:
    """More than one active site. With one site every figure stays global, as before sites existed."""
    return int(db.scalar(select(func.count()).select_from(Site).where(Site.is_active.is_(True))) or 0) > 1


def site_scope(db: Session, site_id: int | None) -> SiteScope | None:
    """The scope to count one site's stock in, or None to count everything (no site asked for, or one site)."""
    if site_id is None or not is_multi_site(db):
        return None
    site = db.get(Site, site_id)
    if site is None:
        raise SiteError("Site not found", 404)
    fallback = default_site(db)
    return SiteScope(
        site_id=site.id,
        zone_ids=frozenset(zone_ids_of_site(db, site.id)),
        is_default=fallback is not None and fallback.id == site.id,
    )


def job_site_id(db: Session, job) -> int | None:
    """The site whose stock supplies a job: its own, else the default site."""
    if job.site_id is not None:
        return job.site_id
    fallback = default_site(db)
    return fallback.id if fallback is not None else None
