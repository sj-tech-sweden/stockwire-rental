"""Read models for the inventory API."""

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import (
    HTTPException,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.finance.conversion import original_purchase_price
from app.domain.cases.settings import get_date_buffers
from app.domain.crew.models import CrewMember
from app.domain.crew.schemas import to_crew_summary
from app.domain.customers.models import Company
from app.domain.inventory import bulk_stock, stock_owners
from app.domain.inventory.availability import (
    MissingProductsError,
    calculate_product_availability,
)
from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    DeviceMaintenanceSchedule,
    InventoryAuditLog,
    InventoryCategory,
    Product,
    ProductAccessory,
    ProductComponent,
    ProductSupplier,
    Zone,
)
from app.domain.inventory.schemas import (
    BulkJobOutRead,
    BulkZoneLevelRead,
    DefectReportRead,
    DeviceMaintenanceRead,
    DeviceRead,
    InventoryAuditRead,
    InventoryCategoryTreeRead,
    MaintenanceScheduleRead,
    ProductAccessoryRead,
    ProductComponentRead,
    ProductRead,
    ProductStockRead,
    ProductSupplierRead,
    ZoneTreeRead,
)
from app.domain.inventory.sites import SiteError
from app.domain.jobs.models import Job


def _coerce_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        quantized = Decimal(text).quantize(Decimal("0.01"))
        if not quantized.is_finite():
            return None
        return quantized
    except (InvalidOperation, ValueError):
        return None


def _calculate_product_availability(
    product_ids: list[int],
    start_date: date,
    end_date: date,
    db: Session,
    site_id: int | None = None,
) -> list[dict[str, int | date]]:
    try:
        return calculate_product_availability(
            db,
            product_ids,
            start_date,
            end_date,
            buffers=get_date_buffers(db),
            site_id=site_id,
        )
    except MissingProductsError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SiteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _bulk_levels_read(db: Session, product: Product) -> list[BulkZoneLevelRead]:
    """The units on the shelf, one row per location. Owners are only listed when units have their own."""
    levels = bulk_stock.levels_for_product(db, product.id)
    zones = {zone.id: zone for zone in db.scalars(select(Zone).where(Zone.id.in_([lvl.zone_id for lvl in levels]))).all()} if levels else {}
    show_owners = bool(stock_owners.products_with_owners(db, [product.id]))
    return [
        BulkZoneLevelRead(
            zone_id=level.zone_id,
            zone_name=zones[level.zone_id].name if level.zone_id in zones else "",
            zone_code=zones[level.zone_id].code if level.zone_id in zones else None,
            on_hand=int(level.on_hand),
            owner=stock_owners.owner_reads(
                db, {stock_owners.real_owner(product, level.owner_crew_id): int(level.on_hand)}, product
            )[0]
            if show_owners
            else None,
        )
        for level in levels
    ]


def _build_category_tree(categories: list[InventoryCategory]) -> list[InventoryCategoryTreeRead]:
    children_by_parent: dict[int | None, list[InventoryCategory]] = defaultdict(list)
    for cat in categories:
        children_by_parent[cat.parent_id].append(cat)

    for bucket in children_by_parent.values():
        bucket.sort(key=lambda item: (item.sort_order, item.name.lower()))

    def build_node(cat: InventoryCategory) -> InventoryCategoryTreeRead:
        return InventoryCategoryTreeRead(
            id=cat.id,
            name=cat.name,
            parent_id=cat.parent_id,
            sort_order=cat.sort_order,
            is_active=cat.is_active,
            translations={item.locale: item.name for item in cat.translations},
            children=[build_node(child) for child in children_by_parent.get(cat.id, [])],
        )

    roots = children_by_parent.get(None, [])
    return [build_node(root) for root in roots]


def _build_zone_tree(zones: list[Zone]) -> list[ZoneTreeRead]:
    """The tree of locations that are already sorted."""
    children_by_parent: dict[int | None, list[Zone]] = defaultdict(list)
    for zone in zones:
        children_by_parent[zone.parent_id].append(zone)

    def build_node(zone: Zone) -> ZoneTreeRead:
        return ZoneTreeRead(
            id=zone.id,
            code=zone.code,
            name=zone.name,
            zone_type=zone.zone_type,
            barcode=zone.barcode,
            qr_code=zone.qr_code,
            rfid=zone.rfid,
            parent_id=zone.parent_id,
            sort_order=zone.sort_order,
            is_active=zone.is_active,
            children=[build_node(child) for child in children_by_parent.get(zone.id, [])],
        )

    roots = children_by_parent.get(None, [])
    return [build_node(root) for root in roots]


