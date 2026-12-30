"""Whose the units of a bulk product are.

Like a device, bulk stock can have its own owner and otherwise follows its product: an
``owner_crew_id`` of None on a stock level, a movement, a packed transfer item or a follow-up
means "the product's owner", also after the product gets another owner. The *stored* owner is that
column; the *real* owner is the crew member it stands for, or None when nobody is set.

In a request, ``owner_crew_id`` is a real owner, ``PRODUCT_OWNER`` (0) is the product's own owner
(also when it has none), and None means that nobody chose one.
"""

from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.crew.models import CrewMember
from app.domain.inventory.models import Product, StockMovement
from app.domain.inventory.scan_errors import ScanError
from app.domain.jobs.models import Job

PRODUCT_OWNER = 0


def real_owner(product: Product, stored: int | None) -> int | None:
    return stored if stored is not None else product.owner_crew_id


def chosen_owner(product: Product, owner: int) -> int | None:
    """The real owner a request means. Only call it when one was chosen."""
    return owner if owner != PRODUCT_OWNER else product.owner_crew_id


def stored_owner(product: Product, real: int | None) -> int | None:
    return None if real == product.owner_crew_id else real


def owner_to_store(db: Session, product: Product, owner: int | None) -> int | None:
    """The owner to store on units that get one now. Without a choice they follow the product."""
    if owner is None:
        return None
    real = chosen_owner(product, owner)
    if real is not None and db.get(CrewMember, real) is None:
        raise ScanError(404, "Owner not found", "bulk_owner_not_found")
    return stored_owner(product, real)


def belongs_to(product: Product, stored: int | None, owner: int | None) -> bool:
    """Whether units are the chosen owner's. Everything matches when nobody chose."""
    return owner is None or real_owner(product, stored) == chosen_owner(product, owner)


def by_real_owner(product: Product, units: Iterable[tuple[int | None, int]]) -> dict[int | None, int]:
    """Add up (stored owner, units) per real owner. Owners without units are left out."""
    totals: dict[int | None, int] = defaultdict(int)
    for stored, quantity in units:
        if quantity > 0:
            totals[real_owner(product, stored)] += int(quantity)
    return dict(totals)


def require_choice(product: Product, units: Iterable[tuple[int | None, int]], owner: int | None) -> None:
    """Refuse to guess whose units are meant when they are several owners'."""
    if owner is None and len(by_real_owner(product, units)) > 1:
        raise ScanError(
            400,
            f"Several owners have {product.name} here; choose whose it is",
            "bulk_owner_required",
            {"product": product.name},
        )


def _job_owner_crew_ids(db: Session, job: Job | None) -> set[int]:
    if job is None or job.owner_id is None:
        return set()
    return set(db.scalars(select(CrewMember.id).where(CrewMember.user_id == job.owner_id)).all())


def owner_ranks(
    db: Session, product: Product, units: Iterable[tuple[int | None, int]], job: Job | None = None
) -> dict[int | None, int]:
    """Whose units to use first when nobody chose, as real owner -> place in the order.

    The job's owner, then the product's own owner, then the owners with the most units.
    """
    job_owners = _job_owner_crew_ids(db, job)
    totals = by_real_owner(product, units)

    def key(real: int | None) -> tuple:
        first = 0 if real in job_owners else 1 if real == product.owner_crew_id else 2
        return first, -totals[real], real or 0

    return {real: place for place, real in enumerate(sorted(totals, key=key))}


def products_with_owners(db: Session, product_ids: Iterable[int]) -> set[int]:
    """Products that have or had units with an owner of their own. Only these show owners."""
    ids = set(product_ids)
    if not ids:
        return set()
    return set(
        db.scalars(
            select(StockMovement.product_id)
            .where(StockMovement.product_id.in_(ids), StockMovement.owner_crew_id.is_not(None))
            .distinct()
        ).all()
    )


def owner_names(db: Session, owner_ids: Iterable[int | None]) -> dict[int, str]:
    ids = {owner_id for owner_id in owner_ids if owner_id is not None}
    if not ids:
        return {}
    return {member.id: member.name for member in db.scalars(select(CrewMember).where(CrewMember.id.in_(ids))).all()}


def owner_reads(db: Session, totals: dict[int | None, int], product: Product) -> list[dict]:
    """Units per real owner, for a client: the owner with the most first."""
    names = owner_names(db, totals)
    rows = [
        {
            "owner_crew_id": real,
            "owner_name": names.get(real) if real is not None else None,
            "is_product_owner": real == product.owner_crew_id,
            "quantity": quantity,
        }
        for real, quantity in totals.items()
    ]
    return sorted(rows, key=lambda row: (-row["quantity"], row["owner_name"] or ""))
