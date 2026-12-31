"""Finds what the user or the model means by a name, a code or a tag. Used by the assistant's tools."""

from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.assistant.errors import AssistantError
from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import Job


def find_product(query: str, db: Session) -> Product | None:
    value = query.strip()
    if not value:
        return None

    sku_match = db.scalar(select(Product).where(Product.sku == value))
    if sku_match:
        return sku_match

    exact_matches = db.scalars(
        select(Product)
        .where(func.lower(Product.name) == value.lower())
        .order_by(Product.name, Product.sku)
        .limit(2)
    ).all()
    if len(exact_matches) == 1:
        return exact_matches[0]
    if len(exact_matches) > 1:
        raise _ambiguous_product_error(value, exact_matches)

    partial_matches = db.scalars(
        select(Product)
        .where(or_(Product.name.ilike(f"%{value}%"), Product.sku.ilike(f"%{value}%")))
        .order_by(Product.name, Product.sku)
        .limit(6)
    ).all()
    if len(partial_matches) == 1:
        return partial_matches[0]
    if len(partial_matches) > 1:
        raise _ambiguous_product_error(value, partial_matches)
    return None


def _ambiguous_product_error(query: str, products: Sequence[Product]) -> AssistantError:
    examples = ", ".join(
        f"{product.name} (SKU: {product.sku})" for product in products[:5]
    )
    suffix = " and more" if len(products) > 5 else ""
    return AssistantError(
        f"Multiple products match '{query}': {examples}{suffix}. Please specify exact SKU."
    )


def find_job(job_code: str, db: Session) -> Job | None:
    return db.scalar(select(Job).where(Job.job_code == job_code.strip()))


def find_device(identifier: str, db: Session) -> Device | None:
    value = identifier.strip()
    if not value:
        return None
    matches = db.scalars(
        select(Device)
        .where(or_(Device.serial_number == value, Device.asset_tag == value))
        .order_by(Device.id)
        .limit(2)
    ).all()
    if len(matches) > 1:
        raise AssistantError(f"Multiple devices match identifier '{value}'; use the asset tag.")
    return matches[0] if matches else None