def _to_schedule_read(schedule: DeviceMaintenanceSchedule) -> MaintenanceScheduleRead:
    return MaintenanceScheduleRead.model_validate(
        {
            "id": schedule.id,
            "maintenance_type": schedule.maintenance_type,
            "interval_mode": schedule.interval_mode,
            "interval_value": schedule.interval_value,
            "scheduled_date": schedule.scheduled_date,
            "notes": schedule.notes,
            "created_at": schedule.created_at,
            "updated_at": schedule.updated_at,
        }
    )


def _to_maintenance_read(db: Session, record: DeviceMaintenance) -> DeviceMaintenanceRead:
    device = db.get(Device, record.device_id)
    product = db.get(Product, device.product_id) if device else None

    return DeviceMaintenanceRead.model_validate(
        {
            "id": record.id,
            "device_id": record.device_id,
            "schedule_id": record.schedule_id,
            "maintenance_type": record.maintenance_type,
            "status": record.status,
            "interval_mode": record.interval_mode,
            "interval_value": record.interval_value,
            "due_usage_hours": record.due_usage_hours,
            "scheduled_date": record.scheduled_date,
            "completed_date": record.completed_date,
            "notes": record.notes,
            "cost": record.cost,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "product_id": product.id if product else None,
            "product_name": product.name if product else None,
            "asset_tag": device.asset_tag if device else None,
        }
    )


def _hydrate_defect_report_read(
    row: DefectReport,
    device: Device | None,
    product: Product | None,
    maintenance: DeviceMaintenance | None,
) -> DefectReportRead:
    return DefectReportRead.model_validate(
        {
            "id": row.id,
            "device_id": row.device_id,
            "maintenance_id": row.maintenance_id,
            "title": row.title,
            "description": row.description,
            "status": row.status,
            "severity": row.severity,
            "created_by_user_id": row.created_by_user_id,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
            "asset_tag": device.asset_tag if device is not None else None,
            "product_id": product.id if product is not None else None,
            "product_name": product.name if product is not None else None,
            "maintenance_type": maintenance.maintenance_type if maintenance is not None else None,
        }
    )


def _to_defect_report_read(db: Session, row: DefectReport) -> DefectReportRead:
    device = db.get(Device, row.device_id)
    product = db.get(Product, device.product_id) if device is not None else None
    maintenance = db.get(DeviceMaintenance, row.maintenance_id) if row.maintenance_id is not None else None
    return _hydrate_defect_report_read(row, device, product, maintenance)


def _to_product_component_read(db: Session, row: ProductComponent, product_cache: dict[int, Product] | None = None) -> ProductComponentRead:
    if product_cache is not None:
        component = product_cache.get(row.component_product_id)
    else:
        component = db.get(Product, row.component_product_id)
    return ProductComponentRead(
        id=row.id,
        parent_product_id=row.parent_product_id,
        component_product_id=row.component_product_id,
        component_sku=component.sku if component else None,
        component_name=component.name if component else None,
        quantity=int(row.quantity or 1),
    )


def _to_product_accessory_read(db: Session, row: ProductAccessory, product_cache: dict[int, Product] | None = None) -> ProductAccessoryRead:
    if product_cache is not None:
        accessory = product_cache.get(row.accessory_product_id)
    else:
        accessory = db.get(Product, row.accessory_product_id)
    return ProductAccessoryRead(
        id=row.id,
        parent_product_id=row.parent_product_id,
        accessory_product_id=row.accessory_product_id,
        accessory_sku=accessory.sku if accessory else None,
        accessory_name=accessory.name if accessory else None,
        quantity=int(row.quantity or 1),
        required=bool(row.required),
    )


