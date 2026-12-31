"""Validation and rules shared by the inventory routes."""


from collections import defaultdict
from collections.abc import Collection

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.domain.inventory import bulk_stock
from app.domain.inventory.device_status import (
    DeviceStatus,
    DeviceStatusError,
    check_initial_status,
    check_transition,
)
from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    InventoryCategory,
    Product,
    Zone,
)
from app.domain.inventory.movements import (
    set_device_status,
)
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.scan_support import _current_job_by_device, _device_label
from app.domain.inventory.schemas import (
    DEFECT_SEVERITIES,
    DEFECT_STATUSES,
    MAINTENANCE_INTERVAL_MODES,
    MAINTENANCE_STATUSES,
    MAINTENANCE_TYPES,
)
from app.domain.jobs.models import Job, JobRequirement, PackedItem


# The order categories and locations are shown in. Moving one must start from the same order.
CATEGORY_ORDER = (InventoryCategory.sort_order, func.lower(InventoryCategory.name), InventoryCategory.id)
ZONE_ORDER = (Zone.sort_order, func.lower(Zone.name), Zone.id)


def _descendant_category_ids(db: Session, root_id: int) -> list[int]:
    categories = db.scalars(select(InventoryCategory)).all()
    children_by_parent: dict[int | None, list[int]] = defaultdict(list)
    for cat in categories:
        children_by_parent[cat.parent_id].append(cat.id)
    ids = [root_id]
    queue = [root_id]
    while queue:
        current = queue.pop()
        for child in children_by_parent.get(current, []):
            ids.append(child)
            queue.append(child)
    return ids


