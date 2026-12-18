"""Finding what a scanned code is: a device, or a sub-rental product."""



from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.integrations.models import ExternalLink
from app.domain.inventory.models import (
    Device,
    Product,
)
from app.domain.inventory.schemas import (
    ScanCandidate,
)


def _find_device_by_scan_code(db: Session, scan_code: str) -> Device | None:
    code = (scan_code or "").strip()
    if not code:
        return None
    # Asset tags are unique; the other codes are not (serial numbers repeat
    # across manufacturers, imports only dedupe per product). Never act on an
    # arbitrary one of several matches: that scans the wrong device out or in.
    by_tag = db.scalar(select(Device).where(Device.asset_tag == code))
    if by_tag is not None:
        return by_tag
    matches = db.scalars(
        select(Device)
        .where(
            (Device.barcode == code)
            | (Device.qr_code == code)
            | (Device.rfid == code)
            | (Device.serial_number == code)
        )
        .order_by(Device.id)
        .limit(5)
    ).all()
    if len(matches) > 1:
        tags = ", ".join(device.asset_tag for device in matches)
        raise AmbiguousScanCodeError(
            f"Code {code} matches several devices ({tags}); choose one or scan its asset tag",
            matches,
        )
    return matches[0] if matches else None


class AmbiguousScanCodeError(ValueError):
    """A scanned code that is not an asset tag matched more than one device."""

    def __init__(self, message: str, devices: list[Device]):
        super().__init__(message)
        self.devices = devices


def _scan_candidates(db: Session, devices: list[Device]) -> list[ScanCandidate]:
    names = {
        product.id: product.name
        for product in db.scalars(select(Product).where(Product.id.in_({d.product_id for d in devices}))).all()
    }
    return [
        ScanCandidate(device_id=d.id, asset_tag=d.asset_tag, product_name=names.get(d.product_id), status=d.status)
        for d in devices
    ]


def _find_rental_product_by_scan_code(db: Session, scan_code: str) -> Product | None:
    code = (scan_code or "").strip()
    if not code:
        return None
    normalized = code.upper()

    return db.scalar(
        select(Product)
        .where(
            (Product.is_rental_product.is_(True))
            | (Product.product_type == "rental")
        )
        .where(
            (func.upper(Product.sku) == normalized)
            | Product.id.in_(
                select(ExternalLink.entity_id).where(
                    ExternalLink.entity_type == "product",
                    # The id itself, or the old "instance:id" form of an Eventory/partner reference.
                    (func.upper(ExternalLink.external_id) == normalized)
                    | (func.upper(ExternalLink.instance_id + ":" + ExternalLink.external_id) == normalized),
                )
            )
        )
    )


def _rental_scan_balance(product: Product) -> dict[str, int]:
    return {"on_hand": int(product.rental_on_hand or 0)}