def _to_device_read(
    db: Session,
    device: Device,
    device_cache: dict[int, Device] | None = None,
    job_cache: dict[int, dict] | None = None,
    product_cache: dict[int, Product] | None = None,
    crew_cache: dict[int, CrewMember] | None = None,
) -> DeviceRead:
    if device_cache is None:
        device_cache = {}
    if product_cache is None:
        product_cache = {}
    if crew_cache is None:
        crew_cache = {}

    case_asset_tag = None
    if device.case_device_id:
        if device.case_device_id in device_cache:
            case_device = device_cache[device.case_device_id]
        else:
            case_device = db.get(Device, device.case_device_id)
            device_cache[device.case_device_id] = case_device
        case_asset_tag = case_device.asset_tag if case_device else None

    parent_component_asset_tag = None
    if device.parent_component_device_id:
        if device.parent_component_device_id in device_cache:
            comp_device = device_cache[device.parent_component_device_id]
        else:
            comp_device = db.get(Device, device.parent_component_device_id)
            device_cache[device.parent_component_device_id] = comp_device
        parent_component_asset_tag = comp_device.asset_tag if comp_device else None

    current_job_id = device.current_job_id
    current_job_code = None
    if current_job_id is not None:
        if job_cache is not None and current_job_id in job_cache:
            job_info = job_cache[current_job_id]
        else:
            job = db.get(Job, current_job_id)
            job_info = {"job_code": job.job_code if job else None}
            if job_cache is not None:
                job_cache[current_job_id] = job_info
        current_job_code = job_info["job_code"]

    # Effective owner: an explicit device owner overrides the product owner; if
    # neither is set the device is unowned. Mirrors COALESCE(device.owner_crew_id,
    # product.owner_crew_id) at the query layer.
    effective_owner_id = device.owner_crew_id
    if effective_owner_id is not None:
        owner_source = "device"
    else:
        product = product_cache.get(device.product_id) if device.product_id in product_cache else None
        if product is None and device.product_id is not None:
            product = db.get(Product, device.product_id)
            product_cache[device.product_id] = product
        if product is not None and product.owner_crew_id is not None:
            effective_owner_id = product.owner_crew_id
            owner_source = "product"
        else:
            owner_source = "none"

    effective_owner = None
    if effective_owner_id is not None:
        crew_member = crew_cache.get(effective_owner_id) if effective_owner_id in crew_cache else None
        if crew_member is None:
            crew_member = db.get(CrewMember, effective_owner_id)
            crew_cache[effective_owner_id] = crew_member
        if crew_member is not None:
            effective_owner = to_crew_summary(crew_member)

    return DeviceRead.model_validate(
        {
            "id": device.id,
            "product_id": device.product_id,
            "asset_tag": device.asset_tag,
            "serial_number": device.serial_number,
            "barcode": device.barcode,
            "qr_code": device.qr_code,
            "rfid": device.rfid,
            "location_zone_id": device.location_zone_id,
            "case_device_id": device.case_device_id,
            "case_asset_tag": case_asset_tag,
            "map_x": device.map_x,
            "map_y": device.map_y,
            "map_rotation": device.map_rotation,
            "map_z": device.map_z,
            "map_on_device_id": device.map_on_device_id,
            "parent_component_device_id": device.parent_component_device_id,
            "parent_component_asset_tag": parent_component_asset_tag,
            "status": device.status,
            "condition": device.condition,
            "purchase_date": device.purchase_date,
            "purchase_price": device.purchase_price,
            **original_purchase_price(device),
            "purchased_from": device.purchased_from,
            "sold_price": device.sold_price,
            "finance_upto": device.finance_upto,
            "finance_company": device.finance_company,
            "finance_ref": device.finance_ref,
            "pre_prep": device.pre_prep,
            "warranty_end_date": device.warranty_end_date,
            "retire_date": device.retire_date,
            "usage_hours": device.usage_hours,
            "notes": device.notes,
            "created_at": device.created_at,
            "current_job_id": current_job_id,
            "current_job_code": current_job_code,
            "owner_crew_id": device.owner_crew_id,
            "effective_owner": effective_owner,
            "owner_source": owner_source,
        }
    )