def _validate_parent_assignment(db: Session, category: InventoryCategory, parent_id: int | None) -> None:
    if parent_id == category.id:
        raise HTTPException(status_code=400, detail="Category cannot be its own parent")

    if parent_id is None:
        return

    parent = db.get(InventoryCategory, parent_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Parent category not found")

    current = parent
    while current is not None:
        if current.id == category.id:
            raise HTTPException(status_code=400, detail="Category cannot be moved under its descendant")
        current = current.parent


def _normalize_sibling_sort_orders(db: Session, parent_id: int | None) -> None:
    siblings = list(
        db.scalars(
            select(InventoryCategory)
            .where(InventoryCategory.parent_id == parent_id)
            .order_by(*CATEGORY_ORDER)
        ).all()
    )
    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx


def _validate_product_type(product_type: str | None) -> None:
    if product_type is None:
        return
    allowed = {"equipment", "accessory", "consumable", "case", "rental", "bundle", "crew"}
    if product_type not in allowed:
        raise HTTPException(status_code=400, detail="product_type must be one of: equipment, accessory, consumable, case, rental, bundle, crew")


def _refuse_devices_for_bulk(product: Product) -> None:
    if bulk_stock.is_bulk(product):
        raise ScanError(
            400,
            f"{product.name} is counted by quantity and has no devices",
            "bulk_product_no_devices",
            {"product": product.name},
        )


def _resolve_tracking_mode_or_error(
    db: Session,
    product: Product | None,
    *,
    requested: str | None,
    product_type: str | None,
    is_rental_product: bool | None,
) -> str:
    try:
        return bulk_stock.resolve_tracking_mode(
            db,
            product=product,
            requested=requested,
            product_type=product_type,
            is_rental_product=is_rental_product,
        )
    except bulk_stock.TrackingModeError as exc:
        raise ScanError(exc.status_code, str(exc), exc.code) from exc


def is_inside(db: Session, link: InstrumentedAttribute, target_id: int, device_ids: Collection[int]) -> bool:
    """Whether the target is one of the devices or, following the link upwards, inside one of them."""
    seen: set[int] = set()
    cursor: int | None = target_id
    while cursor is not None and cursor not in seen:
        if cursor in device_ids:
            return True
        seen.add(cursor)
        cursor = db.scalar(select(link).where(Device.id == cursor))
    return False


def _validate_device_product_and_location(db: Session, payload: dict, device_ids: Collection[int] = ()) -> None:
    """Check what a device, or the existing ones in ``device_ids``, would be linked to."""
    if payload.get("product_id") is not None:
        product = db.get(Product, payload["product_id"])
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")
        _refuse_devices_for_bulk(product)

    if payload.get("location_zone_id") is not None:
        zone = db.get(Zone, payload["location_zone_id"])
        if zone is None:
            raise HTTPException(status_code=404, detail="Location not found")

    if payload.get("case_device_id") is not None:
        case_device = db.get(Device, payload["case_device_id"])
        if case_device is None:
            raise HTTPException(status_code=404, detail="Case device not found")
        case_product = db.get(Product, case_device.product_id)
        if case_product is None or case_product.product_type != "case":
            raise HTTPException(status_code=400, detail="case_device_id must point to a device whose product_type is case")
        if is_inside(db, Device.case_device_id, case_device.id, device_ids):
            raise HTTPException(status_code=400, detail="A case cannot be packed in itself or in a case inside it")

    if payload.get("parent_component_device_id") is not None:
        component_device = db.get(Device, payload["parent_component_device_id"])
        if component_device is None:
            raise HTTPException(status_code=404, detail="Component device not found")
        component_product = db.get(Product, component_device.product_id)
        if component_product is None:
            raise HTTPException(status_code=400, detail="Component device has no product")
        if is_inside(db, Device.parent_component_device_id, component_device.id, device_ids):
            raise HTTPException(status_code=400, detail="A device cannot be a component of itself or of its own component")


def _validate_zone_parent_assignment(db: Session, zone: Zone, parent_id: int | None) -> None:
    if parent_id == zone.id:
        raise HTTPException(status_code=400, detail="Location cannot be its own parent")

    if parent_id is None:
        return

    parent = db.get(Zone, parent_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Parent location not found")

    current = parent
    while current is not None:
        if current.id == zone.id:
            raise HTTPException(status_code=400, detail="Location cannot be moved under its descendant")
        current = current.parent


def _validate_maintenance_status(status: str) -> None:
    if status not in MAINTENANCE_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of: {', '.join(MAINTENANCE_STATUSES)}")


def _validate_maintenance_type(maintenance_type: str) -> None:
    if maintenance_type not in MAINTENANCE_TYPES:
        raise HTTPException(status_code=400, detail=f"maintenance_type must be one of: {', '.join(MAINTENANCE_TYPES)}")


def _validate_maintenance_interval_mode(interval_mode: str) -> None:
    if interval_mode not in MAINTENANCE_INTERVAL_MODES:
        raise HTTPException(status_code=400, detail=f"interval_mode must be one of: {', '.join(MAINTENANCE_INTERVAL_MODES)}")


def _validate_maintenance_payload(db: Session, payload: dict) -> None:
    if payload.get("device_id") is not None:
        device = db.get(Device, payload["device_id"])
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")

    if payload.get("status") is not None:
        _validate_maintenance_status(payload["status"])
    if payload.get("maintenance_type") is not None:
        _validate_maintenance_type(payload["maintenance_type"])
    if payload.get("interval_mode") is not None:
        _validate_maintenance_interval_mode(payload["interval_mode"])


def _validate_defect_status(status: str) -> None:
    if status not in DEFECT_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of: {', '.join(DEFECT_STATUSES)}")


def _validate_defect_severity(severity: str) -> None:
    if severity not in DEFECT_SEVERITIES:
        raise HTTPException(status_code=400, detail=f"severity must be one of: {', '.join(DEFECT_SEVERITIES)}")


RESOLVED_DEFECT_STATUSES = {"resolved", "closed"}


def _update_device_on_defect_change(db: Session, device_id: int) -> None:
    device = db.get(Device, device_id)
    if device is None:
        return
    db.flush()
    open_count = db.scalar(
        select(func.count()).select_from(DefectReport).where(
            DefectReport.device_id == device_id,
            DefectReport.status.notin_(RESOLVED_DEFECT_STATUSES),
        )
    )
    if open_count and open_count > 0:
        device.condition = "damaged"
        # A device out on a job stays out until it is scanned in; scanning owns
        # that status. A retired, sold or missing device keeps its status too.
        if device.status in (DeviceStatus.AVAILABLE, DeviceStatus.RESERVED, DeviceStatus.QUARANTINE):
            set_device_status(db, device, DeviceStatus.MAINTENANCE)
    else:
        device.condition = "good"
        if device.status == DeviceStatus.MAINTENANCE:
            set_device_status(db, device, DeviceStatus.AVAILABLE)
    db.add(device)


def _validate_defect_report_payload(db: Session, payload: dict) -> None:
    if payload.get("device_id") is not None:
        device = db.get(Device, payload["device_id"])
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")

    maintenance_id = payload.get("maintenance_id")
    if maintenance_id is not None:
        maintenance = db.get(DeviceMaintenance, maintenance_id)
        if maintenance is None:
            raise HTTPException(status_code=404, detail="Maintenance record not found")
        if payload.get("device_id") is not None and maintenance.device_id != payload["device_id"]:
            raise HTTPException(status_code=400, detail="maintenance_id does not belong to device_id")

    if payload.get("status") is not None:
        _validate_defect_status(payload["status"])
    if payload.get("severity") is not None:
        _validate_defect_severity(payload["severity"])
    if payload.get("title") is not None and not str(payload["title"]).strip():
        raise HTTPException(status_code=400, detail="title is required")


def _normalize_defect_report_text_fields(payload: dict) -> None:
    if "title" in payload and payload["title"] is not None:
        payload["title"] = str(payload["title"]).strip()
    if "description" in payload:
        description = payload["description"]
        payload["description"] = (str(description).strip() or None) if description is not None else None


def _refuse_product_out_on_jobs(db: Session, product: Product) -> None:
    """Deleting a product also removes its devices and job lines: refuse while
    any of them is out on a job, or the jobs lose track of what to scan back in."""
    _refuse_devices_out_on_job(db, list(db.scalars(select(Device).where(Device.product_id == product.id)).all()))
    units_out = db.scalar(
        select(func.coalesce(func.sum(JobRequirement.quantity_picked), 0)).where(JobRequirement.product_id == product.id)
    )
    if units_out:
        raise HTTPException(
            status_code=409,
            detail=f"{units_out} units of {product.sku or product.name} are still out on jobs; scan them in first",
        )
    packed = db.scalar(
        select(func.coalesce(func.sum(PackedItem.quantity), 0)).where(
            PackedItem.product_id == product.id, PackedItem.state != "taken"
        )
    )
    if packed:
        raise HTTPException(
            status_code=409,
            detail=f"{packed} units of {product.sku or product.name} are packed for a job; unpack them first",
        )


def _initial_status_or_409(value: str | DeviceStatus | None) -> DeviceStatus:
    try:
        return check_initial_status(value)
    except DeviceStatusError as exc:
        raise HTTPException(status_code=409, detail=exc.detail) from None


def _check_transition_or_409(device: Device, target: str | DeviceStatus) -> None:
    try:
        check_transition(device.status, target)
    except DeviceStatusError as exc:
        raise HTTPException(status_code=409, detail=f"{_device_label(device)}: {exc.detail}") from None


def _refuse_devices_out_on_job(db: Session, devices: list[Device]) -> None:
    """Refuse a change that would strand devices currently scanned out to a job."""
    current_jobs = _current_job_by_device(db, [device.id for device in devices])
    out = [device for device in devices if device.id in current_jobs]
    if not out:
        return
    if len(out) == 1:
        job = db.get(Job, current_jobs[out[0].id])
        job_code = job.job_code if job else current_jobs[out[0].id]
        detail = f"{_device_label(out[0])} is out on job {job_code}; scan it in first"
    else:
        labels = ", ".join(_device_label(device) for device in out[:5])
        more = f" and {len(out) - 5} more" if len(out) > 5 else ""
        detail = f"{len(out)} devices are out on a job ({labels}{more}); scan them in first"
    raise HTTPException(status_code=409, detail=detail)


def _normalize_zone_sibling_sort_orders(db: Session, parent_id: int | None) -> None:
    siblings = list(
        db.scalars(
            select(Zone)
            .where(Zone.parent_id == parent_id)
            .order_by(*ZONE_ORDER)
        ).all()
    )
    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx


def _generate_next_product_sku(db: Session, prefix: str = "PRD-") -> str:
    existing_skus = db.scalars(select(Product.sku).where(Product.sku.like(f"{prefix}%"))).all()
    max_number = 0
    width = 4

    for sku in existing_skus:
        if not sku:
            continue
        suffix = str(sku)[len(prefix):]
        if not suffix.isdigit():
            continue
        max_number = max(max_number, int(suffix))
        width = max(width, len(suffix))

    return f"{prefix}{max_number + 1:0{width}d}"


def _generate_asset_tag(db: Session, product: Product | None = None, preferred_prefix: str | None = None) -> str:
    base_prefix = preferred_prefix or (product.sku if product is not None else None) or "ASSET"
    prefix = base_prefix.strip().upper()
    prefix = prefix.rstrip("-")
    if not prefix:
        prefix = "ASSET"

    existing_tags = list(
        db.scalars(select(Device.asset_tag).where(Device.asset_tag.like(f"{prefix}-%"))).all()
    )

    max_idx = 0
    for tag in existing_tags:
        if not tag:
            continue
        suffix = str(tag).rsplit("-", 1)
        if len(suffix) == 2 and suffix[1].isdigit():
            max_idx = max(max_idx, int(suffix[1]))

    next_idx = max_idx + 1
    while True:
        candidate = f"{prefix}-{next_idx:03d}"
        exists = db.scalar(select(Device.id).where(Device.asset_tag == candidate))
        if not exists:
            return candidate
        next_idx += 1