def _build_lookup_details(db: Session, device: Device, product: Product | None) -> dict[str, Any]:
    zone = db.get(Zone, device.location_zone_id) if device.location_zone_id else None
    case_device = db.get(Device, device.case_device_id) if device.case_device_id else None
    maintenance_records = list(
        db.scalars(
            select(DeviceMaintenance)
            .where(DeviceMaintenance.device_id == device.id)
            .order_by(DeviceMaintenance.created_at.desc(), DeviceMaintenance.id.desc())
        ).all()
    )

    return {
        "device_details": {
            "id": device.id,
            "product_id": device.product_id,
            "asset_tag": device.asset_tag,
            "serial_number": device.serial_number,
            "barcode": device.barcode,
            "qr_code": device.qr_code,
            "rfid": device.rfid,
            "location_zone_id": device.location_zone_id,
            "location_zone_name": zone.path if zone else None,
            "case_device_id": device.case_device_id,
            "case_asset_tag": case_device.asset_tag if case_device else None,
            "status": device.status,
            "condition": device.condition,
            "purchase_date": device.purchase_date,
            "purchase_price": device.purchase_price,
            **original_purchase_price(device),
            "purchased_from": device.purchased_from,
            "sold_price": device.sold_price,
            "finance_upto": device.finance_upto,
            "finance_company": device.finance_company,
            "finance_ref": device.finance_ref,
            "pre_prep": device.pre_prep,
            "warranty_end_date": device.warranty_end_date,
            "retire_date": device.retire_date,
            "usage_hours": device.usage_hours,
            "notes": device.notes,
            "created_at": device.created_at,
        },
        "product_details": {
            "id": product.id,
            "sku": product.sku,
            "name": product.name,
            "category": product.category,
            "category_id": product.category_id,
            "brand": product.brand,
            "manufacturer": product.manufacturer,
            "product_type": product.product_type,
            "tracking_mode": product.tracking_mode or "serialized",
            "inspect_on_return": bool(product.inspect_on_return),
            "is_rental_product": product.is_rental_product,
            "supplier_name": product.supplier_name,
            "rental_price": product.rental_price,
            "external_source": product.external_source,
            "external_reference": product.external_reference,
            "eventory_available_qty": product.eventory_available_qty,
            "weight_kg": product.weight_kg,
            "height_cm": product.height_cm,
            "width_cm": product.width_cm,
            "depth_cm": product.depth_cm,
            "maintenance_interval_days": product.maintenance_interval_days,
            "power_consumption_watts": product.power_consumption_watts,
            "daily_rate": product.daily_rate,
        } if product else None,
        "location_details": {
            "id": zone.id,
            "code": zone.code,
            "name": zone.name,
            "zone_type": zone.zone_type,
            "parent_id": zone.parent_id,
            "sort_order": zone.sort_order,
            "is_active": zone.is_active,
        } if zone else None,
        "maintenance_details": [
            {
                "id": row.id,
                "maintenance_type": row.maintenance_type,
                "status": row.status,
                "interval_mode": row.interval_mode,
                "interval_value": row.interval_value,
                "due_usage_hours": row.due_usage_hours,
                "scheduled_date": row.scheduled_date,
                "completed_date": row.completed_date,
                "notes": row.notes,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
            for row in maintenance_records
        ],
    }


def _to_inventory_audit_read(db: Session, row: InventoryAuditLog) -> InventoryAuditRead:
    product = db.get(Product, row.product_id) if row.product_id else None
    zone = db.get(Zone, row.zone_id) if row.zone_id else None
    job = db.get(Job, row.job_id) if row.job_id else None

    details = None
    if row.details_json:
        try:
            details = json.loads(row.details_json)
        except json.JSONDecodeError:
            details = {"raw": row.details_json}

    return InventoryAuditRead(
        id=row.id,
        created_at=row.created_at,
        user_id=row.user_id,
        source=row.source,
        action=row.action,
        success=row.success,
        message=row.message,
        scan_code=row.scan_code,
        device_id=row.device_id,
        product_id=row.product_id,
        product_name=product.name if product else None,
        zone_id=row.zone_id,
        zone_name=zone.name if zone else None,
        job_id=row.job_id,
        job_code=job.job_code if job else None,
        details=details,
        message_code=(details or {}).get("message_code"),
        message_params=(details or {}).get("message_params") or {},
    )


def _to_product_read(db: Session, product: Product) -> ProductRead:
    total_devices = db.scalar(select(func.count()).select_from(Device).where(Device.product_id == product.id)) or 0
    in_store_devices = db.scalar(
        select(func.count()).select_from(Device)
        .where(Device.product_id == product.id)
        .where(Device.status.in_(["available", "reserved", "maintenance"]))
    ) or 0
    on_site_devices = db.scalar(
        select(func.count()).select_from(Device)
        .where(Device.product_id == product.id)
        .where(Device.status == "in_use")
    ) or 0
    damaged_devices = db.scalar(
        select(func.count()).select_from(Device)
        .where(Device.product_id == product.id)
        .where(Device.condition == "damaged")
    ) or 0
    on_hand_quantity = out_quantity = 0
    stock_owners = []
    if bulk_stock.is_bulk(product):
        stock_owners = [
            to_crew_summary(db.get(CrewMember, owner_id))
            for owner_id in bulk_stock.own_owners(db, [product.id]).get(product.id, [])
        ]
        on_hand_quantity = bulk_stock.total_on_hand(db, [product.id]).get(product.id, 0)
        out_quantity = bulk_stock.out_totals(db, [product.id]).get(product.id, 0)
    accessories = list(
        db.scalars(
            select(ProductAccessory)
            .where(ProductAccessory.parent_product_id == product.id)
            .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
        ).all()
    )
    components = list(
        db.scalars(
            select(ProductComponent)
            .where(ProductComponent.parent_product_id == product.id)
            .order_by(ProductComponent.id)
        ).all()
    )
    eventory_packlists: list[dict[str, object]] = []
    if product.eventory_packlists_json:
        try:
            parsed = json.loads(product.eventory_packlists_json)
            if isinstance(parsed, list):
                eventory_packlists = [item for item in parsed if isinstance(item, dict)]
        except Exception:
            eventory_packlists = []

    supplier_rows = list(db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product.id)
    ).all())
    suppliers_list = []
    for sr in supplier_rows:
        sup = db.get(Company, sr.supplier_id)
        suppliers_list.append(ProductSupplierRead(
            id=sr.id,
            product_id=sr.product_id,
            supplier_id=sr.supplier_id,
            supplier_name=sup.name if sup else None,
            is_primary=sr.is_primary,
            lead_time_days=sr.lead_time_days,
            unit_cost=sr.unit_cost,
            notes=sr.notes,
            created_at=sr.created_at,
        ))

    owner = None
    if product.owner_crew_id is not None and product.owner is not None:
        owner = to_crew_summary(product.owner)

    return ProductRead.model_validate(
        {
            "id": product.id,
            "sku": product.sku,
            "name": product.name,
            "category": product.category,
            "category_id": product.category_id,
            "brand": product.brand,
            "manufacturer": product.manufacturer,
            "product_type": product.product_type,
            "tracking_mode": product.tracking_mode or "serialized",
            "inspect_on_return": bool(product.inspect_on_return),
            "is_rental_product": product.is_rental_product,
            "supplier_name": product.supplier_name,
            "rental_price": product.rental_price,
            "external_source": product.external_source,
            "external_reference": product.external_reference,
            "barcode": product.barcode,
            "min_stock_level": product.min_stock_level,
            "min_order_qty": product.min_order_qty,
            "crew_skills": product.crew_skills,
            "crew_certifications": product.crew_certifications,
            "crew_rate_type": product.crew_rate_type,
            "crew_hourly_rate": product.crew_hourly_rate,
            "is_public": product.is_public,
            "weight_kg": product.weight_kg,
            "height_cm": product.height_cm,
            "width_cm": product.width_cm,
            "specs": product.specs,
            "depth_cm": product.depth_cm,
            "maintenance_interval_days": product.maintenance_interval_days,
            "power_consumption_watts": product.power_consumption_watts,
            "daily_rate": product.daily_rate,
            "replace_cost": product.replace_cost,
            "eventory_available_qty": product.eventory_available_qty,
            "created_at": product.created_at,
            "total_devices": int(total_devices),
            "in_store_devices": int(in_store_devices),
            "on_site_devices": int(on_site_devices),
            "damaged_devices": int(damaged_devices),
            "on_hand_quantity": int(on_hand_quantity),
            "out_quantity": int(out_quantity),
            "eventory_packlists": eventory_packlists,
            "accessories": [_to_product_accessory_read(db, row) for row in accessories],
            "components": [_to_product_component_read(db, row) for row in components],
            "suppliers": suppliers_list,
            "owner_crew_id": product.owner_crew_id,
            "owner": owner,
            "stock_owners": stock_owners,
        }
    )


def _out_on_jobs_read(db: Session, product: Product) -> list[BulkJobOutRead]:
    """The jobs that units of a bulk product are out on, with whose they are when that differs."""
    show_owners = bool(stock_owners.products_with_owners(db, [product.id]))
    out = bulk_stock.out_by_job(db, product.id)
    jobs = {job.id: job for job in db.scalars(select(Job).where(Job.id.in_(list(out)))).all()} if out else {}
    return [
        BulkJobOutRead(
            job_id=job_id,
            job_code=jobs[job_id].job_code if job_id in jobs else str(job_id),
            job_status=jobs[job_id].status if job_id in jobs else None,
            quantity=quantity,
            owners=bulk_stock.out_owner_reads(db, product, job_id) if show_owners else [],
        )
        for job_id, quantity in sorted(out.items())
    ]


def _product_stock_read(db: Session, product: Product) -> ProductStockRead:
    if not bulk_stock.is_bulk(product):
        return ProductStockRead(product_id=product.id, tracking_mode=product.tracking_mode or "serialized")
    levels = _bulk_levels_read(db, product)
    out_on_jobs = _out_on_jobs_read(db, product)
    return ProductStockRead(
        product_id=product.id,
        tracking_mode=product.tracking_mode,
        consumable=bulk_stock.is_consumable(product),
        on_hand=sum(level.on_hand for level in levels),
        out=sum(row.quantity for row in out_on_jobs),
        levels=levels,
        out_on_jobs=out_on_jobs,
    )
