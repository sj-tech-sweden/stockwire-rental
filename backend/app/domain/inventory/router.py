import json
import re
from difflib import SequenceMatcher
from typing import Any
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from collections import defaultdict

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from fastapi import UploadFile, File, Query
from sqlalchemy import Integer, cast, event, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError

from app.api.pagination import PaginationParams, PaginatedResponse, paginate_query
from app.db.session import get_db
from app.config import settings
from app.domain.auth.deps import get_current_user, require_admin, require_editor
from app.domain.auth.models import User
from app.domain.audit.service import record_activity
from app.domain.inventory.models import (
    CategoryTranslation,
    DefectComment,
    DefectReport,
    Device,
    DeviceMaintenance,
    DeviceMaintenanceSchedule,
    InventoryAuditLog,
    InventoryCategory,
    MaintenanceComment,
    Product,
    ProductAccessory,
    ProductComponent,
    ProductSupplier,
    StockMovement,
    VendorProduct,
    Zone,
)
from app.domain.inventory.availability import (
    MissingProductsError,
    accepted_subrental_quantity,
    availability_by_site,
    calculate_product_availability,
)
from app.domain.jobs.models import Job, JobRequirement
from app.domain.crew.models import CrewMember
from app.domain.crew.schemas import to_crew_summary
from app.domain.customers.models import Company
from app.domain.custom_fields.models import CustomFieldDefinition, CustomFieldValue
from app.domain.purchasing.models import PurchaseOrder
from app.domain.purchasing.schemas import ManualPOItem
from app.domain.purchasing.service import (
    add_lines_to_po,
    build_purchase_orders,
    OPEN_PO_STATUSES,
    _best_vendor_catalog_match,
)
from app.domain.settings.models import AppSetting
from app.domain.cases.settings import get_date_buffers
from app.domain.settings.schemas import DEFAULT_CATEGORY_PREFILL_PATHS
from app.domain.route_planner.routing import geocode
from app.domain.integrations.eventory.auto_scan import trigger_auto_scan
from app.domain.integrations.links import linked_to, remember_link
from app.domain.integrations.models import ExternalLink
from app.domain.realtime.events import emit_realtime_event
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    record_change,
    track_update,
)
from app.domain.inventory.device_status import (
    DeviceStatus,
    DeviceStatusError,
    check_initial_status,
    check_transition,
)
from app.domain.inventory.movements import (
    current_job_by_device,
    lock_rental_product,
    move_device,
    record_rental_scan,
    scan_device_in,
    scan_device_out,
    set_device_status,
)
from app.domain.inventory import bulk_stock
from app.domain.inventory.sites import SiteError, effective_site_id, job_site_id, settle_zone_site
from app.domain.jobs import returns as job_returns
from app.domain.inventory.scan_errors import ScanError, scan_error_code
from app.domain.inventory.schemas import (
    DeviceCreate,
    DeviceMaintenanceComplete,
    DeviceMaintenanceCreate,
    DeviceMaintenanceBulkUpdateRequest,
    MaintenanceBulkScheduleRequest,
    MaintenanceScheduleBulkUpdateRequest,
    MaintenanceScheduleRead,
    MaintenanceScheduleUpdate,
    BulkDeleteRequest,
    BulkOperationResult,
    DeviceBulkUpdateRequest,
    DefectCommentCreate,
    DefectCommentRead,
    DefectCommentUpdate,
    DefectReportCreate,
    DefectReportRead,
    DefectReportUpdate,
    DefectTimelineEntry,
    MaintenanceCommentCreate,
    MaintenanceCommentRead,
    MaintenanceCommentUpdate,
    DeviceMaintenanceRead,
    DeviceMaintenanceUpdate,
    DeviceRead,
    DeviceUpdate,
    InventoryCategoryCreate,
    InventoryCategoryMove,
    InventoryCategoryRead,
    InventoryCategoryTreeRead,
    InventoryCategoryUpdate,
    CategoryTranslationCreate,
    CategoryTranslationRead,
    CloneProduct,
    InventoryScanRequest,
    InventoryScanResponse,
    BulkCountRequest,
    BulkJobOutRead,
    BulkMoveRequest,
    BulkReceiveRequest,
    BulkZoneLevelRead,
    ConsumableReturnRequest,
    ConsumableReturnResult,
    ConsumableReturnResultLine,
    JobBulkLineRead,
    ProductStockRead,
    ScanCandidate,
    InventoryCheckedOutDeviceRead,
    ProductAccessoryRead,
    ProductAccessoryUpsertRequest,
    ProductComponentRead,
    ProductComponentUpsertRequest,
    InventoryAuditRead,
    ProductCreate,
    ProductDevicesBulkCreate,
    ProductBulkUpdateRequest,
    ProductAvailabilityRead,
    ProductRead,
    OtherSiteHint,
    RentalShortageRead,
    SiteAvailabilityRead,
    EventoryRentalSuggestion,
    ProductSupplierRead,
    ProductSupplierUpsert,
    VendorProductLinkRead,
    ProductReorderRequest,
    ProductUpdate,
    MAINTENANCE_STATUSES,
    DEFECT_SEVERITIES,
    DEFECT_STATUSES,
    MAINTENANCE_INTERVAL_MODES,
    MAINTENANCE_TYPES,
    ZoneCreate,
    ZoneLayoutBatch,
    ZoneLayoutBatchResult,
    ZoneLayoutBulkUpdate,
    ZoneLayoutCreated,
    ZoneLayoutUpdate,
    ZoneMove,
    ZoneRead,
    ZoneTreeRead,
    ZoneUpdate,
    ZoneBulkUpdate,
    GenerateShelvesRequest,
)
 

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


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


@router.get('/import/presets/hirehop')
def get_hirehop_import_preset() -> dict:
    """Return the default HireHop import mapping as a preset for frontend import UI."""
    try:
        import json
        from app.domain.imports.hirehop import DEFAULT_MAPPING_PATH

        if not DEFAULT_MAPPING_PATH.exists():
            return {}
        with open(DEFAULT_MAPPING_PATH, 'r', encoding='utf8') as fh:
            return json.load(fh)
    except Exception:
        return {}



@router.post('/import')
async def import_inventory(
    file: UploadFile = File(...),
    preset: str | None = Query('hirehop'),
    dry_run: bool | None = Query(True),
    update_existing: bool | None = Query(False),
    limit: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    """Upload an inventory file and import it. Supports `preset=hirehop`.

    If `dry_run=true` (default) returns counts and samples without persisting.
    """
    import json
    from app.domain.imports.hirehop import DEFAULT_MAPPING_PATH, process_hirehop_data, load_mapping

    max_upload_bytes = max(1, int(settings.storage_max_upload_mb or 25)) * 1024 * 1024
    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_upload_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds {max_upload_bytes // (1024 * 1024)}MB limit",
            )
        chunks.append(chunk)

    content = b"".join(chunks)
    try:
        data = json.loads(content.decode('utf8'))
    except Exception:
        raise HTTPException(status_code=400, detail='Invalid JSON file')

    if preset != 'hirehop':
        raise HTTPException(status_code=400, detail='Unsupported preset')

    # load default mapping from the app package resource
    try:
        mapping = load_mapping(str(DEFAULT_MAPPING_PATH)) if DEFAULT_MAPPING_PATH.exists() else None
    except Exception:
        mapping = None

    products_out, devices_out = process_hirehop_data(data, mapping=mapping, limit=limit)

    if dry_run:
        return {
            'products': len(products_out),
            'devices': len(devices_out),
            'sample_products': products_out[:10],
            'sample_devices': devices_out[:10],
        }

    # persist products
    created_products = []
    updated_products = []
    source_to_product_id: dict = {}
    for p in products_out:
        src_id = p.get('source_id')
        ext_ref = str(src_id) if src_id is not None else None

        existing = None
        if ext_ref:
            try:
                existing = db.scalar(
                    select(Product).where(linked_to(Product, "product", "hirehop", ext_ref))
                )
            except Exception:
                existing = None

        if existing:
            # update a few useful fields to keep import idempotent
            if p.get('sku'):
                existing.sku = p.get('sku')
            if p.get('title') or p.get('name'):
                existing.name = p.get('title') or p.get('name')
            if str(p.get('is_box') or '').strip().lower() in {'1', 'true', 'yes'}:
                existing.product_type = 'case'
            if p.get('brand') is not None:
                existing.brand = p.get('brand')
            if p.get('manufacturer') is not None:
                existing.manufacturer = p.get('manufacturer')
            if p.get('daily_rate') is not None:
                existing.daily_rate = p.get('daily_rate')
            if p.get('rental_price') is not None:
                existing.rental_price = p.get('rental_price')
            replace_cost = _coerce_decimal(p.get('replace_cost'))
            if replace_cost is not None:
                existing.replace_cost = replace_cost
            if p.get('weight') is not None:
                existing.weight_kg = p.get('weight')
            if p.get('height_cm') is not None:
                existing.height_cm = p.get('height_cm')
            if p.get('width_cm') is not None:
                existing.width_cm = p.get('width_cm')
            if p.get('depth_cm') is not None:
                existing.depth_cm = p.get('depth_cm')
            matched_category = _resolve_hirehop_category(db, p)
            if matched_category is not None:
                existing.category_id = matched_category.id
                existing.category = matched_category.name
            try:
                db.commit()
                db.refresh(existing)
                record_activity(
                    db,
                    user_id=current_user.id,
                    entity_type='product',
                    entity_id=existing.id,
                    action='update',
                    message_format='product_updated',
                    message_params={'sku': existing.sku, 'name': existing.name},
                    details={'sku': existing.sku, 'name': existing.name},
                )
                emit_realtime_event('inventory.updated', {'entity': 'product', 'action': 'update', 'id': existing.id})
                updated_products.append(_to_product_read(db, existing))
                if src_id is not None:
                    source_to_product_id[src_id] = existing.id
            except Exception:
                db.rollback()
        else:
            prod_data = {}
            prod_data['sku'] = p.get('sku') or (f"HH-{src_id}" if src_id is not None else None)
            prod_data['name'] = p.get('title') or p.get('name') or 'Imported product'
            if str(p.get('is_box') or '').strip().lower() in {'1', 'true', 'yes'}:
                prod_data['product_type'] = 'case'
            prod_data['brand'] = p.get('brand')
            prod_data['manufacturer'] = p.get('manufacturer')
            matched_category = _resolve_hirehop_category(db, p)
            if matched_category is not None:
                prod_data['category_id'] = matched_category.id
                prod_data['category'] = matched_category.name
            prod_data['daily_rate'] = p.get('daily_rate') or 0
            prod_data['rental_price'] = p.get('rental_price') or 0
            prod_data['replace_cost'] = _coerce_decimal(p.get('replace_cost'))
            weight = p.get('weight') if p.get('weight') is not None else p.get('weight_kg')
            prod_data['weight_kg'] = weight
            prod_data['height_cm'] = p.get('height_cm')
            prod_data['width_cm'] = p.get('width_cm')
            prod_data['depth_cm'] = p.get('depth_cm')

            product = Product(**{k: v for k, v in prod_data.items() if v is not None})
            db.add(product)
            try:
                db.flush()
                if ext_ref:
                    remember_link(db, "product", product, "hirehop", ext_ref)
                db.commit()
                db.refresh(product)
                record_activity(
                    db,
                    user_id=current_user.id,
                    entity_type='product',
                    entity_id=product.id,
                    action='create',
                    message_format='product_imported',
                    message_params={'sku': product.sku, 'name': product.name},
                    details={'sku': product.sku, 'name': product.name},
                )
                emit_realtime_event('inventory.updated', {'entity': 'product', 'action': 'create', 'id': product.id})
                created_products.append(_to_product_read(db, product))
                if src_id is not None:
                    source_to_product_id[src_id] = product.id
            except Exception:
                db.rollback()

    # persist devices
    created_devices = []
    updated_devices = []
    skipped_devices = 0
    for d in devices_out:
        prod_src = d.get('product_source_id')
        product_id = source_to_product_id.get(prod_src)
        if not product_id:
            skipped_devices += 1
            continue

        # avoid duplicates by HireHop source_serial_id, then serial_number or barcode (scoped to the same product)
        source_serial = d.get('source_serial_id')
        serial = d.get('serial') or d.get('serial_number')
        barcode = d.get('barcode')
        exists_dev = None
        try:
            if source_serial:
                exists_dev = db.scalar(select(Device).where(Device.source_serial_id == str(source_serial), Device.product_id == product_id))
            if not exists_dev and serial:
                exists_dev = db.scalar(select(Device).where(Device.serial_number == serial, Device.product_id == product_id))
            if not exists_dev and barcode:
                exists_dev = db.scalar(select(Device).where(Device.barcode == barcode, Device.product_id == product_id))
        except Exception:
            exists_dev = None

        if exists_dev:
            if update_existing:
                # update fields on existing device
                if serial:
                    exists_dev.serial_number = serial
                if barcode:
                    exists_dev.barcode = barcode
                if source_serial:
                    exists_dev.source_serial_id = str(source_serial)
                if d.get('purchase_date'):
                    try:
                        from datetime import datetime

                        exists_dev.purchase_date = datetime.strptime(str(d.get('purchase_date')), '%Y-%m-%d').date()
                    except Exception:
                        pass
                purchase_price = _coerce_decimal(d.get('purchase_price'))
                if purchase_price is not None:
                    exists_dev.purchase_price = purchase_price
                purchased_from = str(d.get('purchased_from') or '').strip()
                if purchased_from:
                    exists_dev.purchased_from = purchased_from
                sold_price = _coerce_decimal(d.get('sold_price'))
                if sold_price is not None:
                    exists_dev.sold_price = sold_price
                finance_upto = str(d.get('finance_upto') or '').strip()
                if finance_upto:
                    exists_dev.finance_upto = finance_upto
                finance_company = str(d.get('finance_company') or '').strip()
                if finance_company:
                    exists_dev.finance_company = finance_company
                finance_ref = str(d.get('finance_ref') or '').strip()
                if finance_ref:
                    exists_dev.finance_ref = finance_ref
                pre_prep = str(d.get('pre_prep') or '').strip()
                if pre_prep:
                    exists_dev.pre_prep = pre_prep
                if d.get('retire_date'):
                    try:
                        from datetime import datetime

                        exists_dev.retire_date = datetime.strptime(str(d.get('retire_date')), '%Y-%m-%d').date()
                    except Exception:
                        pass
                depot = d.get('depot')
                if depot:
                    zone = db.scalar(select(Zone).where(Zone.code == depot))
                    if zone is None:
                        zone = db.scalar(select(Zone).where(Zone.name == depot))
                    if zone:
                        move_device(db, exists_dev, zone.id)
                try:
                    db.commit()
                    db.refresh(exists_dev)
                    updated_devices.append(_to_device_read(db, exists_dev))
                except Exception:
                    db.rollback()
                    skipped_devices += 1
                continue
            else:
                skipped_devices += 1
                continue

        device_data = {}
        device_data['product_id'] = product_id
        # map fields
        if serial:
            device_data['serial_number'] = serial
        if barcode:
            device_data['barcode'] = barcode
        if d.get('source_serial_id'):
            device_data['source_serial_id'] = str(d.get('source_serial_id'))
        if d.get('purchase_date'):
            try:
                from datetime import datetime

                device_data['purchase_date'] = datetime.strptime(str(d.get('purchase_date')), '%Y-%m-%d').date()
            except Exception:
                pass
        purchase_price = _coerce_decimal(d.get('purchase_price'))
        if purchase_price is not None:
            device_data['purchase_price'] = purchase_price
        if d.get('purchased_from') is not None:
            purchased_from = str(d.get('purchased_from') or '').strip()
            if purchased_from:
                device_data['purchased_from'] = purchased_from
        sold_price = _coerce_decimal(d.get('sold_price'))
        if sold_price is not None:
            device_data['sold_price'] = sold_price
        if d.get('finance_upto') is not None:
            finance_upto = str(d.get('finance_upto') or '').strip()
            if finance_upto:
                device_data['finance_upto'] = finance_upto
        if d.get('finance_company') is not None:
            finance_company = str(d.get('finance_company') or '').strip()
            if finance_company:
                device_data['finance_company'] = finance_company
        if d.get('finance_ref') is not None:
            finance_ref = str(d.get('finance_ref') or '').strip()
            if finance_ref:
                device_data['finance_ref'] = finance_ref
        if d.get('pre_prep') is not None:
            pre_prep = str(d.get('pre_prep') or '').strip()
            if pre_prep:
                device_data['pre_prep'] = pre_prep
        if d.get('retire_date'):
            try:
                from datetime import datetime

                device_data['retire_date'] = datetime.strptime(str(d.get('retire_date')), '%Y-%m-%d').date()
            except Exception:
                pass
        # attempt to resolve depot -> zone id
        depot = d.get('depot')
        if depot:
            zone = db.scalar(select(Zone).where(Zone.code == depot))
            if zone is None:
                zone = db.scalar(select(Zone).where(Zone.name == depot))
            if zone:
                device_data['location_zone_id'] = zone.id

        # A product counted by quantity has no devices; its stock is not imported this way.
        if bulk_stock.is_bulk(db.get(Product, product_id)):
            skipped_devices += 1
            continue

        # ensure asset_tag
        if not device_data.get('asset_tag'):
            product_obj = db.get(Product, product_id)
            device_data['asset_tag'] = _generate_asset_tag(db, product=product_obj)

        device = Device(**device_data)
        db.add(device)
        try:
            db.commit()
            db.refresh(device)
            emit_realtime_event('inventory.updated', {'entity': 'device', 'action': 'create', 'id': device.id})
            created_devices.append(_to_device_read(db, device))
        except Exception:
            db.rollback()
            skipped_devices += 1
            continue

    return {
        'created_products': len(created_products),
        'created_devices': len(created_devices),
        'updated_devices': len(updated_devices),
        'skipped_devices': skipped_devices,
        'products': created_products[:20],
        'devices': created_devices[:20],
        'updated_devices_rows': updated_devices[:20],
    }



@router.post("/locations/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_locations(payload: BulkDeleteRequest, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Zone).where(Zone.id.in_(ids))).all())
    rows_by_id = {row.id: row for row in rows}
    row_ids = [row.id for row in rows]

    linked_device_zone_ids = (
        set(
            db.scalars(
                select(Device.location_zone_id)
                .where(Device.location_zone_id.in_(row_ids))
                .group_by(Device.location_zone_id)
            ).all()
        )
        if row_ids
        else set()
    )
    child_parent_ids = (
        set(
            db.scalars(
                select(Zone.parent_id)
                .where(Zone.parent_id.in_(row_ids))
                .where(Zone.id.not_in(row_ids))
                .group_by(Zone.parent_id)
            ).all()
        )
        if row_ids
        else set()
    )

    def _depth(zone: Zone) -> int:
        depth = 0
        parent_id = zone.parent_id
        seen: set[int] = set()
        while parent_id is not None and parent_id in rows_by_id and parent_id not in seen:
            seen.add(parent_id)
            depth += 1
            parent_id = rows_by_id[parent_id].parent_id
        return depth

    rows.sort(key=_depth, reverse=True)

    # A location still holding bulk stock keeps it; count it out or move it first.
    linked_device_zone_ids |= bulk_stock.zone_holds_bulk_stock(db, row_ids)

    deleted = 0
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        if row.id in linked_device_zone_ids:
            skipped += 1
            continue
        if row.id in child_parent_ids:
            skipped += 1
            continue
        db.delete(row)
        deleted += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to bulk delete locations due to linked records") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to bulk delete locations") from exc
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "bulk_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, str]:
    return {"module": "inventory", "status": "scaffolded"}


@router.get("/categories", response_model=list[InventoryCategoryRead])
def list_categories(db: Session = Depends(get_db)) -> list[InventoryCategory]:
    return list(
        db.scalars(
            select(InventoryCategory).order_by(
                InventoryCategory.parent_id,
                InventoryCategory.sort_order,
                InventoryCategory.name,
            )
        ).all()
    )


@router.get("/categories/tree", response_model=list[InventoryCategoryTreeRead])
def list_categories_tree(db: Session = Depends(get_db)) -> list[InventoryCategoryTreeRead]:
    categories = list(
        db.scalars(
            select(InventoryCategory).order_by(
                InventoryCategory.parent_id,
                InventoryCategory.sort_order,
                InventoryCategory.name,
            )
        ).all()
    )
    return _build_category_tree(categories)


@router.post("/categories", response_model=InventoryCategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: InventoryCategoryCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InventoryCategory:
    if payload.parent_id is not None:
        parent = db.get(InventoryCategory, payload.parent_id)
        if parent is None:
            raise HTTPException(status_code=404, detail="Parent category not found")

    category = InventoryCategory(**payload.model_dump())
    db.add(category)
    db.commit()
    db.refresh(category)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "create", "id": category.id})
    return category


@router.put("/categories/{category_id}", response_model=InventoryCategoryRead)
def update_category(
    category_id: int,
    payload: InventoryCategoryUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InventoryCategory:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    updates = payload.model_dump(exclude_unset=True)

    if "parent_id" in updates:
        parent_id = updates["parent_id"]
        _validate_parent_assignment(db, category, parent_id)

    for key, value in updates.items():
        setattr(category, key, value)

    db.commit()
    db.refresh(category)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})
    return category


@router.post("/categories/{category_id}/move", response_model=InventoryCategoryRead)
def move_category(
    category_id: int,
    payload: InventoryCategoryMove,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InventoryCategory:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    target_parent_id = payload.parent_id
    _validate_parent_assignment(db, category, target_parent_id)

    before_category = None
    if payload.before_id is not None:
        before_category = db.get(InventoryCategory, payload.before_id)
        if before_category is None:
            raise HTTPException(status_code=404, detail="before_id category not found")
        if before_category.parent_id != target_parent_id:
            raise HTTPException(status_code=400, detail="before_id must have the same parent as move target")

    old_parent_id = category.parent_id
    category.parent_id = target_parent_id

    sibling_query = (
        select(InventoryCategory)
        .where(InventoryCategory.parent_id == target_parent_id)
        .where(InventoryCategory.id != category.id)
        .order_by(InventoryCategory.sort_order, InventoryCategory.id)
    )
    siblings = list(db.scalars(sibling_query).all())

    insert_index = len(siblings)
    if before_category is not None:
        for i, sibling in enumerate(siblings):
            if sibling.id == before_category.id:
                insert_index = i
                break
    siblings.insert(insert_index, category)

    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx

    _normalize_sibling_sort_orders(db, old_parent_id)
    if old_parent_id != target_parent_id:
        _normalize_sibling_sort_orders(db, target_parent_id)

    db.commit()
    db.refresh(category)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "move", "id": category_id})
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> None:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    has_children = db.scalar(
        select(func.count()).select_from(InventoryCategory).where(InventoryCategory.parent_id == category_id)
    )
    if has_children and has_children > 0:
        raise HTTPException(status_code=409, detail="Category has children and cannot be deleted")

    products_using = db.scalar(
        select(func.count()).select_from(Product).where(Product.category_id == category_id)
    )
    if products_using and products_using > 0:
        raise HTTPException(status_code=409, detail="Category is used by products")

    db.delete(category)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "delete", "id": category_id})
    return None


@router.get("/categories/{category_id}/translations", response_model=list[CategoryTranslationRead])
def list_category_translations(
    category_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[CategoryTranslationRead]:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    translations = db.scalars(
        select(CategoryTranslation).where(CategoryTranslation.category_id == category_id)
    ).all()
    return [CategoryTranslationRead.model_validate(t) for t in translations]


@router.post("/categories/{category_id}/translations", response_model=CategoryTranslationRead, status_code=status.HTTP_201_CREATED)
def create_category_translation(
    category_id: int,
    payload: CategoryTranslationCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> CategoryTranslationRead:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    existing = db.scalar(
        select(CategoryTranslation).where(
            CategoryTranslation.category_id == category_id,
            CategoryTranslation.locale == payload.locale,
        )
    )
    if existing:
        existing.name = payload.name
        db.commit()
        db.refresh(existing)
        emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})
        return CategoryTranslationRead.model_validate(existing)
    translation = CategoryTranslation(
        category_id=category_id,
        locale=payload.locale,
        name=payload.name,
    )
    db.add(translation)
    db.commit()
    db.refresh(translation)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})
    return CategoryTranslationRead.model_validate(translation)


@router.delete("/categories/{category_id}/translations/{translation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category_translation(
    category_id: int,
    translation_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> None:
    translation = db.get(CategoryTranslation, translation_id)
    if translation is None or translation.category_id != category_id:
        raise HTTPException(status_code=404, detail="Translation not found")
    db.delete(translation)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})


@router.post("/categories/prefill", response_model=list[InventoryCategoryRead])
def prefill_categories(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[InventoryCategory]:
    defaults = _get_category_prefill_paths(db)

    for path in defaults:
        parent_id: int | None = None
        for depth, name in enumerate(path):
            existing = db.scalar(
                select(InventoryCategory)
                .where(InventoryCategory.parent_id == parent_id)
                .where(func.lower(InventoryCategory.name) == name.lower())
            )
            if existing is None:
                existing = InventoryCategory(name=name, parent_id=parent_id, sort_order=depth)
                db.add(existing)
                db.flush()
            parent_id = existing.id

    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "prefill", "id": None})
    return list_categories(db)


def _get_category_prefill_paths(db: Session) -> list[list[str]]:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == "inventory.category_prefill_paths"))
    if setting is None or not setting.value_json:
        return [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]

    try:
        raw = json.loads(setting.value_json)
    except Exception:
        return [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]

    if not isinstance(raw, list):
        return [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]

    paths: list[list[str]] = []
    for item in raw:
        if not isinstance(item, list):
            continue
        parts = [str(part or "").strip() for part in item]
        parts = [part for part in parts if part]
        if parts:
            paths.append(parts)
    return paths or [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]


def _find_category_by_path(db: Session, path: list[str] | None) -> InventoryCategory | None:
    if not path:
        return None

    parent_id: int | None = None
    current: InventoryCategory | None = None
    for name in path:
        part = str(name or '').strip()
        if not part:
            return None
        current = db.scalar(
            select(InventoryCategory)
            .where(InventoryCategory.parent_id == parent_id)
            .where(func.lower(InventoryCategory.name) == part.lower())
        )
        if current is None:
            return None
        parent_id = current.id
    return current


def _resolve_hirehop_category(db: Session, product_data: dict[str, Any]) -> InventoryCategory | None:
    # Cases are the one safe special-case mapping worth applying automatically.
    is_box = str(product_data.get('is_box') or '').strip().lower() in {'1', 'true', 'yes'}
    if is_box:
        return _find_category_by_path(db, ['Accessories', 'Cases']) or _find_category_by_path(db, ['Cases'])

    category_path = product_data.get('category_path')
    if isinstance(category_path, list):
        return _find_category_by_path(db, [str(part) for part in category_path])

    return None


CABLE_SPEC_KEYS = ["cable_type", "connector_a", "connector_b", "length_m", "cable_area_mm2", "is_balanced"]


@router.post("/products/specs/migrate-cable-custom-fields", summary="Migrate cable custom fields into the specs JSON column")
def migrate_cable_custom_fields_to_specs(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    """Move the shipped cable custom-field values onto each product's ``specs``
    JSON column (grouped), then deactivate the old cable custom-field
    definitions so they are no longer shown as ad-hoc custom fields."""
    defs = (
        db.execute(
            select(CustomFieldDefinition).where(
                CustomFieldDefinition.entity_type == "product",
                CustomFieldDefinition.key.in_(CABLE_SPEC_KEYS),
            )
        )
        .scalars()
        .all()
    )
    if not defs:
        return {"migrated_products": 0, "deactivated_definitions": 0, "note": "no cable definitions found"}

    def_key_type = {d.key: d.value_type for d in defs}
    def_id_to_key = {d.id: d.key for d in defs}
    def_ids = list(def_id_to_key.keys())

    values = (
        db.execute(
            select(CustomFieldValue).where(
                CustomFieldValue.entity_type == "product",
                CustomFieldValue.field_definition_id.in_(def_ids),
            )
        )
        .scalars()
        .all()
    )

    # Group values by product id, coercing to the spec value type.
    by_product: dict[int, dict[str, Any]] = defaultdict(dict)
    for v in values:
        key = def_id_to_key.get(v.field_definition_id)
        if not key or v.value_text is None:
            continue
        raw = v.value_text
        if def_key_type.get(key) == "number":
            try:
                raw = float(raw)
            except (TypeError, ValueError):
                continue
        elif def_key_type.get(key) == "boolean":
            raw = str(raw).strip().lower() in ("true", "1", "yes", "y")
        by_product[v.entity_id][key] = raw

    migrated = 0
    for product_id, spec_updates in by_product.items():
        product = db.get(Product, product_id)
        if not product:
            continue
        specs = dict(product.specs or {})
        changed = False
        for k, val in spec_updates.items():
            if specs.get(k) != val:
                specs[k] = val
                changed = True
        if changed:
            product.specs = specs
            migrated += 1

    db.flush()

    for d in defs:
        d.is_active = False
    db.flush()

    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": None})
    return {
        "migrated_products": migrated,
        "deactivated_definitions": len(defs),
        "migrated_keys": CABLE_SPEC_KEYS,
    }


@router.get("/products", response_model=PaginatedResponse[ProductRead])
def list_products(
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
    search: str | None = Query(None, description="Filter by product name or SKU"),
    exclude_rental: bool = Query(False, description="Exclude rental products from the result"),
    brand: str | None = Query(None, description="Filter by brand (exact, case-insensitive)"),
    manufacturer: str | None = Query(None, description="Filter by manufacturer (exact, case-insensitive)"),
    category: str | None = Query(None, description="Filter by category (exact)"),
    category_id: int | None = Query(None, description="Filter by product category tree node id (includes descendants)"),
    min_inputs: int | None = Query(None, description="Minimum mixer input count (from specs.inputs)"),
    min_outputs: int | None = Query(None, description="Minimum mixer output/bus count (from specs.outputs)"),
    mixer_architecture: str | None = Query(None, description="Filter by mixer architecture (from specs.mixer.architecture)"),
    min_bus_slots: int | None = Query(None, description="Minimum bus-pool slot count (from specs.mixer.bus_pool.total_slots)"),
    owner_crew_id: int | None = Query(None, description="Filter by default owner (crew member)"),
    ids: str | None = Query(None, description="Comma-separated product ids; refresh only these products"),
) -> PaginatedResponse[ProductRead]:
    stmt = select(Product)
    if ids:
        id_list = [int(part) for part in ids.split(",") if part.strip().isdigit()][:500]
        stmt = stmt.where(Product.id.in_(id_list))
    if exclude_rental:
        stmt = stmt.where(Product.is_rental_product.is_(False))
    if owner_crew_id is not None:
        stmt = stmt.where(Product.owner_crew_id == owner_crew_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.sku.ilike(like)))
    if brand:
        stmt = stmt.where(Product.brand.ilike(brand))
    if manufacturer:
        stmt = stmt.where(Product.manufacturer.ilike(manufacturer))
    if category:
        stmt = stmt.where(Product.category == category)
    if category_id is not None:
        ids = _descendant_category_ids(db, category_id)
        stmt = stmt.where(Product.category_id.in_(ids))
    # Mixer / stagebox I/O suggestion filters (Stagewire): compare against specs
    # JSON counts, accepting either the mixer keys (inputs/outputs) or the
    # stagebox keys (sb_inputs/sb_outputs).
    if min_inputs is not None:
        inputs_expr = cast(
            func.coalesce(Product.specs["inputs"].as_string(), Product.specs["sb_inputs"].as_string()),
            Integer,
        )
        stmt = stmt.where(inputs_expr >= min_inputs)
    if min_outputs is not None:
        outputs_expr = cast(
            func.coalesce(Product.specs["outputs"].as_string(), Product.specs["sb_outputs"].as_string()),
            Integer,
        )
        stmt = stmt.where(outputs_expr >= min_outputs)
    # Digital-console mixer filters (Stagewire): compare against the structured
    # specs.mixer block, which is optional. Products without a mixer block are
    # excluded by these filters (NULL never satisfies an equality / >= check).
    if mixer_architecture is not None:
        arch_expr = func.lower(Product.specs["mixer"]["architecture"].as_string())
        stmt = stmt.where(arch_expr == mixer_architecture.strip().lower())
    if min_bus_slots is not None:
        slots_expr = cast(Product.specs["mixer"]["bus_pool"]["total_slots"].as_string(), Integer)
        stmt = stmt.where(slots_expr >= min_bus_slots)
    stmt = stmt.order_by(Product.id)
    products, total = paginate_query(db, stmt, pagination.skip, pagination.limit)
    if not products:
        return PaginatedResponse(items=[], total=total, skip=pagination.skip, limit=pagination.limit, has_more=False)

    product_ids = [p.id for p in products]

    # Batch-load device counts per product in a single query
    device_count_rows = db.execute(
        select(
            Device.product_id,
            func.count().label("total"),
            func.count().filter(Device.status.in_(["available", "reserved", "maintenance"])).label("in_store"),
            func.count().filter(Device.status == "in_use").label("on_site"),
            func.count().filter(Device.condition == "damaged").label("damaged"),
        )
        .where(Device.product_id.in_(product_ids))
        .group_by(Device.product_id)
    ).all()
    device_counts = {row.product_id: row for row in device_count_rows}
    bulk_ids = [product.id for product in products if bulk_stock.is_bulk(product)]
    bulk_on_hand = bulk_stock.total_on_hand(db, bulk_ids)
    bulk_out = bulk_stock.out_totals(db, bulk_ids)

    # Batch-load all accessories
    all_accessories = list(db.scalars(
        select(ProductAccessory)
        .where(ProductAccessory.parent_product_id.in_(product_ids))
        .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
    ).all())
    accessories_by_product: dict[int, list[ProductAccessory]] = {}
    for acc in all_accessories:
        accessories_by_product.setdefault(acc.parent_product_id, []).append(acc)

    # Batch-load all components
    all_components = list(db.scalars(
        select(ProductComponent)
        .where(ProductComponent.parent_product_id.in_(product_ids))
        .order_by(ProductComponent.id)
    ).all())
    components_by_product: dict[int, list[ProductComponent]] = {}
    for comp in all_components:
        components_by_product.setdefault(comp.parent_product_id, []).append(comp)

    # Batch-load all supplier links
    all_supplier_rows = list(db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id.in_(product_ids))
    ).all())
    suppliers_by_product: dict[int, list[ProductSupplier]] = {}
    for sr in all_supplier_rows:
        suppliers_by_product.setdefault(sr.product_id, []).append(sr)

    # Pre-fetch all referenced products (for accessories/components)
    ref_product_ids = set()
    for acc in all_accessories:
        ref_product_ids.add(acc.accessory_product_id)
    for comp in all_components:
        ref_product_ids.add(comp.component_product_id)
    product_cache: dict[int, Product] = {}
    if ref_product_ids:
        ref_products = db.scalars(select(Product).where(Product.id.in_(ref_product_ids))).all()
        product_cache = {p.id: p for p in ref_products}

    # Pre-fetch all referenced companies (for suppliers)
    supplier_ids = {sr.supplier_id for sr in all_supplier_rows if sr.supplier_id}
    company_cache: dict[int, Company] = {}
    if supplier_ids:
        companies = db.scalars(select(Company).where(Company.id.in_(supplier_ids))).all()
        company_cache = {c.id: c for c in companies}

    # Pre-fetch referenced vendor catalog items (for supplier links)
    vendor_product_ids = {sr.vendor_product_id for sr in all_supplier_rows if sr.vendor_product_id}
    vendor_product_cache: dict[int, VendorProduct] = {}
    if vendor_product_ids:
        vps = db.scalars(select(VendorProduct).where(VendorProduct.id.in_(vendor_product_ids))).all()
        vendor_product_cache = {v.id: v for v in vps}

    results = []
    for product in products:
        counts = device_counts.get(product.id)
        accessories = accessories_by_product.get(product.id, [])
        components = components_by_product.get(product.id, [])
        supplier_rows = suppliers_by_product.get(product.id, [])

        eventory_packlists: list[dict[str, object]] = []
        if product.eventory_packlists_json:
            try:
                parsed = json.loads(product.eventory_packlists_json)
                if isinstance(parsed, list):
                    eventory_packlists = [item for item in parsed if isinstance(item, dict)]
            except Exception:
                eventory_packlists = []

        suppliers_list = []
        for sr in supplier_rows:
            sup = company_cache.get(sr.supplier_id)
            vp = vendor_product_cache.get(sr.vendor_product_id) if sr.vendor_product_id else None
            suppliers_list.append(ProductSupplierRead(
                id=sr.id,
                product_id=sr.product_id,
                supplier_id=sr.supplier_id,
                supplier_name=sup.name if sup else None,
                vendor_product_id=sr.vendor_product_id,
                vendor_product=VendorProductLinkRead.model_validate(vp) if vp else None,
                is_primary=sr.is_primary,
                lead_time_days=sr.lead_time_days,
                unit_cost=sr.unit_cost,
                notes=sr.notes,
                created_at=sr.created_at,
            ))

        results.append(ProductRead.model_validate({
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
            "is_public": product.is_public,
            "is_rental_product": product.is_rental_product,
            "supplier_name": product.supplier_name,
            "rental_price": product.rental_price,
            "external_source": product.external_source,
            "external_reference": product.external_reference,
            "weight_kg": product.weight_kg,
            "height_cm": product.height_cm,
            "width_cm": product.width_cm,
            "depth_cm": product.depth_cm,
            "specs": product.specs,
            "maintenance_interval_days": product.maintenance_interval_days,
            "power_consumption_watts": product.power_consumption_watts,
            "daily_rate": product.daily_rate,
            "replace_cost": product.replace_cost,
            "eventory_available_qty": product.eventory_available_qty,
            "created_at": product.created_at,
            "total_devices": int(counts.total) if counts else 0,
            "in_store_devices": int(counts.in_store) if counts else 0,
            "on_site_devices": int(counts.on_site) if counts else 0,
            "damaged_devices": int(counts.damaged) if counts else 0,
            "on_hand_quantity": bulk_on_hand.get(product.id, 0),
            "out_quantity": bulk_out.get(product.id, 0),
            "eventory_packlists": eventory_packlists,
            "accessories": [_to_product_accessory_read(db, row, product_cache) for row in accessories],
            "components": [_to_product_component_read(db, row, product_cache) for row in components],
            "suppliers": suppliers_list,
        }))

    return PaginatedResponse(
        items=results,
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
        has_more=(pagination.skip + pagination.limit) < total,
    )


@router.get("/products/generate-sku")
def generate_product_sku(db: Session = Depends(get_db), prefix: str = "PRD-") -> dict[str, str]:
    cleaned_prefix = (prefix or "PRD-").strip()
    if not cleaned_prefix:
        cleaned_prefix = "PRD-"
    if len(cleaned_prefix) > 20:
        raise HTTPException(status_code=400, detail="Prefix is too long")
    return {"sku": _generate_next_product_sku(db, cleaned_prefix)}


@router.get("/products/{product_id}/purchase-info")
def product_purchase_info(
    product_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the best purchasable source for a catalog product: its primary
    supplier and the matching vendor catalog item (unit cost + currency).

    Used by the purchase-order builder to prefill a manual line when a user picks
    a product from the catalog.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    suppliers = db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product_id)
    ).all()
    ps = next((s for s in suppliers if s.is_primary), None) or (suppliers[0] if suppliers else None)
    # Prefer any supplier that explicitly links to a vendor catalog item, not
    # just the primary one, so the real price is found even when the linked
    # catalog item sits on a secondary supplier row.
    linked_ps = next((s for s in suppliers if s.vendor_product_id), None)
    if linked_ps is not None and (ps is None or ps.vendor_product_id is None):
        ps = linked_ps

    vps = db.scalars(select(VendorProduct).where(VendorProduct.is_active.is_(True))).all()
    vp = None
    # Prefer the vendor catalog item explicitly linked through ProductSupplier
    # (how scraper-linked products are associated) before falling back to SKU /
    # external reference / name matching.
    if ps and ps.vendor_product_id:
        linked = db.get(VendorProduct, ps.vendor_product_id)
        if linked:
            vp = linked
    if vp is None:
        # Without an explicit supplier link, only inherit a price from a confident
        # SKU / external-reference match — never a coincidental name twin.
        vp = _best_vendor_catalog_match(vps, product, name_match=ps is not None)

    return {
        "product_id": product_id,
        "supplier_id": ps.supplier_id if ps else None,
        "vendor_product_id": vp.id if vp else None,
        "vendor_id": vp.vendor_id if vp else None,
        "unit_cost": vp.unit_cost if vp and vp.unit_cost is not None else (ps.unit_cost if ps else None),
        "currency": vp.currency if vp and vp.currency else None,
        "min_stock_level": product.min_stock_level,
        "min_order_qty": product.min_order_qty,
    }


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


def _eventory_suggestions(
    product: Product,
    candidates: list[Product],
) -> list[EventoryRentalSuggestion]:
    source_name = " ".join(str(product.name or "").casefold().split())
    source_category = " ".join(str(product.category or "").casefold().split())
    ranked: list[tuple[int, float, Product]] = []
    for candidate in candidates:
        candidate_name = " ".join(str(candidate.name or "").casefold().split())
        candidate_category = " ".join(str(candidate.category or "").casefold().split())
        same_category = bool(source_category and source_category == candidate_category)
        name_similarity = SequenceMatcher(None, source_name, candidate_name).ratio()
        if same_category or name_similarity >= 0.5:
            ranked.append((int(same_category), name_similarity, candidate))

    ranked.sort(key=lambda item: (item[0], item[1], item[2].eventory_available_qty), reverse=True)
    return [
        EventoryRentalSuggestion(
            product_id=candidate.id,
            sku=candidate.sku,
            name=candidate.name,
            category=candidate.category or "",
            available_quantity=max(int(candidate.eventory_available_qty or 0), 0),
            external_reference=candidate.external_reference,
            match_reason="same_category" if same_category else "similar_name",
        )
        for same_category, _, candidate in ranked[:3]
    ]


@router.get("/rental-shortages", response_model=list[RentalShortageRead])
def get_rental_shortages(db: Session = Depends(get_db)) -> list[RentalShortageRead]:
    buffers = get_date_buffers(db)
    pre_days = buffers["pre_days"]
    post_days = buffers["post_days"]
    requirement_rows = db.execute(
        select(Job, JobRequirement, Product)
        .join(JobRequirement, JobRequirement.job_id == Job.id)
        .join(Product, Product.id == JobRequirement.product_id)
        .where(
            Job.status.notin_(["cancelled", "completed"]),
            Job.start_date.is_not(None),
            Job.end_date.is_not(None),
            Product.is_rental_product.is_(False),
        )
        .order_by(Job.start_date, Job.id, Product.name)
    ).all()
    eventory_products = list(db.scalars(
        select(Product)
        .where(
            Product.is_rental_product.is_(True),
            linked_to(Product, "product", "eventory", instance_id=None),
        )
        .order_by(Product.name, Product.id)
    ).all())

    requirements_by_job: dict[int, tuple[Job, dict[int, tuple[Product, int]]]] = {}
    for job, requirement, product in requirement_rows:
        if job.start_date is None or job.end_date is None:
            continue
        job_entry = requirements_by_job.setdefault(job.id, (job, {}))
        existing_product, quantity = job_entry[1].get(product.id, (product, 0))
        job_entry[1][product.id] = (
            existing_product,
            quantity + max(int(requirement.quantity_required or 0), 0),
        )

    shortages: list[RentalShortageRead] = []
    for job, grouped_requirements in requirements_by_job.values():
        if job.start_date is None or job.end_date is None:
            continue
        buffered_start = job.start_date - timedelta(days=pre_days)
        buffered_end = job.end_date + timedelta(days=post_days)
        job_site = job_site_id(db, job)
        availability = calculate_product_availability(
            db,
            list(grouped_requirements),
            buffered_start,
            buffered_end,
            buffers=buffers,
            exclude_job_id=job.id,
            site_id=job_site,
        )
        elsewhere = None  # per-site figures, worked out only when this job has a shortage
        availability_by_product = {
            int(item["product_id"]): int(item["available_quantity"])
            for item in availability
        }
        for product_id, (product, required_quantity) in grouped_requirements.items():
            available_quantity = (
                availability_by_product.get(product_id, 0)
                + accepted_subrental_quantity(db, job.id, product_id)
            )
            shortage_quantity = max(required_quantity - available_quantity, 0)
            if shortage_quantity == 0:
                continue
            if elsewhere is None:
                elsewhere = availability_by_site(
                    db, list(grouped_requirements), buffered_start, buffered_end, buffers=buffers, exclude_job_id=job.id
                )
            other_sites = [
                OtherSiteHint(site_id=row["site_id"], site_name=row["site_name"], available_quantity=row["available_quantity"])
                for row in elsewhere.get(product_id, [])
                if row["site_id"] != job_site and row["available_quantity"] > 0
            ]
            shortages.append(
                RentalShortageRead(
                    job_id=job.id,
                    job_code=job.job_code,
                    product_id=product.id,
                    sku=product.sku,
                    name=product.name,
                    category=product.category or "",
                    required_quantity=required_quantity,
                    available_quantity=available_quantity,
                    shortage_quantity=shortage_quantity,
                    start_date=job.start_date,
                    end_date=job.end_date,
                    buffered_start_date=buffered_start,
                    buffered_end_date=buffered_end,
                    eventory_suggestions=_eventory_suggestions(product, eventory_products),
                    other_sites=other_sites,
                )
            )
    return shortages


@router.get("/products/availability")
def get_products_availability(
    product_ids: list[str] = Query(..., description="Product IDs, comma-separated or repeated"),
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    site_id: int | None = Query(None, description="Count only this site's stock and jobs (with more than one site)"),
    db: Session = Depends(get_db),
) -> list[dict[str, int | date]]:
    """Return availability for multiple products over an inclusive date range."""
    parsed_ids: list[int] = []
    seen_ids: set[int] = set()
    for value in product_ids:
        for token in value.split(","):
            token = token.strip()
            if not token.isdecimal():
                raise HTTPException(
                    status_code=422, detail="product_ids must contain positive integers"
                )
            product_id = int(token)
            if product_id < 1 or product_id > 2_147_483_647:
                raise HTTPException(
                    status_code=422, detail="product_ids must contain valid product IDs"
                )
            if product_id not in seen_ids:
                parsed_ids.append(product_id)
                seen_ids.add(product_id)
    if not parsed_ids:
        raise HTTPException(status_code=422, detail="At least one product_id is required")
    return _calculate_product_availability(parsed_ids, start_date, end_date, db, site_id)


@router.get(
    "/products/with-availability",
    response_model=PaginatedResponse[ProductAvailabilityRead],
)
def list_products_with_availability(
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    site_id: int | None = Query(None, description="Count only this site's stock and jobs (with more than one site)"),
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
    search: str | None = Query(None, description="Filter by product name or SKU"),
    exclude_rental: bool = Query(False, description="Exclude rental products from the result"),
    brand: str | None = Query(None, description="Filter by brand (exact, case-insensitive)"),
    manufacturer: str | None = Query(None, description="Filter by manufacturer (exact, case-insensitive)"),
    category: str | None = Query(None, description="Filter by category (exact)"),
    category_id: int | None = Query(None, description="Filter by product category tree node id (includes descendants)"),
    min_inputs: int | None = Query(None, description="Minimum mixer input count (from specs.inputs)"),
    min_outputs: int | None = Query(None, description="Minimum mixer output/bus count (from specs.outputs)"),
) -> PaginatedResponse[ProductAvailabilityRead]:
    """Return a paginated product list with availability for an inclusive date range."""
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")

    products_page = list_products(
        db=db,
        pagination=pagination,
        search=search,
        exclude_rental=exclude_rental,
        brand=brand,
        manufacturer=manufacturer,
        category=category,
        category_id=category_id,
        min_inputs=min_inputs,
        min_outputs=min_outputs,
        # Pass the mixer filters explicitly as None: list_products is also used
        # as an internal helper, where FastAPI's Query(None) defaults would leak
        # the Query object (which is not None) and break the filters below.
        mixer_architecture=None,
        min_bus_slots=None,
        owner_crew_id=None,
        ids=None,
    )
    product_availability = (
        _calculate_product_availability(
            [product.id for product in products_page.items],
            start_date,
            end_date,
            db,
            site_id,
        )
        if products_page.items
        else []
    )
    availability_by_id = {item["product_id"]: item for item in product_availability}

    return PaginatedResponse[ProductAvailabilityRead](
        items=[
            ProductAvailabilityRead.model_validate(
                {**product.model_dump(), **availability_by_id[product.id]}
            )
            for product in products_page.items
        ],
        total=products_page.total,
        skip=products_page.skip,
        limit=products_page.limit,
        has_more=products_page.has_more,
    )


@router.get("/products/{product_id}", response_model=ProductRead)
def get_product(product_id: int, db: Session = Depends(get_db)) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return _to_product_read(db, product)


@router.get("/products/{product_id}/availability")
def get_product_availability(
    product_id: int,
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    site_id: int | None = Query(None, description="Count only this site's stock and jobs (with more than one site)"),
    db: Session = Depends(get_db),
) -> dict[str, int | date]:
    """Return the product's minimum available device quantity for an inclusive date range."""
    return _calculate_product_availability([product_id], start_date, end_date, db, site_id)[0]


@router.get("/products/{product_id}/availability/sites", response_model=list[SiteAvailabilityRead])
def get_product_availability_by_site(
    product_id: int,
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    db: Session = Depends(get_db),
) -> list[dict]:
    """The product's availability at each site, with units on their way to it. Empty with one site."""
    _calculate_product_availability([product_id], start_date, end_date, db)  # validates the product and dates
    return availability_by_site(db, [product_id], start_date, end_date, buffers=get_date_buffers(db)).get(product_id, [])


@router.post("/products", response_model=ProductRead)
def create_product(payload: ProductCreate, db: Session = Depends(get_db), current_user: User = Depends(require_editor)) -> ProductRead:
    data = payload.model_dump()
    _validate_product_type(data.get("product_type"))
    data["tracking_mode"] = _resolve_tracking_mode_or_error(
        db,
        None,
        requested=data.get("tracking_mode"),
        product_type=data.get("product_type"),
        is_rental_product=data.get("is_rental_product"),
    )

    if data.get("category_id") is not None:
        category = db.get(InventoryCategory, data["category_id"])
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        data["category"] = category.name
    product = Product(**data)
    db.add(product)
    db.commit()
    db.refresh(product)
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="product",
        entity_id=product.id,
        action="create",
        message_format="product_created",
        message_params={"sku": product.sku, "name": product.name},
        details={"sku": product.sku, "name": product.name},
    )
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "create", "id": product.id})
    db.commit()
    return _to_product_read(db, product)


# Fields copied verbatim (as-is) from the source product when cloning. Related
# rows (supplier links, accessories, components, required certifications) and
# stock/barcode/external linkage are handled separately or intentionally reset.
_PRODUCT_CLONE_FIELDS = (
    "brand", "manufacturer", "product_type", "tracking_mode", "inspect_on_return", "category", "category_id",
    "is_rental_product", "supplier_name", "rental_price", "weight_kg",
    "height_cm", "width_cm", "depth_cm", "maintenance_interval_days",
    "power_consumption_watts", "daily_rate", "replace_cost", "min_stock_level",
    "min_order_qty", "crew_skills", "crew_certifications", "crew_rate_type",
    "crew_hourly_rate", "is_public",
)

def _generate_unique_product_name(db: Session, base: str) -> str:
    """Return a name derived from `base` that is not already used. Tries
    "{base} (Copy)", then "{base} (Copy-2)", "{base} (Copy-3)", ... so repeated
    clones of the same product get a readable, incrementing suffix."""
    existing = set(db.scalars(select(Product.name)).all())
    candidate = f"{base} (Copy)"
    suffix = 2
    while candidate in existing:
        candidate = f"{base} (Copy-{suffix})"
        suffix += 1
    return candidate


@router.post("/products/{product_id}/clone", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def clone_product(
    product_id: int,
    payload: CloneProduct | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> ProductRead:
    """Create a new product that is a starting point for one similar to an
    existing product. Copies the product *definition* and the `specs` JSON only:
    a fresh unique SKU is auto-generated (the same way a normal new product gets
    one), the name gets a "(Copy)" / "(Copy-2)" ... suffix, stock is reset to
    zero, and barcode / external source & reference are cleared. Related rows
    (supplier links, accessories, components, certifications) are intentionally
    not copied, so the clone starts clean."""
    source = db.get(Product, product_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Product not found")

    data = {field: getattr(source, field) for field in _PRODUCT_CLONE_FIELDS}
    # Deep-copy the structured specs so edits to the clone don't mutate the source.
    if source.specs is not None:
        data["specs"] = json.loads(json.dumps(source.specs))
    # SKU: a brand-new, normally-generated unique value (e.g. "PRD-0042") unless
    # an explicit override is supplied. The clone is a distinct product, so it
    # does not inherit the source SKU.
    data["sku"] = (payload and payload.sku) or _generate_next_product_sku(db, "PRD-")
    # Name: override or "{name} (Copy)" / "{name} (Copy-2)" ...
    data["name"] = (payload and payload.name) or _generate_unique_product_name(db, source.name)
    # Reset stock; clear barcode and external linkage.
    data["eventory_available_qty"] = 0
    data["barcode"] = None

    product = Product(**data)
    db.add(product)
    db.commit()
    db.refresh(product)
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="product",
        entity_id=product.id,
        action="create",
        message_format="product_created",
        message_params={"sku": product.sku, "name": product.name},
        details={"sku": product.sku, "name": product.name, "cloned_from": source.id},
    )
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "create", "id": product.id})
    return _to_product_read(db, product)


@router.put("/products/{product_id}", response_model=ProductRead)
def update_product(product_id: int, payload: ProductUpdate, db: Session = Depends(get_db), current_user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    updates = payload.model_dump(exclude_unset=True)
    before = capture_before(product, updates)
    if "product_type" in updates:
        _validate_product_type(updates.get("product_type"))
    if {"tracking_mode", "product_type", "is_rental_product"} & updates.keys():
        updates["tracking_mode"] = _resolve_tracking_mode_or_error(
            db,
            product,
            requested=updates.get("tracking_mode"),
            product_type=updates.get("product_type"),
            is_rental_product=updates.get("is_rental_product"),
        )

    if "owner_crew_id" in updates and updates["owner_crew_id"] is not None:
        if db.get(CrewMember, updates["owner_crew_id"]) is None:
            raise HTTPException(status_code=404, detail="Owner not found")

    if "category_id" in updates and updates["category_id"] is not None:
        category = db.get(InventoryCategory, updates["category_id"])
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        updates["category"] = category.name

    for key, value in updates.items():
        setattr(product, key, value)

    db.commit()
    db.refresh(product)
    record_change(
        db,
        entity_type="product",
        entity_id=product.id,
        before=before,
        after=capture_before(product, list(before)),
        actor=current_user,
        meta=meta,
    )
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="product",
        entity_id=product.id,
        action="update",
        message_format="product_updated",
        message_params={"sku": product.sku, "name": product.name},
        details={"sku": product.sku, "name": product.name},
    )
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product.id})
    db.commit()
    return _to_product_read(db, product)


@router.post("/products/bulk-update", response_model=BulkOperationResult)
def bulk_update_products(
    payload: ProductBulkUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    updates = payload.patch.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No patch fields provided")

    if "product_type" in updates:
        _validate_product_type(updates.get("product_type"))

    if "owner_crew_id" in updates and updates["owner_crew_id"] is not None:
        if db.get(CrewMember, updates["owner_crew_id"]) is None:
            raise HTTPException(status_code=404, detail="Owner not found")

    if "category_id" in updates and updates["category_id"] is not None:
        category = db.get(InventoryCategory, updates["category_id"])
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        updates["category"] = category.name

    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Product).where(Product.id.in_(ids))).all())
    for row in rows:
        row_updates = dict(updates)
        if {"tracking_mode", "product_type", "is_rental_product"} & updates.keys():
            row_updates["tracking_mode"] = _resolve_tracking_mode_or_error(
                db,
                row,
                requested=updates.get("tracking_mode"),
                product_type=updates.get("product_type"),
                is_rental_product=updates.get("is_rental_product"),
            )
        for key, value in row_updates.items():
            setattr(row, key, value)

    db.commit()
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "product", "action": "bulk_update", "count": len(rows)})
    return BulkOperationResult(updated=len(rows), skipped=max(len(ids) - len(rows), 0))


@router.post("/products/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_products(
    payload: BulkDeleteRequest,
    delete_linked_devices: bool = Query(False),
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Product).where(Product.id.in_(ids))).all())

    for row in rows:
        _refuse_product_out_on_jobs(db, row)

    deleted = 0
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        linked_devices = db.scalar(select(func.count()).select_from(Device).where(Device.product_id == row.id)) or 0
        if linked_devices > 0:
            if not delete_linked_devices:
                skipped += 1
                continue
            linked_rows = list(db.scalars(select(Device).where(Device.product_id == row.id)).all())
            linked_ids = [linked.id for linked in linked_rows]
            # Clear case_device_id references pointing at these devices to avoid FK constraint violations
            if linked_ids:
                db.execute(
                    Device.__table__.update()
                    .where(Device.case_device_id.in_(linked_ids))
                    .values(case_device_id=None)
                )
            for linked in linked_rows:
                db.delete(linked)
        linked_requirements = list(
            db.scalars(select(JobRequirement).where(JobRequirement.product_id == row.id)).all()
        )
        for requirement in linked_requirements:
            db.delete(requirement)
        db.delete(row)
        deleted += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to bulk delete products due to linked records") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to bulk delete products") from exc
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "product", "action": "bulk_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int,
    delete_linked_devices: bool = Query(False),
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> None:
    """Delete a single product. By default the request is rejected (409) when the
    product still has linked devices; pass `delete_linked_devices=true` to also
    remove those devices. Mirrors the bulk product delete."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    _refuse_product_out_on_jobs(db, product)
    linked_devices = db.scalar(select(func.count()).select_from(Device).where(Device.product_id == product.id)) or 0
    if linked_devices > 0 and not delete_linked_devices:
        raise HTTPException(
            status_code=409,
            detail="Product has linked devices; pass delete_linked_devices=true to remove it and its devices",
        )

    try:
        if linked_devices > 0:
            linked_rows = list(db.scalars(select(Device).where(Device.product_id == product.id)).all())
            linked_ids = [d.id for d in linked_rows]
            # Clear case_device_id references pointing at these devices to avoid FK violations.
            if linked_ids:
                db.execute(
                    Device.__table__.update()
                    .where(Device.case_device_id.in_(linked_ids))
                    .values(case_device_id=None)
                )
            for linked in linked_rows:
                db.delete(linked)
        # JobRequirement.product_id is ON DELETE CASCADE, so linked requirements
        # are removed automatically when the product is deleted.
        db.delete(product)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to delete product due to linked records") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to delete product") from exc
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "delete", "id": product_id})


@router.get("/products/{product_id}/accessories", response_model=list[ProductAccessoryRead])
def list_product_accessories(product_id: int, db: Session = Depends(get_db)) -> list[ProductAccessoryRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    links = list(
        db.scalars(
            select(ProductAccessory)
            .where(ProductAccessory.parent_product_id == product_id)
            .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
        ).all()
    )
    return [_to_product_accessory_read(db, link) for link in links]


@router.put("/products/{product_id}/accessories", response_model=list[ProductAccessoryRead])
def upsert_product_accessories(
    product_id: int,
    payload: ProductAccessoryUpsertRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[ProductAccessoryRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    incoming_by_accessory: dict[int, tuple[int, bool]] = {}
    for item in payload.items:
        accessory_id = int(item.accessory_product_id)
        if accessory_id == product_id:
            raise HTTPException(status_code=400, detail="Product cannot reference itself as accessory")
        accessory = db.get(Product, accessory_id)
        if accessory is None:
            raise HTTPException(status_code=404, detail=f"Accessory product not found: {accessory_id}")
        incoming_by_accessory[accessory_id] = (max(int(item.quantity or 1), 1), bool(item.required))

    existing = list(
        db.scalars(select(ProductAccessory).where(ProductAccessory.parent_product_id == product_id)).all()
    )
    existing_by_accessory = {row.accessory_product_id: row for row in existing}

    for accessory_id, (quantity, required) in incoming_by_accessory.items():
        current = existing_by_accessory.get(accessory_id)
        if current is None:
            db.add(
                ProductAccessory(
                    parent_product_id=product_id,
                    accessory_product_id=accessory_id,
                    quantity=quantity,
                    required=required,
                )
            )
            continue
        current.quantity = quantity
        current.required = required

    for row in existing:
        if row.accessory_product_id not in incoming_by_accessory:
            db.delete(row)

    db.commit()
    links = list(
        db.scalars(
            select(ProductAccessory)
            .where(ProductAccessory.parent_product_id == product_id)
            .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
        ).all()
    )
    emit_realtime_event("inventory.updated", {"entity": "product_accessory", "action": "upsert", "product_id": product_id})
    return [_to_product_accessory_read(db, link) for link in links]


@router.get("/products/{product_id}/components", response_model=list[ProductComponentRead])
def list_product_components(product_id: int, db: Session = Depends(get_db)) -> list[ProductComponentRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    links = list(
        db.scalars(
            select(ProductComponent)
            .where(ProductComponent.parent_product_id == product_id)
            .order_by(ProductComponent.id)
        ).all()
    )
    return [_to_product_component_read(db, link) for link in links]


@router.put("/products/{product_id}/components", response_model=list[ProductComponentRead])
def upsert_product_components(
    product_id: int,
    payload: ProductComponentUpsertRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[ProductComponentRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    incoming_by_component: dict[int, int] = {}
    for item in payload.items:
        component_id = int(item.component_product_id)
        if component_id == product_id:
            raise HTTPException(status_code=400, detail="Product cannot reference itself as component")
        component = db.get(Product, component_id)
        if component is None:
            raise HTTPException(status_code=404, detail=f"Component product not found: {component_id}")
        incoming_by_component[component_id] = max(int(item.quantity or 1), 1)

    existing = list(
        db.scalars(select(ProductComponent).where(ProductComponent.parent_product_id == product_id)).all()
    )
    existing_by_component = {row.component_product_id: row for row in existing}

    for component_id, quantity in incoming_by_component.items():
        current = existing_by_component.get(component_id)
        if current is None:
            db.add(
                ProductComponent(
                    parent_product_id=product_id,
                    component_product_id=component_id,
                    quantity=quantity,
                )
            )
            continue
        current.quantity = quantity

    for row in existing:
        if row.component_product_id not in incoming_by_component:
            db.delete(row)

    db.commit()
    links = list(
        db.scalars(
            select(ProductComponent)
            .where(ProductComponent.parent_product_id == product_id)
            .order_by(ProductComponent.id)
        ).all()
    )
    emit_realtime_event("inventory.updated", {"entity": "product_component", "action": "upsert", "product_id": product_id})
    return [_to_product_component_read(db, link) for link in links]


@router.post("/products/{product_id}/devices", response_model=list[DeviceRead])
def create_devices_for_product(
    product_id: int,
    payload: ProductDevicesBulkCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Device]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    _refuse_devices_for_bulk(product)

    if payload.quantity > 1 and not payload.auto_generate and not payload.asset_tag:
        raise HTTPException(status_code=400, detail="asset_tag is required when auto_generate is false")

    if payload.location_zone_id is not None:
        zone = db.get(Zone, payload.location_zone_id)
        if zone is None:
            raise HTTPException(status_code=404, detail="Location not found")

    initial_status = _initial_status_or_409(payload.status)

    created: list[Device] = []
    for _ in range(payload.quantity):
        if payload.auto_generate:
            asset_tag = _generate_asset_tag(db, product=product, preferred_prefix=payload.asset_tag_prefix)
        else:
            asset_tag = payload.asset_tag

        if not asset_tag:
            raise HTTPException(status_code=400, detail="Asset tag could not be determined")

        if db.scalar(select(Device).where(Device.asset_tag == asset_tag)) is not None:
            raise HTTPException(status_code=409, detail=f"Device asset_tag already exists: {asset_tag}")

        device = Device(
            product_id=product_id,
            asset_tag=asset_tag,
            location_zone_id=payload.location_zone_id,
            status=initial_status.value,
            condition=payload.condition,
            notes=payload.notes,
        )
        db.add(device)
        db.flush()
        created.append(device)

    db.commit()
    for device in created:
        db.refresh(device)
    emit_realtime_event(
        "inventory.updated",
        {"entity": "device", "action": "bulk_create", "product_id": product_id, "count": len(created)},
    )
    return created


@router.get("/devices", response_model=PaginatedResponse[DeviceRead])
def list_devices(
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
    effective_owner_crew_id: int | None = Query(default=None, description="Filter by effective owner (device owner overrides product owner)"),
    ids: str | None = Query(default=None, description="Comma-separated device ids; refresh only these devices"),
) -> PaginatedResponse[DeviceRead]:
    stmt = select(Device).order_by(Device.id)
    if ids:
        id_list = [int(part) for part in ids.split(",") if part.strip().isdigit()][:500]
        stmt = stmt.where(Device.id.in_(id_list))
    if effective_owner_crew_id is not None:
        stmt = stmt.join(Product, Product.id == Device.product_id).where(
            func.coalesce(Device.owner_crew_id, Product.owner_crew_id) == effective_owner_crew_id
        )
    rows, total = paginate_query(db, stmt, pagination.skip, pagination.limit)
    if not rows:
        return PaginatedResponse(items=[], total=total, skip=pagination.skip, limit=pagination.limit, has_more=False)

    # Batch-load referenced devices (case and parent component)
    ref_device_ids = set()
    for d in rows:
        if d.case_device_id:
            ref_device_ids.add(d.case_device_id)
        if d.parent_component_device_id:
            ref_device_ids.add(d.parent_component_device_id)
    device_cache: dict[int, Device] = {}
    if ref_device_ids:
        ref_devices = db.scalars(select(Device).where(Device.id.in_(ref_device_ids))).all()
        device_cache = {d.id: d for d in ref_devices}

    # Batch-load job codes for devices out on a job
    job_ids_needed = {d.current_job_id for d in rows if d.current_job_id is not None}
    job_cache: dict[int, dict] = {}
    if job_ids_needed:
        jobs = db.scalars(select(Job).where(Job.id.in_(job_ids_needed))).all()
        job_cache = {j.id: {"job_code": j.job_code} for j in jobs}

    results = []
    product_cache: dict[int, Product] = {}
    crew_cache: dict[int, CrewMember] = {}
    for device in rows:
        results.append(_to_device_read(db, device, device_cache, job_cache, product_cache, crew_cache))

    return PaginatedResponse(
        items=results,
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
        has_more=(pagination.skip + pagination.limit) < total,
    )


@router.get("/devices/generate-asset-tag")
def generate_device_asset_tag(
    db: Session = Depends(get_db),
    product_id: int | None = None,
    prefix: str | None = None,
) -> dict[str, str]:
    product: Product | None = None
    if product_id is not None:
        product = db.get(Product, product_id)
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")

    cleaned_prefix = (prefix or "").strip() or None
    if cleaned_prefix is not None and len(cleaned_prefix) > 32:
        raise HTTPException(status_code=400, detail="Prefix is too long")

    return {"asset_tag": _generate_asset_tag(db, product=product, preferred_prefix=cleaned_prefix)}


@router.get("/devices/{device_id}", response_model=DeviceRead)
def get_device(device_id: int, db: Session = Depends(get_db)) -> DeviceRead:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return _to_device_read(db, device)


@router.get("/checked-out-devices", response_model=list[InventoryCheckedOutDeviceRead])
def list_checked_out_devices(
    job_code: str | None = None,
    db: Session = Depends(get_db),
) -> list[InventoryCheckedOutDeviceRead]:
    base_rows = list(
        db.execute(
            select(Device, Product, Zone)
            .join(Product, Product.id == Device.product_id)
            .outerjoin(Zone, Zone.id == Device.location_zone_id)
            .where(Device.status == "in_use")
            .order_by(Device.product_id, Device.id)
        ).all()
    )

    candidate = (job_code or "").strip()
    if not candidate:
        return [
            InventoryCheckedOutDeviceRead(
                device_id=device.id,
                asset_tag=device.asset_tag,
                serial_number=device.serial_number,
                barcode=device.barcode,
                qr_code=device.qr_code,
                rfid=device.rfid,
                product_id=device.product_id,
                product_name=product.name if product else None,
                location_zone_id=device.location_zone_id,
                location_name=zone.name if zone else None,
                condition=device.condition,
                status=device.status,
            )
            for device, product, zone in base_rows
        ]

    job = db.scalar(select(Job).where(Job.job_code == candidate))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    picked_by_product: dict[int, int] = {}
    requirement_rows = list(
        db.scalars(
            select(JobRequirement)
            .where(JobRequirement.job_id == job.id)
            .where(JobRequirement.quantity_picked > 0)
            .order_by(JobRequirement.product_id, JobRequirement.id)
        ).all()
    )
    for req in requirement_rows:
        picked_by_product[req.product_id] = int(req.quantity_picked or 0)

    remaining_by_product = dict(picked_by_product)
    filtered_rows: list[InventoryCheckedOutDeviceRead] = []
    for device, product, zone in base_rows:
        remaining = int(remaining_by_product.get(device.product_id, 0))
        if remaining <= 0:
            continue
        remaining_by_product[device.product_id] = remaining - 1
        filtered_rows.append(
            InventoryCheckedOutDeviceRead(
                device_id=device.id,
                asset_tag=device.asset_tag,
                serial_number=device.serial_number,
                barcode=device.barcode,
                qr_code=device.qr_code,
                rfid=device.rfid,
                product_id=device.product_id,
                product_name=product.name if product else None,
                location_zone_id=device.location_zone_id,
                location_name=zone.name if zone else None,
                condition=device.condition,
                status=device.status,
                job_id=job.id,
                job_code=job.job_code,
            )
        )

    return filtered_rows


@router.post("/devices", response_model=DeviceRead)
def create_device(payload: DeviceCreate, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> DeviceRead:
    data = payload.model_dump()
    _validate_device_product_and_location(db, data)
    if data.get("map_on_device_id") is not None:
        _validate_stack_target(db, None, data["map_on_device_id"])
    data["status"] = _initial_status_or_409(data.get("status")).value

    if not data.get("asset_tag"):
        product = db.get(Product, data["product_id"])
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")
        data["asset_tag"] = _generate_asset_tag(db, product=product)

    device = Device(**data)
    db.add(device)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(device)
    emit_realtime_event("inventory.updated", {"entity": "device", "action": "create", "id": device.id})
    return _to_device_read(db, device)


def _validate_stack_target(db: Session, device_id: int | None, target_id: int) -> None:
    """A device can stand on another that exists, but not on itself or on something that stands on it."""
    if device_id is not None and target_id == device_id:
        raise HTTPException(status_code=400, detail="A device cannot be stacked on itself")
    if db.get(Device, target_id) is None:
        raise HTTPException(status_code=400, detail="The device it is stacked on was not found")
    seen: set[int] = set()
    cursor: int | None = target_id
    while cursor is not None and cursor not in seen:
        if device_id is not None and cursor == device_id:
            raise HTTPException(status_code=400, detail="A device cannot be stacked on something that stands on it")
        seen.add(cursor)
        cursor = db.scalar(select(Device.map_on_device_id).where(Device.id == cursor))


@router.put("/devices/{device_id}", response_model=DeviceRead)
def update_device(device_id: int, payload: DeviceUpdate, db: Session = Depends(get_db), current_user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)) -> DeviceRead:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")

    updates = payload.model_dump(exclude_unset=True)
    before = capture_before(device, updates)
    _validate_device_product_and_location(db, updates)
    if updates.get("map_on_device_id") is not None:
        _validate_stack_target(db, device.id, updates["map_on_device_id"])
    # Scanning owns the status of a device that is out on a job: setting it by
    # hand left the device out on that job for scanning, and counted as picked.
    if "status" in updates and updates["status"] != device.status:
        _refuse_devices_out_on_job(db, [device])
    if "status" in updates:
        target_status = updates.pop("status")
        if target_status is None:
            raise HTTPException(status_code=422, detail="status cannot be empty")
        _check_transition_or_409(device, target_status)
        set_device_status(db, device, target_status, user_id=current_user.id)
    if "location_zone_id" in updates:
        move_device(db, device, updates.pop("location_zone_id"), user_id=current_user.id)

    for key, value in updates.items():
        setattr(device, key, value)
    db.commit()
    track_update(
        db,
        entity_type="device",
        entity_id=device.id,
        obj=device,
        before=before,
        actor=current_user,
        meta=meta,
    )
    db.refresh(device)
    emit_realtime_event("inventory.updated", {"entity": "device", "action": "update", "id": device.id})
    return _to_device_read(db, device)


@router.put("/devices/{device_id}/component-devices", response_model=list[DeviceRead])
def update_device_component_devices(
    device_id: int,
    payload: list[int],
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[DeviceRead]:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")

    incoming = set(payload)
    if device_id in incoming:
        raise HTTPException(status_code=400, detail="Device cannot be a component of itself")

    existing = list(
        db.scalars(select(Device).where(Device.parent_component_device_id == device_id)).all()
    )
    existing_by_id = {row.id: row for row in existing}

    for comp_id in incoming:
        if comp_id in existing_by_id:
            del existing_by_id[comp_id]
            continue
        comp_device = db.get(Device, comp_id)
        if comp_device is None:
            raise HTTPException(status_code=404, detail=f"Component device not found: {comp_id}")
        comp_device.parent_component_device_id = device_id

    for stale in existing_by_id.values():
        stale.parent_component_device_id = None

    db.commit()
    result = list(
        db.scalars(
            select(Device).where(Device.parent_component_device_id == device_id).order_by(Device.id)
        ).all()
    )
    emit_realtime_event("inventory.updated", {"entity": "device_component", "action": "update", "device_id": device_id})
    return [_to_device_read(db, d) for d in result]


@router.get("/devices/{device_id}/component-devices", response_model=list[DeviceRead])
def list_device_component_devices(
    device_id: int,
    db: Session = Depends(get_db),
) -> list[DeviceRead]:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    result = list(
        db.scalars(
            select(Device).where(Device.parent_component_device_id == device_id).order_by(Device.id)
        ).all()
    )
    return [_to_device_read(db, d) for d in result]


@router.post("/devices/bulk-update", response_model=BulkOperationResult)
def bulk_update_devices(
    payload: DeviceBulkUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> BulkOperationResult:
    updates = payload.patch.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No patch fields provided")

    _validate_device_product_and_location(db, updates)

    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Device).where(Device.id.in_(ids))).all())
    if "status" in updates:
        _refuse_devices_out_on_job(db, [row for row in rows if row.status != updates["status"]])
    target_status = updates.pop("status", None)
    if target_status is not None:
        # Check every row first, so a refused change leaves all of them untouched.
        for row in rows:
            _check_transition_or_409(row, target_status)
    zone_update = "location_zone_id" in updates
    target_zone_id = updates.pop("location_zone_id", None)
    for row in rows:
        if target_status is not None:
            set_device_status(db, row, target_status, user_id=current_user.id)
        if zone_update:
            move_device(db, row, target_zone_id, user_id=current_user.id)
        for key, value in updates.items():
            setattr(row, key, value)

    db.commit()
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "device", "action": "bulk_update", "count": len(rows)})
    return BulkOperationResult(updated=len(rows), skipped=max(len(ids) - len(rows), 0))


@router.post("/devices/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_devices(
    payload: BulkDeleteRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Device).where(Device.id.in_(ids))).all())
    _refuse_devices_out_on_job(db, rows)

    deleted = 0
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        db.delete(row)
        deleted += 1

    db.commit()
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "device", "action": "bulk_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> None:
    """Delete a single device. References from other devices (case_device_id) are
    set to NULL automatically by the foreign key. Mirrors the bulk device delete."""
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    # The job would keep counting it as picked, with nothing left to scan in.
    _refuse_devices_out_on_job(db, [device])
    db.delete(device)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "device", "action": "delete", "id": device_id})


@router.get("/maintenance", response_model=list[DeviceMaintenanceRead])
def list_maintenance(status: str | None = None, db: Session = Depends(get_db)) -> list[DeviceMaintenanceRead]:
    query = select(DeviceMaintenance).order_by(DeviceMaintenance.scheduled_date, DeviceMaintenance.id)
    if status:
        _validate_maintenance_status(status)
        query = query.where(DeviceMaintenance.status == status)
    records = list(db.scalars(query).all())
    return [_to_maintenance_read(db, record) for record in records]


@router.get("/maintenance/device/{device_id}", response_model=list[DeviceMaintenanceRead])
def list_maintenance_for_device(device_id: int, db: Session = Depends(get_db)) -> list[DeviceMaintenanceRead]:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    records = list(
        db.scalars(
            select(DeviceMaintenance)
            .where(DeviceMaintenance.device_id == device_id)
            .order_by(DeviceMaintenance.scheduled_date, DeviceMaintenance.id)
        ).all()
    )
    return [_to_maintenance_read(db, record) for record in records]


@router.post("/maintenance", response_model=DeviceMaintenanceRead)
def create_maintenance(payload: DeviceMaintenanceCreate, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> DeviceMaintenanceRead:
    data = payload.model_dump()
    _validate_maintenance_payload(db, data)

    if data.get("status") == "completed" and data.get("completed_date") is None:
        data["completed_date"] = date.today()

    record = DeviceMaintenance(**data)
    db.add(record)
    db.commit()
    db.refresh(record)
    emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "create", "id": record.id, "device_id": record.device_id})
    return _to_maintenance_read(db, record)


@router.put("/maintenance/{maintenance_id}", response_model=DeviceMaintenanceRead)
def update_maintenance(
    maintenance_id: int,
    payload: DeviceMaintenanceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
    meta: AutoSaveMeta | None = Depends(get_autosave_meta),
) -> DeviceMaintenanceRead:
    record = db.get(DeviceMaintenance, maintenance_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Maintenance record not found")

    updates = payload.model_dump(exclude_unset=True)
    _validate_maintenance_payload(db, updates)

    if updates.get("status") == "completed" and "completed_date" not in updates:
        updates["completed_date"] = date.today()
    before = capture_before(record, updates)

    for key, value in updates.items():
        setattr(record, key, value)

    db.commit()
    track_update(
        db,
        entity_type="maintenance",
        entity_id=record.id,
        obj=record,
        before=before,
        actor=current_user,
        meta=meta,
    )
    db.refresh(record)
    emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "update", "id": record.id, "device_id": record.device_id})
    return _to_maintenance_read(db, record)


@router.post("/maintenance/{maintenance_id}/complete", response_model=DeviceMaintenanceRead)
def complete_maintenance(
    maintenance_id: int,
    payload: DeviceMaintenanceComplete,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> DeviceMaintenanceRead:
    record = db.get(DeviceMaintenance, maintenance_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Maintenance record not found")

    record.status = "completed"
    record.completed_date = payload.completed_date or date.today()
    if payload.notes is not None:
        record.notes = payload.notes
    if payload.cost is not None:
        record.cost = payload.cost

    db.commit()
    db.refresh(record)
    emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "complete", "id": record.id, "device_id": record.device_id})
    return _to_maintenance_read(db, record)


@router.post("/maintenance/bulk-update", response_model=BulkOperationResult)
def bulk_update_maintenance(
    payload: DeviceMaintenanceBulkUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    updates = payload.patch.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No patch fields provided")

    _validate_maintenance_payload(db, updates)
    if updates.get("status") == "completed" and "completed_date" not in updates:
        updates["completed_date"] = date.today()

    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(DeviceMaintenance).where(DeviceMaintenance.id.in_(ids))).all())
    for row in rows:
        for key, value in updates.items():
            setattr(row, key, value)

    db.commit()
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "bulk_update", "count": len(rows)})
    return BulkOperationResult(updated=len(rows), skipped=max(len(ids) - len(rows), 0))


@router.post("/maintenance/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_maintenance(
    payload: BulkDeleteRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(DeviceMaintenance).where(DeviceMaintenance.id.in_(ids))).all())

    deleted = 0
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        db.delete(row)
        deleted += 1

    db.commit()
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "bulk_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


@router.post("/maintenance/bulk-schedule", response_model=list[DeviceMaintenanceRead])
def bulk_schedule_maintenance(
    payload: MaintenanceBulkScheduleRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[DeviceMaintenanceRead]:
    _validate_maintenance_type(payload.maintenance_type)
    _validate_maintenance_interval_mode(payload.interval_mode)

    device_ids = set(payload.device_ids)
    if payload.product_ids:
        products = list(db.scalars(select(Product).where(Product.id.in_(payload.product_ids))).all())
        found_product_ids = {product.id for product in products}
        missing_product_ids = sorted(set(payload.product_ids) - found_product_ids)
        if missing_product_ids:
            raise HTTPException(status_code=404, detail=f"Product not found: {missing_product_ids[0]}")

        product_devices = list(
            db.scalars(select(Device).where(Device.product_id.in_(payload.product_ids)).order_by(Device.id)).all()
        )
        for device in product_devices:
            device_ids.add(device.id)

    if not device_ids:
        raise HTTPException(status_code=400, detail="No devices found for selected schedule targets")

    schedule = DeviceMaintenanceSchedule(
        maintenance_type=payload.maintenance_type,
        interval_mode=payload.interval_mode,
        interval_value=payload.interval_value,
        scheduled_date=payload.scheduled_date,
        notes=payload.notes,
    )
    db.add(schedule)
    db.flush()

    created: list[DeviceMaintenance] = []
    for device_id in sorted(device_ids):
        device = db.get(Device, device_id)
        if device is None:
            raise HTTPException(status_code=404, detail=f"Device not found: {device_id}")

        record = DeviceMaintenance(
            device_id=device_id,
            schedule_id=schedule.id,
            status="scheduled",
            notes=payload.notes,
        )
        _apply_schedule_values_to_task(db, record, schedule)
        db.add(record)
        db.flush()
        created.append(record)

    db.commit()
    for record in created:
        db.refresh(record)
    emit_realtime_event(
        "inventory.updated",
        {"entity": "maintenance", "action": "bulk_schedule", "count": len(created)},
    )
    return [_to_maintenance_read(db, record) for record in created]


@router.get("/maintenance-schedules", response_model=list[MaintenanceScheduleRead])
def list_maintenance_schedules(db: Session = Depends(get_db)) -> list[MaintenanceScheduleRead]:
    rows = list(
        db.scalars(
            select(DeviceMaintenanceSchedule).order_by(DeviceMaintenanceSchedule.updated_at.desc(), DeviceMaintenanceSchedule.id.desc())
        ).all()
    )
    return [_to_schedule_read(row) for row in rows]


@router.post("/maintenance-schedules/bulk-update", response_model=BulkOperationResult)
def bulk_update_maintenance_schedules(
    payload: MaintenanceScheduleBulkUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    updates = payload.patch.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No patch fields provided")

    if updates.get("maintenance_type") is not None:
        _validate_maintenance_type(updates["maintenance_type"])
    if updates.get("interval_mode") is not None:
        _validate_maintenance_interval_mode(updates["interval_mode"])

    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(DeviceMaintenanceSchedule).where(DeviceMaintenanceSchedule.id.in_(ids))).all())
    for row in rows:
        _apply_schedule_updates(db, row, updates)

    db.commit()
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "bulk_schedule_update", "count": len(rows)})
    return BulkOperationResult(updated=len(rows), skipped=max(len(ids) - len(rows), 0))


@router.post("/maintenance-schedules/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_maintenance_schedules(
    payload: BulkDeleteRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(DeviceMaintenanceSchedule).where(DeviceMaintenanceSchedule.id.in_(ids))).all())

    deleted = 0
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        db.delete(row)
        deleted += 1

    db.commit()
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "bulk_schedule_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


@router.get("/maintenance-schedules/{schedule_id}", response_model=MaintenanceScheduleRead)
def get_maintenance_schedule(schedule_id: int, db: Session = Depends(get_db)) -> MaintenanceScheduleRead:
    schedule = db.get(DeviceMaintenanceSchedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Maintenance schedule not found")
    return _to_schedule_read(schedule)


@router.put("/maintenance-schedules/{schedule_id}", response_model=MaintenanceScheduleRead)
def update_maintenance_schedule(
    schedule_id: int,
    payload: MaintenanceScheduleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
    meta: AutoSaveMeta | None = Depends(get_autosave_meta),
) -> MaintenanceScheduleRead:
    schedule = db.get(DeviceMaintenanceSchedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Maintenance schedule not found")

    updates = payload.model_dump(exclude_unset=True)
    before = capture_before(schedule, updates)
    _apply_schedule_updates(db, schedule, updates)

    db.commit()
    track_update(
        db,
        entity_type="maintenance_schedule",
        entity_id=schedule.id,
        obj=schedule,
        before=before,
        actor=current_user,
        meta=meta,
    )
    db.refresh(schedule)
    emit_realtime_event(
        "inventory.updated",
        {
            "entity": "maintenance",
            "action": "schedule_update",
            "schedule_id": schedule.id,
            "updated_tasks": _pending_schedule_task_count(db, schedule.id),
        },
    )
    return _to_schedule_read(schedule)


# ---------------------------------------------------------------------------
# Maintenance comments
# ---------------------------------------------------------------------------

@router.get("/maintenance/{maintenance_id}/comments", response_model=list[MaintenanceCommentRead])
def list_maintenance_comments(maintenance_id: int, db: Session = Depends(get_db)) -> list[MaintenanceCommentRead]:
    record = db.get(DeviceMaintenance, maintenance_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Maintenance record not found")
    rows = db.scalars(
        select(MaintenanceComment)
        .where(MaintenanceComment.maintenance_id == maintenance_id)
        .order_by(MaintenanceComment.created_at.asc())
    ).all()
    return [MaintenanceCommentRead.model_validate(r) for r in rows]


@router.post("/maintenance/{maintenance_id}/comments", response_model=MaintenanceCommentRead)
def create_maintenance_comment(
    maintenance_id: int,
    payload: MaintenanceCommentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> MaintenanceCommentRead:
    record = db.get(DeviceMaintenance, maintenance_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Maintenance record not found")
    if not (payload.comment or "").strip():
        raise HTTPException(status_code=400, detail="comment is required")
    comment = MaintenanceComment(
        maintenance_id=maintenance_id,
        comment=payload.comment.strip(),
        created_by_user_id=current_user.id if current_user.id else None,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    emit_realtime_event("inventory.updated", {"entity": "maintenance_comment", "action": "create", "id": comment.id})
    return MaintenanceCommentRead.model_validate(comment)


@router.put("/maintenance-comments/{comment_id}", response_model=MaintenanceCommentRead)
def update_maintenance_comment(
    comment_id: int,
    payload: MaintenanceCommentUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> MaintenanceCommentRead:
    row = db.get(MaintenanceComment, comment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Maintenance comment not found")
    new_text = payload.comment
    if new_text is not None:
        if not new_text.strip():
            raise HTTPException(status_code=400, detail="comment is required")
        row.comment = new_text.strip()
    db.commit()
    db.refresh(row)
    emit_realtime_event("inventory.updated", {"entity": "maintenance_comment", "action": "update", "id": row.id})
    return MaintenanceCommentRead.model_validate(row)


@router.delete("/maintenance-comments/{comment_id}")
def delete_maintenance_comment(
    comment_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> dict:
    row = db.get(MaintenanceComment, comment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Maintenance comment not found")
    db.delete(row)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "maintenance_comment", "action": "delete", "id": comment_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/defect-reports", response_model=list[DefectReportRead])
def list_defect_reports(
    device_id: int | None = None,
    maintenance_id: int | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
) -> list[DefectReportRead]:
    query = select(DefectReport).order_by(DefectReport.updated_at.desc(), DefectReport.id.desc())
    if device_id is not None:
        query = query.where(DefectReport.device_id == device_id)
    if maintenance_id is not None:
        query = query.where(DefectReport.maintenance_id == maintenance_id)
    if status is not None:
        _validate_defect_status(status)
        query = query.where(DefectReport.status == status)
    rows = list(db.scalars(query).all())

    # Batch-load related entities to avoid N+1 queries
    device_ids = list({row.device_id for row in rows if row.device_id is not None})
    maintenance_ids = list({row.maintenance_id for row in rows if row.maintenance_id is not None})
    devices_by_id: dict[int, Device] = (
        {d.id: d for d in db.scalars(select(Device).where(Device.id.in_(device_ids))).all()}
        if device_ids
        else {}
    )
    product_ids = list({d.product_id for d in devices_by_id.values() if d.product_id is not None})
    products_by_id: dict[int, Product] = (
        {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()}
        if product_ids
        else {}
    )
    maintenance_by_id: dict[int, DeviceMaintenance] = (
        {m.id: m for m in db.scalars(select(DeviceMaintenance).where(DeviceMaintenance.id.in_(maintenance_ids))).all()}
        if maintenance_ids
        else {}
    )

    result = []
    for row in rows:
        device = devices_by_id.get(row.device_id)
        product = products_by_id.get(device.product_id) if device is not None and device.product_id is not None else None
        maintenance = maintenance_by_id.get(row.maintenance_id) if row.maintenance_id is not None else None
        result.append(_hydrate_defect_report_read(row, device, product, maintenance))
    return result


@router.post("/defect-reports", response_model=DefectReportRead)
def create_defect_report(
    payload: DefectReportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> DefectReportRead:
    data = payload.model_dump()
    _normalize_defect_report_text_fields(data)
    _validate_defect_report_payload(db, data)
    report = DefectReport(
        **data,
        created_by_user_id=current_user.id if current_user.id else None,
    )
    db.add(report)
    _update_device_on_defect_change(db, data["device_id"])
    db.commit()
    db.refresh(report)
    emit_realtime_event("inventory.updated", {"entity": "defect_report", "action": "create", "id": report.id, "device_id": report.device_id})
    return _to_defect_report_read(db, report)


@router.get("/defect-reports/{report_id}", response_model=DefectReportRead)
def get_defect_report(report_id: int, db: Session = Depends(get_db)) -> DefectReportRead:
    report = db.get(DefectReport, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Defect report not found")
    return _to_defect_report_read(db, report)


@router.put("/defect-reports/{report_id}", response_model=DefectReportRead)
def update_defect_report(
    report_id: int,
    payload: DefectReportUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
    meta: AutoSaveMeta | None = Depends(get_autosave_meta),
) -> DefectReportRead:
    report = db.get(DefectReport, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Defect report not found")

    updates = payload.model_dump(exclude_unset=True)
    for required_field in ("device_id", "title", "status", "severity"):
        if required_field in updates and updates[required_field] is None:
            raise HTTPException(status_code=400, detail=f"{required_field} cannot be null")
    _normalize_defect_report_text_fields(updates)
    _validate_defect_report_payload(
        db,
        {
            "device_id": updates.get("device_id", report.device_id),
            "maintenance_id": updates.get("maintenance_id", report.maintenance_id),
            "status": updates.get("status"),
            "severity": updates.get("severity"),
            "title": updates.get("title"),
        },
    )
    before = capture_before(report, updates)
    for key, value in updates.items():
        setattr(report, key, value)
    _update_device_on_defect_change(db, report.device_id)
    db.commit()
    track_update(
        db,
        entity_type="defect_report",
        entity_id=report.id,
        obj=report,
        before=before,
        actor=current_user,
        meta=meta,
    )
    db.refresh(report)
    emit_realtime_event("inventory.updated", {"entity": "defect_report", "action": "update", "id": report.id, "device_id": report.device_id})
    return _to_defect_report_read(db, report)


@router.delete("/defect-reports/{report_id}")
def delete_defect_report(
    report_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> dict[str, bool]:
    report = db.get(DefectReport, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Defect report not found")
    device_id = report.device_id
    db.delete(report)
    _update_device_on_defect_change(db, device_id)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "defect_report", "action": "delete", "id": report_id, "device_id": device_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/defect-reports/{report_id}/comments", response_model=list[DefectCommentRead])
def list_defect_comments(report_id: int, db: Session = Depends(get_db)) -> list[DefectCommentRead]:
    _get_defect_report_or_404(db, report_id)
    rows = list(
        db.scalars(
            select(DefectComment)
            .where(DefectComment.defect_report_id == report_id)
            .order_by(DefectComment.created_at.asc(), DefectComment.id.asc())
        ).all()
    )
    return [DefectCommentRead.model_validate(row) for row in rows]


@router.post("/defect-reports/{report_id}/comments", response_model=DefectCommentRead)
def create_defect_comment(
    report_id: int,
    payload: DefectCommentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> DefectCommentRead:
    _get_defect_report_or_404(db, report_id)
    comment_text = payload.comment.strip()
    if not comment_text:
        raise HTTPException(status_code=400, detail="comment is required")
    comment = DefectComment(
        defect_report_id=report_id,
        comment=comment_text,
        created_by_user_id=current_user.id if current_user.id else None,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    emit_realtime_event("inventory.updated", {"entity": "defect_comment", "action": "create", "id": comment.id})
    return DefectCommentRead.model_validate(comment)


@router.put("/defect-comments/{comment_id}", response_model=DefectCommentRead)
def update_defect_comment(
    comment_id: int,
    payload: DefectCommentUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> DefectCommentRead:
    row = db.get(DefectComment, comment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Defect comment not found")
    updates = payload.model_dump(exclude_unset=True)
    if "comment" in updates:
        if updates["comment"] is None:
            raise HTTPException(status_code=400, detail="comment is required")
        comment_text = str(updates["comment"]).strip()
        if not comment_text:
            raise HTTPException(status_code=400, detail="comment is required")
        updates["comment"] = comment_text
    for key, value in updates.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    emit_realtime_event("inventory.updated", {"entity": "defect_comment", "action": "update", "id": row.id})
    return DefectCommentRead.model_validate(row)


@router.delete("/defect-comments/{comment_id}")
def delete_defect_comment(
    comment_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> dict[str, bool]:
    row = db.get(DefectComment, comment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Defect comment not found")
    db.delete(row)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "defect_comment", "action": "delete", "id": comment_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/defect-timeline", response_model=list[DefectTimelineEntry])
def list_defect_timeline(
    device_id: int | None = None,
    maintenance_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[DefectTimelineEntry]:
    if device_id is None and maintenance_id is None:
        raise HTTPException(status_code=400, detail="Either device_id or maintenance_id is required")

    reports_query = select(DefectReport)
    if device_id is not None:
        reports_query = reports_query.where(DefectReport.device_id == device_id)
    if maintenance_id is not None:
        reports_query = reports_query.where(DefectReport.maintenance_id == maintenance_id)
    reports = list(db.scalars(reports_query).all())
    report_ids = [row.id for row in reports]

    comments: list[DefectComment] = []
    if report_ids:
        comments = list(
            db.scalars(
                select(DefectComment).where(DefectComment.defect_report_id.in_(report_ids))
            ).all()
        )

    timeline: list[DefectTimelineEntry] = []
    report_by_id = {row.id: row for row in reports}
    for row in reports:
        timeline.append(
            DefectTimelineEntry(
                id=f"report:{row.id}",
                entry_type="defect_report",
                created_at=row.created_at,
                updated_at=row.updated_at,
                defect_report_id=row.id,
                device_id=row.device_id,
                maintenance_id=row.maintenance_id,
                status=row.status,
                severity=row.severity,
                title=row.title,
                description=row.description,
                created_by_user_id=row.created_by_user_id,
            )
        )
    for row in comments:
        report = report_by_id.get(row.defect_report_id)
        if report is None:
            continue
        timeline.append(
            DefectTimelineEntry(
                id=f"comment:{row.id}",
                entry_type="defect_comment",
                created_at=row.created_at,
                updated_at=row.updated_at,
                defect_report_id=row.defect_report_id,
                device_id=report.device_id,
                maintenance_id=report.maintenance_id,
                status=report.status,
                severity=report.severity,
                title=report.title,
                comment=row.comment,
                created_by_user_id=row.created_by_user_id,
            )
        )
    timeline.sort(key=lambda item: (
        item.created_at,
        0 if item.entry_type == "defect_report" else 1,
        item.defect_report_id,
        int(item.id.split(":")[1]) if ":" in item.id else 0,
    ))
    return timeline


@router.post("/scan/process", response_model=InventoryScanResponse)
def process_scan(
    payload: InventoryScanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
    background_tasks: BackgroundTasks = None,
) -> InventoryScanResponse:
    action = (payload.action or "lookup").strip().lower()
    scan_code = (payload.scan_code or "").strip()
    if not scan_code:
        raise HTTPException(status_code=400, detail="scan_code is required")

    device: Device | None = None
    product: Product | None = None
    zone: Zone | None = None
    job: Job | None = None
    rental_scan_actions = {"rental_receive", "rental_job_out", "rental_job_in", "rental_return_supplier"}

    try:
        if action in rental_scan_actions:
            product = _find_rental_product_by_scan_code(db, scan_code)
            if product is None:
                response = InventoryScanResponse(
                    success=False,
                    message="Rental product not found",
                    message_code="rental_product_not_found",
                    action=action,
                )
                _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=False,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    details={"payload": payload.model_dump()},
                )
                db.commit()
                return response

            if action in {"rental_job_out", "rental_job_in"}:
                job = _resolve_job_for_scan(db, payload.job_code, going_out=action == "rental_job_out")
                _ensure_job_requirement(db, job.id, product.id)

            job_started = None
            # Lock the row so two scans cannot both take the last unit on hand.
            product = lock_rental_product(db, product.id) or product
            balance_before = _rental_scan_balance(product)
            if action in {"rental_job_out", "rental_return_supplier"} and balance_before["on_hand"] <= 0:
                raise ScanError(
                    400,
                    "No received rental units are available for this product",
                    "rental_none_on_hand",
                )

            if action == "rental_receive":
                message = "Rental received from supplier"
                message_code, message_params = "rental_received", {}
            elif action == "rental_job_out":
                req = db.scalar(
                    select(JobRequirement)
                    .where(JobRequirement.job_id == job.id)
                    .where(JobRequirement.product_id == product.id)
                )
                if req is not None:
                    req.quantity_picked = int(req.quantity_picked or 0) + 1
                message = f"Rental scanned out to job {job.job_code}"
                message_code, message_params = "rental_scanned_out", {"job": job.job_code}
                job_started = _start_job_on_scan_out(job)
            elif action == "rental_job_in":
                req = db.scalar(
                    select(JobRequirement)
                    .where(JobRequirement.job_id == job.id)
                    .where(JobRequirement.product_id == product.id)
                )
                if req is not None and int(req.quantity_picked or 0) > 0:
                    req.quantity_picked = max(int(req.quantity_picked or 0) - 1, 0)
                message = f"Rental scanned back from job {job.job_code}"
                message_code, message_params = "rental_scanned_in", {"job": job.job_code}
            else:
                message = "Rental returned to supplier"
                message_code, message_params = "rental_returned", {}

            response = InventoryScanResponse(
                success=True,
                message=message,
                message_code=message_code,
                message_params=message_params,
                action=action,
                asset_tag=scan_code,
                product_id=product.id,
                product_name=product.name,
                job_id=job.id if job else None,
            )
            scan_row = _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                product_id=product.id,
                job_id=job.id if job else None,
                details={
                    "payload": payload.model_dump(),
                    "rental_balance_before": balance_before,
                },
            )
            record_rental_scan(
                db,
                product,
                action,
                job_id=job.id if job else None,
                user_id=current_user.id,
                scan=scan_row,
            )
            if action == "rental_job_in":
                job_returns.product_returned(db, job.id, product.id, current_user.id)
            db.commit()
            if job_started is not None:
                _announce_job_started(db, job, job_started, current_user, background_tasks)

            if action == "rental_receive":
                trigger_auto_scan(db, product, scan_action="scan_out")
            elif action == "rental_return_supplier":
                trigger_auto_scan(db, product, scan_action="scan_in")

            return response

        candidates: list[ScanCandidate] = []
        try:
            device = _find_device_by_scan_code(db, scan_code)
            not_found_message = "Device not found"
            not_found_code, not_found_params = "device_not_found", {}
        except AmbiguousScanCodeError as exc:
            device = None
            not_found_message = str(exc)
            not_found_code = "ambiguous_code"
            not_found_params = {"code": scan_code, "tags": ", ".join(d.asset_tag for d in exc.devices)}
            candidates = _scan_candidates(db, exc.devices)
        if device is None and not candidates:
            bulk_product = bulk_stock.find_bulk_product_by_scan_code(db, scan_code)
            if bulk_product is not None:
                product = bulk_product
                try:
                    return _process_bulk_scan(
                        db,
                        action=action,
                        scan_code=scan_code,
                        payload=payload,
                        product=bulk_product,
                        current_user=current_user,
                        background_tasks=background_tasks,
                    )
                except HTTPException:
                    # Nothing of a refused bulk scan is kept; only its audit row below.
                    db.rollback()
                    raise
        if device is None:
            response = InventoryScanResponse(
                success=False,
                message=not_found_message,
                message_code=not_found_code,
                message_params=not_found_params,
                action=action,
                candidates=candidates,
            )
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=False,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                details={"payload": payload.model_dump()},
            )
            db.commit()
            return response

        product = db.get(Product, device.product_id)

        if action == "lookup":
            response = _scan_response(
                action, device, product, "Device found", db=db, include_full_details=True, message_code="device_found"
            )
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump()},
            )
            db.commit()
            return response

        if action == "move":
            if payload.zone_id is None and payload.case_device_id is None:
                raise HTTPException(status_code=400, detail="zone_id or case_device_id is required for move action")

            if payload.case_device_id is not None:
                case_device = db.get(Device, payload.case_device_id)
                if case_device is None:
                    raise ScanError(404, "Case device not found", "case_not_found")
                if case_device.id == device.id:
                    raise ScanError(400, "Device cannot be moved into itself", "move_into_itself")

                case_product = db.get(Product, case_device.product_id)
                if case_product is None or case_product.product_type != "case":
                    raise ScanError(400, "Target device is not a case", "target_not_a_case")

                device.case_device_id = case_device.id
                movement = move_device(db, device, case_device.location_zone_id, user_id=current_user.id)
                db.commit()
                db.refresh(device)
                response = _scan_response(
                    action,
                    device,
                    product,
                    f"Moved device into case {case_device.asset_tag}",
                    message_code="moved_into_case",
                    message_params={"case": case_device.asset_tag},
                )
                scan_row = _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=True,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    device_id=device.id,
                    product_id=product.id if product else None,
                    details={"payload": payload.model_dump(), "case_device_id": case_device.id},
                )
                if movement is not None:
                    movement.scan = scan_row
                db.commit()
                return response

            zone = db.get(Zone, payload.zone_id)
            if zone is None:
                raise ScanError(404, "Location not found", "location_not_found")
            movement = move_device(db, device, zone.id, user_id=current_user.id)
            device.case_device_id = None
            db.commit()
            db.refresh(device)
            response = _scan_response(
                action,
                device,
                product,
                f"Moved device to {zone.name}",
                zone_id=zone.id,
                message_code="moved_to_zone",
                message_params={"zone": zone.name},
            )
            scan_row = _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                zone_id=zone.id,
                details={"payload": payload.model_dump()},
            )
            if movement is not None:
                movement.scan = scan_row
            db.commit()
            return response

        if action == "assign_component":
            if payload.parent_component_device_id is None:
                raise HTTPException(status_code=400, detail="parent_component_device_id is required for assign_component action")

            parent_device = db.get(Device, payload.parent_component_device_id)
            if parent_device is None:
                raise ScanError(404, "Parent device not found", "parent_device_not_found")
            if parent_device.id == device.id:
                raise ScanError(400, "Device cannot be a component of itself", "component_of_itself")

            device.parent_component_device_id = parent_device.id
            db.commit()
            db.refresh(device)
            response = _scan_response(
                action,
                device,
                product,
                f"Assigned device as component of {parent_device.asset_tag}",
                message_code="assigned_component",
                message_params={"parent": parent_device.asset_tag},
            )
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump(), "parent_component_device_id": parent_device.id},
            )
            db.commit()
            return response

        if action == "maintenance":
            maintenance_type = payload.maintenance_type or "inspection"
            interval_mode = payload.interval_mode or "calendar"
            _validate_maintenance_type(maintenance_type)
            _validate_maintenance_interval_mode(interval_mode)
            interval_value = payload.interval_value

            record_data = {
                "device_id": device.id,
                "maintenance_type": maintenance_type,
                "status": "scheduled",
                "interval_mode": interval_mode,
                "interval_value": interval_value,
                "notes": payload.notes,
            }
            if interval_mode == "runtime" and interval_value:
                current_usage = float(device.usage_hours or 0)
                record_data["due_usage_hours"] = current_usage + float(interval_value)
            else:
                record_data["scheduled_date"] = date.today()

            db.add(DeviceMaintenance(**record_data))
            db.commit()
            response = _scan_response(action, device, product, "Maintenance scheduled", message_code="maintenance_scheduled")
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump()},
            )
            db.commit()
            return response

        if action == "report_defect":
            title = (payload.defect_title or "").strip()
            if not title:
                raise HTTPException(status_code=400, detail="defect_title is required for report_defect action")
            severity = (payload.defect_severity or "medium").strip()
            _validate_defect_severity(severity)
            report = DefectReport(
                device_id=device.id,
                title=title,
                description=(payload.defect_description or "").strip() or None,
                severity=severity,
                status="open",
                created_by_user_id=current_user.id if current_user.id else None,
            )
            db.add(report)
            _update_device_on_defect_change(db, device.id)
            db.commit()
            db.refresh(report)
            emit_realtime_event("inventory.updated", {"entity": "defect_report", "action": "create", "id": report.id, "device_id": report.device_id})
            response = _scan_response(action, device, product, "Defect reported", message_code="defect_reported")
            _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                details={"payload": payload.model_dump(), "defect_report_id": report.id},
            )
            db.commit()
            return response

        if action in {"job_out", "job_in"}:
            if action == "job_out":
                job = _resolve_job_for_scan(db, payload.job_code, going_out=True)
            else:
                candidate_job_code = (payload.job_code or "").strip()
                job = _resolve_job_for_scan(db, candidate_job_code) if candidate_job_code else None

            target_devices = [device]
            if product and product.product_type == "case":
                target_devices = _collect_case_devices(db, device)
            target_devices = _lock_devices_for_update(db, target_devices)
            current_jobs = _current_job_by_device(db, [target.id for target in target_devices])

            if action == "job_out":
                # The scanned device itself must be free to go out on this job.
                if current_jobs.get(device.id) == job.id:
                    raise ScanError(
                        409,
                        f"{SCAN_ALREADY_OUT_DETAIL} {job.job_code}",
                        "already_scanned_out",
                        {"job": job.job_code},
                    )
                blocker = _job_out_blocker(db, device, current_jobs.get(device.id))
                if blocker:
                    raise blocker

                # Devices inside a case that are already out (on any job) or not
                # usable are left behind instead of blocking the whole case.
                skipped_devices = [
                    target
                    for target in target_devices
                    if target.id != device.id
                    and (current_jobs.get(target.id) is not None or target.status not in SCAN_OUT_STATUSES)
                ]
                skipped_ids = {target.id for target in skipped_devices}
                target_devices = [target for target in target_devices if target.id not in skipped_ids]

                picked_by_product: dict[int, int] = defaultdict(int)
                movements = {}
                for target in target_devices:
                    _ensure_job_requirement(db, job.id, target.product_id)
                    picked_by_product[target.product_id] += 1
                    movements[target.id] = scan_device_out(db, target, job.id, user_id=current_user.id)

                for product_id in sorted(picked_by_product):
                    increment = picked_by_product[product_id]
                    req = db.scalar(
                        select(JobRequirement)
                        .where(JobRequirement.job_id == job.id)
                        .where(JobRequirement.product_id == product_id)
                        .with_for_update()
                    )
                    if req is not None:
                        req.quantity_picked = int(req.quantity_picked or 0) + int(increment)

                db.flush()
                db.refresh(device)
                affected_count = len(target_devices)
                message = "Scanned case and contained devices out to job" if affected_count > 1 else "Scanned out to job"
                message_code = "case_scanned_out" if affected_count > 1 else "scanned_out"
                message_params = {"job": job.job_code}
                if skipped_devices:
                    message += f" ({len(skipped_devices)} inside skipped: already out or in maintenance)"
                    message_params["skipped"] = len(skipped_devices)
                response = _scan_response(
                    action,
                    device,
                    product,
                    message,
                    job_id=job.id,
                    message_code=message_code,
                    message_params=message_params,
                )
                response.affected_device_ids = [target.id for target in target_devices]
                response.affected_job_ids = [job.id]
                movements[device.id].scan = _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=True,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    device_id=device.id,
                    product_id=product.id if product else None,
                    job_id=job.id,
                    details={"payload": payload.model_dump(), "affected_device_ids": [row.id for row in target_devices]},
                )
                for target in target_devices:
                    if target.id == device.id:
                        continue
                    movements[target.id].scan = _record_scan_audit(
                        db,
                        action=action,
                        scan_code=scan_code,
                        success=True,
                        message=response.message,
                        message_code=response.message_code,
                        message_params=response.message_params,
                        user_id=current_user.id,
                        device_id=target.id,
                        product_id=target.product_id,
                        job_id=job.id,
                        details={
                            "payload": payload.model_dump(),
                            "scanned_case_device_id": device.id,
                        },
                        suppress_event=True,
                    )
                job_started = _start_job_on_scan_out(job)
                db.commit()
                # quantity_picked changed: refresh job progress on other open clients.
                emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_out", "id": job.id})
                if job_started is not None:
                    _announce_job_started(db, job, job_started, current_user, background_tasks)
                return response

            return_zone = None
            if payload.zone_id is not None:
                return_zone = db.get(Zone, payload.zone_id)
                if return_zone is None:
                    raise ScanError(404, "Location not found", "location_not_found")

            # A device marked missing that turns up again: back in stock, follow-up closed.
            if current_jobs.get(device.id) is None and device.status == DeviceStatus.MISSING:
                found = job_returns.find_missing_device(
                    db,
                    device,
                    to_zone_id=return_zone.id if return_zone is not None else None,
                    user_id=current_user.id,
                )
                if found is not None:
                    found_job = db.get(Job, found.job_id)
                    db.flush()
                    response = _scan_response(
                        action,
                        device,
                        product,
                        f"Found again (missing from job {found_job.job_code if found_job else ''})",
                        job_id=found.job_id,
                        message_code="missing_found",
                        message_params={"job": found_job.job_code if found_job else ""},
                    )
                    response.affected_device_ids = [device.id]
                    response.affected_job_ids = [found.job_id]
                    _record_scan_audit(
                        db,
                        action=action,
                        scan_code=scan_code,
                        success=True,
                        message=response.message,
                        message_code=response.message_code,
                        message_params=response.message_params,
                        user_id=current_user.id,
                        device_id=device.id,
                        product_id=product.id if product else None,
                        job_id=found.job_id,
                        details={"payload": payload.model_dump(), "return_exception_id": found.id},
                    )
                    db.commit()
                    emit_realtime_event("jobs.updated", {"entity": "return_exception", "action": "found", "id": found.job_id})
                    return response

            # Only devices that are actually out come back in. A second scan-in of
            # the same device must not lower the picked count again, and a device
            # in maintenance must not be marked available by a return scan.
            if current_jobs.get(device.id) is None and device.status != "in_use":
                raise ScanError(
                    409,
                    f"{_device_label(device)} is not scanned out",
                    "device_not_scanned_out",
                    {"device": _device_label(device)},
                )
            target_devices = [
                target
                for target in target_devices
                if target.id == device.id or current_jobs.get(target.id) is not None or target.status == "in_use"
            ]
            # Count the return against the job the device actually went out on, so
            # a global check-in or a scan-in under the wrong job still updates it.
            out_job_id = current_jobs.get(device.id)
            if out_job_id is not None and (job is None or job.id != out_job_id):
                job = db.get(Job, out_job_id) or job

            decremented: dict[tuple[int, int], int] = defaultdict(int)
            for target in target_devices:
                target_job_id = current_jobs.get(target.id)
                if target_job_id is not None:
                    decremented[(target_job_id, target.product_id)] += 1
            for (target_job_id, product_id) in sorted(decremented):
                decrement = decremented[(target_job_id, product_id)]
                req = db.scalar(
                    select(JobRequirement)
                    .where(JobRequirement.job_id == target_job_id)
                    .where(JobRequirement.product_id == product_id)
                    .with_for_update()
                )
                if req is not None and req.quantity_picked > 0:
                    req.quantity_picked = max(int(req.quantity_picked or 0) - int(decrement), 0)

            movements = {}
            for target in target_devices:
                # A device that went into maintenance or quarantine while out keeps
                # that status; only a device marked out on the job becomes available.
                movements[target.id] = scan_device_in(
                    db,
                    target,
                    to_zone_id=return_zone.id if return_zone is not None else None,
                    user_id=current_user.id,
                )
                job_returns.device_returned(db, current_jobs.get(target.id), target.id, current_user.id)
            db.flush()
            db.refresh(device)
            affected_count = len(target_devices)
            response = _scan_response(
                action,
                device,
                product,
                (
                    "Scanned case and contained devices in from job"
                    if affected_count > 1 and job is not None
                    else "Scanned in from job"
                    if job is not None
                    else "Scanned in (global check-in)"
                ),
                job_id=job.id if job is not None else None,
                message_code=(
                    "case_scanned_in"
                    if affected_count > 1 and job is not None
                    else "scanned_in"
                    if job is not None
                    else "scanned_in_global"
                ),
                message_params={"job": job.job_code} if job is not None else {},
            )
            response.affected_device_ids = [target.id for target in target_devices]
            response.affected_job_ids = sorted(
                {target_job_id for (target_job_id, _product_id) in decremented}
                | ({job.id} if job is not None else set())
            )
            movements[device.id].scan = _record_scan_audit(
                db,
                action=action,
                scan_code=scan_code,
                success=True,
                message=response.message,
                message_code=response.message_code,
                message_params=response.message_params,
                user_id=current_user.id,
                device_id=device.id,
                product_id=product.id if product else None,
                job_id=job.id if job is not None else None,
                details={"payload": payload.model_dump(), "affected_device_ids": [row.id for row in target_devices]},
            )
            for target in target_devices:
                if target.id == device.id:
                    continue
                movements[target.id].scan = _record_scan_audit(
                    db,
                    action=action,
                    scan_code=scan_code,
                    success=True,
                    message=response.message,
                    message_code=response.message_code,
                    message_params=response.message_params,
                    user_id=current_user.id,
                    device_id=target.id,
                    product_id=target.product_id,
                    job_id=job.id if job is not None else None,
                    details={
                        "payload": payload.model_dump(),
                        "scanned_case_device_id": device.id,
                    },
                    suppress_event=True,
                )
            db.commit()
            # A case can hold devices that went out on different jobs; every
            # job whose picked count changed must refresh on other clients.
            for affected_job_id in response.affected_job_ids:
                emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "scan_in", "id": affected_job_id})
            return response

        raise HTTPException(status_code=400, detail="Unsupported scan action")
    except HTTPException as exc:
        _record_scan_audit(
            db,
            action=action,
            scan_code=scan_code,
            success=False,
            message=str(exc.detail),
            message_code=scan_error_code(exc)[0],
            message_params=scan_error_code(exc)[1],
            user_id=current_user.id,
            device_id=device.id if device else None,
            product_id=product.id if product else None,
            zone_id=zone.id if zone else None,
            job_id=job.id if job else None,
            details={"payload": payload.model_dump(), "status_code": exc.status_code},
        )
        db.commit()
        raise


# --- Bulk (quantity-tracked) scans ---------------------------------------------------

BULK_SCAN_ACTIONS = {"lookup", "move", "job_out", "job_in"}


def _bulk_levels_read(db: Session, product_id: int) -> list[BulkZoneLevelRead]:
    levels = bulk_stock.levels_for_product(db, product_id)
    zones = {zone.id: zone for zone in db.scalars(select(Zone).where(Zone.id.in_([lvl.zone_id for lvl in levels]))).all()} if levels else {}
    return [
        BulkZoneLevelRead(
            zone_id=level.zone_id,
            zone_name=zones[level.zone_id].name if level.zone_id in zones else "",
            zone_code=zones[level.zone_id].code if level.zone_id in zones else None,
            on_hand=int(level.on_hand),
        )
        for level in levels
    ]


def _bulk_scan_job(db: Session, action: str, payload: InventoryScanRequest, product: Product) -> Job | None:
    if action == "job_out":
        return _resolve_job_for_scan(db, payload.job_code, going_out=True)
    if action != "job_in":
        return None
    if (payload.job_code or "").strip():
        return _resolve_job_for_scan(db, payload.job_code)
    # A check-in without a job: the product must be out on exactly one job.
    job_ids = bulk_stock.jobs_with_product_out(db, product.id)
    if not job_ids:
        raise ScanError(409, f"{product.name} is not out on any job", "bulk_not_out", {"product": product.name})
    if len(job_ids) > 1:
        raise ScanError(
            400,
            f"{product.name} is out on several jobs; choose the job it comes back from",
            "bulk_job_required",
            {"product": product.name},
        )
    return db.get(Job, job_ids[0])


def _bulk_from_zone(levels: list[BulkZoneLevelRead], payload: InventoryScanRequest, product: Product) -> int:
    if payload.from_zone_id is not None:
        return payload.from_zone_id
    if len(levels) == 1:
        return levels[0].zone_id
    raise ScanError(
        400,
        f"{product.name} is in several locations; choose where to take it from",
        "bulk_from_zone_required",
        {"product": product.name},
    )


def _bulk_suggested_quantity(
    db: Session, action: str, product: Product, job: Job | None, levels: list[BulkZoneLevelRead], payload: InventoryScanRequest
) -> int | None:
    on_hand = sum(level.on_hand for level in levels)
    if action == "job_out" and job is not None:
        req = db.scalar(
            select(JobRequirement).where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
        )
        remaining = max(int(req.quantity_required or 0) - int(req.quantity_picked or 0), 0) if req else 0
        return min(remaining, on_hand) if remaining else None
    if action == "job_in" and job is not None:
        return bulk_stock.out_on_job(db, product.id, job.id) or None
    if action == "move":
        zone_id = payload.from_zone_id if payload.from_zone_id is not None else (levels[0].zone_id if len(levels) == 1 else None)
        return next((level.on_hand for level in levels if level.zone_id == zone_id), None)
    return None


def _process_bulk_scan(
    db: Session,
    *,
    action: str,
    scan_code: str,
    payload: InventoryScanRequest,
    product: Product,
    current_user: User,
    background_tasks: BackgroundTasks | None,
) -> InventoryScanResponse:
    """A scan of a bulk product's barcode, SKU or bin. Moves, job scans and check-ins
    take a quantity; without one, the response asks for it (``bulk_quantity_required``)."""
    if action not in BULK_SCAN_ACTIONS:
        raise ScanError(
            400,
            f"{product.name} is counted by quantity; this scan needs a device",
            "bulk_action_unsupported",
            {"product": product.name},
        )
    levels = _bulk_levels_read(db, product.id)

    def respond(success: bool, message: str, code: str, params: dict, **extra) -> InventoryScanResponse:
        current_levels = _bulk_levels_read(db, product.id) if success else levels
        return InventoryScanResponse(
            success=success,
            message=message,
            message_code=code,
            message_params=params,
            action=action,
            asset_tag=scan_code,
            product_id=product.id,
            product_name=product.name,
            tracking_mode=product.tracking_mode,
            on_hand=sum(level.on_hand for level in current_levels),
            stock_levels=current_levels,
            **extra,
        )

    if action == "lookup":
        response = respond(True, "Product found", "bulk_product_found", {"product": product.name})
        _record_scan_audit(
            db,
            action=action,
            scan_code=scan_code,
            success=True,
            message=response.message,
            message_code=response.message_code,
            message_params=response.message_params,
            user_id=current_user.id,
            product_id=product.id,
            details={"payload": payload.model_dump()},
        )
        db.commit()
        return response

    job = _bulk_scan_job(db, action, payload, product)
    if payload.quantity is None:
        # Not an error and not a stock change: the client asks how many and scans again.
        return respond(
            False,
            f"How many {product.name}?",
            "bulk_quantity_required",
            {"product": product.name},
            job_id=job.id if job else None,
            suggested_quantity=_bulk_suggested_quantity(db, action, product, job, levels, payload),
        )

    product = bulk_stock.lock_product(db, product.id) or product
    quantity = int(payload.quantity)
    movements: list[StockMovement] = []
    job_started = None
    zone_id = None
    if action == "job_out":
        _ensure_job_requirement(db, job.id, product.id)
        movements = bulk_stock.send_out(
            db, product, job, quantity, from_zone_id=payload.from_zone_id, user_id=current_user.id
        )
        req = db.scalar(
            select(JobRequirement)
            .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
            .with_for_update()
        )
        if req is not None:
            req.quantity_picked = int(req.quantity_picked or 0) + quantity
        message = f"{quantity} × {product.name} scanned out to job {job.job_code}"
        code, params = "bulk_scanned_out", {"quantity": quantity, "product": product.name, "job": job.job_code}
        job_started = _start_job_on_scan_out(job)
    elif action == "job_in":
        movement = bulk_stock.bring_back(
            db, product, job, quantity, to_zone_id=payload.zone_id, user_id=current_user.id
        )
        movements = [movement]
        zone_id = movement.to_zone_id
        req = db.scalar(
            select(JobRequirement)
            .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
            .with_for_update()
        )
        if req is not None:
            req.quantity_picked = max(int(req.quantity_picked or 0) - quantity, 0)
        job_returns.product_returned(db, job.id, product.id, current_user.id)
        message = f"{quantity} × {product.name} counted back in from job {job.job_code}"
        code, params = "bulk_scanned_in", {"quantity": quantity, "product": product.name, "job": job.job_code}
    else:
        from_zone_id = _bulk_from_zone(levels, payload, product)
        movement = bulk_stock.move(
            db, product, quantity, from_zone_id, payload.zone_id, user_id=current_user.id
        )
        movements = [movement]
        zone_id = movement.to_zone_id
        zone = db.get(Zone, zone_id)
        message = f"Moved {quantity} × {product.name} to {zone.name}"
        code, params = "bulk_moved", {"quantity": quantity, "product": product.name, "zone": zone.name}

    db.flush()
    response = respond(True, message, code, params, job_id=job.id if job else None, zone_id=zone_id, quantity=quantity)
    response.affected_job_ids = [job.id] if job else []
    scan_row = _record_scan_audit(
        db,
        action=action,
        scan_code=scan_code,
        success=True,
        message=response.message,
        message_code=response.message_code,
        message_params=response.message_params,
        user_id=current_user.id,
        product_id=product.id,
        zone_id=zone_id,
        job_id=job.id if job else None,
        details={"payload": payload.model_dump(), "quantity": quantity},
    )
    for movement in movements:
        movement.scan = scan_row
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": action, "id": product.id})
    if job is not None:
        emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": f"bulk_{action}", "id": job.id})
    if job_started is not None:
        _announce_job_started(db, job, job_started, current_user, background_tasks)
    return response


@router.get("/audit", response_model=list[InventoryAuditRead])
def list_inventory_audit_logs(
    limit: int = 100,
    device_id: int | None = None,
    after_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[InventoryAuditRead]:
    safe_limit = min(max(limit, 1), 500)
    query = select(InventoryAuditLog).order_by(InventoryAuditLog.created_at.desc(), InventoryAuditLog.id.desc())
    if device_id is not None:
        query = query.where(InventoryAuditLog.device_id == device_id)
    if after_id is not None:
        # Clients that already hold the log ask only for newer rows.
        query = query.where(InventoryAuditLog.id > after_id)
    rows = list(
        db.scalars(
            query.limit(safe_limit)
        ).all()
    )
    # Load referenced products, locations and jobs in three queries; the
    # per-row db.get() calls below then hit the session instead of the
    # database (up to three queries per row before).
    loaded = [
        db.scalars(select(model).where(model.id.in_(ids))).all()
        for model, ids in (
            (Product, {row.product_id for row in rows if row.product_id}),
            (Zone, {row.zone_id for row in rows if row.zone_id}),
            (Job, {row.job_id for row in rows if row.job_id}),
        )
        if ids
    ]
    result = [_to_inventory_audit_read(db, row) for row in rows]
    del loaded
    return result


def _apply_effective_zone_coords(zone: Zone) -> None:
    """Resolve effective geocoordinates for a zone by walking up the parent chain.

    A zone without its own coordinates inherits them from the nearest ancestor
    that defines them. The resolved values are stored on the (non-column)
    ``effective_*`` attributes so they serialize through ``ZoneRead``/``ZoneTreeRead``.
    """
    cur: Zone | None = zone
    lat = lon = None
    al1 = al2 = pc = city = country = None
    while cur is not None:
        if cur.latitude is not None and cur.longitude is not None:
            lat, lon = cur.latitude, cur.longitude
            al1 = cur.address_line1
            al2 = cur.address_line2
            pc = cur.postal_code
            city = cur.city
            country = cur.country
            break
        cur = cur.parent
    zone.effective_latitude = lat
    zone.effective_longitude = lon
    zone.effective_address = ", ".join(p for p in (al1, al2, pc, city, country) if p) or None
    zone.effective_address_line1 = al1
    zone.effective_address_line2 = al2
    zone.effective_postal_code = pc
    zone.effective_city = city
    zone.effective_country = country
    zone.effective_site_id = _zone_site_id(zone)


def _zone_site_id(zone: Zone) -> int | None:
    """The site stored on the zone or its nearest ancestor (None: the default site)."""
    cur: Zone | None = zone
    while cur is not None:
        if cur.site_id is not None:
            return cur.site_id
        cur = cur.parent
    return None


def _settle_zone_site(db: Session, zone: Zone, *, inherited_site_id: int | None = None) -> None:
    try:
        settle_zone_site(db, zone, inherited_site_id=inherited_site_id)
    except SiteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def _apply_effective_zones(zones: list[Zone]) -> None:
    for z in zones:
        _apply_effective_zone_coords(z)


def _maybe_geocode_zone(zone: Zone) -> None:
    """Best-effort: fill missing coordinates by geocoding the zone address.

    Mirrors the venue behaviour: coordinates are only derived from the address
    when the zone has none, so a user-supplied latitude/longitude is never
    overwritten (the user can still edit them manually).
    """
    if zone.latitude is not None or zone.longitude is not None:
        return
    address = ", ".join(
        p for p in (zone.address_line1, zone.address_line2, zone.postal_code, zone.city, zone.country) if p
    )
    if not address:
        return
    try:
        coords = geocode(address)
        if coords:
            zone.latitude, zone.longitude = coords
    except Exception:
        # Best-effort geocoding; a failure must not abort the zone save.
        pass


@router.get("/zones", response_model=list[ZoneRead])
def list_zones(db: Session = Depends(get_db)) -> list[Zone]:
    zones = list(db.scalars(select(Zone).order_by(Zone.parent_id, Zone.sort_order, Zone.name)).all())
    _apply_effective_zones(zones)
    return zones


@router.get("/zones/tree", response_model=list[ZoneTreeRead])
def list_zones_tree(db: Session = Depends(get_db)) -> list[ZoneTreeRead]:
    zones = list(
        db.scalars(
            select(Zone).order_by(
                Zone.parent_id,
                Zone.sort_order,
                Zone.name,
            )
        ).all()
    )
    _apply_effective_zones(zones)
    return _build_zone_tree(zones)


@router.post("/zones", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def create_zone(payload: ZoneCreate, db: Session = Depends(get_db)) -> Zone:
    if payload.parent_id is not None:
        parent = db.get(Zone, payload.parent_id)
        if parent is None:
            raise HTTPException(status_code=404, detail="Parent location not found")

    data = payload.model_dump()
    if data.get("parent_id") is not None and data.get("site_id") is not None:
        raise HTTPException(status_code=400, detail="Only a top-level location belongs to a site")
    zone = Zone(**data)
    _settle_zone_site(db, zone)
    _maybe_geocode_zone(zone)
    db.add(zone)
    db.commit()
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "create", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.put("/zones/bulk", response_model=list[ZoneRead])
def bulk_update_zones(
    payload: ZoneBulkUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    if not payload.ids:
        return []
    rows = list(db.scalars(select(Zone).where(Zone.id.in_(payload.ids))).all())
    patch = payload.model_dump(exclude_unset=True, exclude={"ids"})
    for zone in rows:
        before_site = effective_site_id(db, zone) if "parent_id" in patch else None
        if "parent_id" in patch:
            zone.site_id = None
        for key, value in patch.items():
            setattr(zone, key, value)
        _settle_zone_site(db, zone, inherited_site_id=before_site)
        _maybe_geocode_zone(zone)
    db.commit()
    for zone in rows:
        db.refresh(zone)
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "bulk_update", "count": len(rows)})
    _apply_effective_zones(rows)
    return rows


@router.put("/zones/{zone_id}", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def update_zone(zone_id: int, payload: ZoneUpdate, db: Session = Depends(get_db)) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")

    updates = payload.model_dump(exclude_unset=True)
    if "parent_id" in updates:
        _validate_zone_parent_assignment(db, zone, updates["parent_id"])

    before_site = effective_site_id(db, zone) if "parent_id" in updates else None
    if "parent_id" in updates and "site_id" not in updates:
        zone.site_id = None
    for key, value in updates.items():
        setattr(zone, key, value)
    if zone.parent_id is not None and updates.get("site_id") is not None:
        raise HTTPException(status_code=400, detail="Only a top-level location belongs to a site")
    _settle_zone_site(db, zone, inherited_site_id=before_site)
    _maybe_geocode_zone(zone)
    db.commit()
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "update", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.post("/zones/{zone_id}/move", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def move_zone(
    zone_id: int,
    payload: ZoneMove,
    db: Session = Depends(get_db),
) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Location not found")

    target_parent_id = payload.parent_id
    _validate_zone_parent_assignment(db, zone, target_parent_id)

    before_zone = None
    if payload.before_id is not None:
        before_zone = db.get(Zone, payload.before_id)
        if before_zone is None:
            raise HTTPException(status_code=404, detail="before_id location not found")
        if before_zone.parent_id != target_parent_id:
            raise HTTPException(status_code=400, detail="before_id must have the same parent as move target")

    old_parent_id = zone.parent_id
    before_site = effective_site_id(db, zone)
    zone.parent_id = target_parent_id
    if old_parent_id != target_parent_id:
        zone.site_id = None
        _settle_zone_site(db, zone, inherited_site_id=before_site)

    sibling_query = (
        select(Zone)
        .where(Zone.parent_id == target_parent_id)
        .where(Zone.id != zone.id)
        .order_by(Zone.sort_order, Zone.id)
    )
    siblings = list(db.scalars(sibling_query).all())

    insert_index = len(siblings)
    if before_zone is not None:
        for i, sibling in enumerate(siblings):
            if sibling.id == before_zone.id:
                insert_index = i
                break
    siblings.insert(insert_index, zone)

    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx

    _normalize_zone_sibling_sort_orders(db, old_parent_id)
    if old_parent_id != target_parent_id:
        _normalize_zone_sibling_sort_orders(db, target_parent_id)

    db.commit()
    db.refresh(zone)
    _apply_effective_zone_coords(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "move", "id": zone_id})
    return zone


@router.put("/zones/{zone_id}/layout", response_model=ZoneRead)
def update_zone_layout(
    zone_id: int,
    payload: ZoneLayoutUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")

    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(zone, key, value)
    db.commit()
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "layout_update", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.put("/zones/layout/bulk", response_model=list[ZoneRead])
def bulk_update_zone_layout(
    payload: ZoneLayoutBulkUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    ids = [item.id for item in payload.items]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="A location can only be given once")
    rows = list(db.scalars(select(Zone).where(Zone.id.in_(ids))).all())
    rows_by_id = {row.id: row for row in rows}
    missing = sorted(set(ids) - set(rows_by_id))
    if missing:  # not a silent partial save: the client has to know what was not changed
        raise HTTPException(status_code=404, detail=f"Location not found: {', '.join(str(i) for i in missing)}")

    for item in payload.items:
        zone = rows_by_id[item.id]
        layout_data = item.model_dump(exclude_unset=True)
        for key, value in layout_data.items():
            if key != "id":
                setattr(zone, key, value)

    db.commit()
    for zone in rows:
        db.refresh(zone)
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "layout_bulk_update", "count": len(rows)})
    return rows



@router.post("/zones/layout/batch", response_model=ZoneLayoutBatchResult)
def save_zone_layout_batch(
    payload: ZoneLayoutBatch,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> ZoneLayoutBatchResult:
    """What the layout editor saves: new locations (a new one may be the parent of another new
    one) and layout changes to existing ones, in one transaction with one realtime event."""
    max_code_length = Zone.__table__.columns.code.type.length or 50
    temp_ids = [item.temp_id for item in payload.create]
    if len(set(temp_ids)) != len(temp_ids):
        raise HTTPException(status_code=422, detail="Duplicate temp_id")

    # Codes: required, short enough, unique inside the request and not taken.
    by_lower: dict[str, str] = {}
    duplicates: set[str] = set()
    for item in payload.create:
        code = (item.code or "").strip()
        if not code:
            raise HTTPException(status_code=422, detail="Zone code is required")
        if len(code) > max_code_length:
            raise HTTPException(status_code=422, detail=f"Zone code must be at most {max_code_length} characters")
        if not (item.name or "").strip():
            raise HTTPException(status_code=422, detail="Zone name is required")
        previous = by_lower.get(code.lower())
        if previous is not None:
            duplicates.update({previous, code})
        by_lower[code.lower()] = code
    if duplicates:
        raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": sorted(duplicates, key=str.lower)})
    if by_lower:
        taken = list(db.scalars(select(Zone.code).where(func.lower(Zone.code).in_(list(by_lower)))).all())
        if taken:
            raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": taken})

    # Parents first: a new location can only be created once the one it sits in exists.
    pending = {item.temp_id: item for item in payload.create}
    created_ids: dict[int, int] = {}
    created: list[Zone] = []
    while pending:
        ready = [item for item in pending.values() if item.parent_ref is None or item.parent_ref >= 0 or item.parent_ref in created_ids]
        if not ready:
            raise HTTPException(status_code=422, detail="A new location is inside one that is not part of the request")
        for item in sorted(ready, key=lambda row: -row.temp_id):
            parent_id = item.parent_ref
            if parent_id is not None and parent_id < 0:
                parent_id = created_ids[parent_id]
            if parent_id is not None and db.get(Zone, parent_id) is None:
                raise HTTPException(status_code=404, detail="Parent location not found")
            if parent_id is not None and item.site_id is not None:
                raise HTTPException(status_code=400, detail="Only a top-level location belongs to a site")
            data = item.model_dump(exclude={"temp_id", "parent_ref"})
            data["code"] = item.code.strip()
            data["name"] = item.name.strip()
            data["parent_id"] = parent_id
            zone = Zone(**data)
            _settle_zone_site(db, zone)
            db.add(zone)
            db.flush()
            created_ids[item.temp_id] = zone.id
            created.append(zone)
            del pending[item.temp_id]

    updated: list[Zone] = []
    update_ids = [item.id for item in payload.update]
    if len(set(update_ids)) != len(update_ids):
        raise HTTPException(status_code=422, detail="A location can only be given once")
    for item in payload.update:
        zone = db.get(Zone, item.id)
        if zone is None:
            raise HTTPException(status_code=404, detail=f"Location not found: {item.id}")
        for key, value in item.model_dump(exclude_unset=True).items():
            if key != "id":
                setattr(zone, key, value)
        updated.append(zone)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": []}) from exc
    rows = created + updated
    for zone in rows:
        db.refresh(zone)
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "layout_batch", "count": len(rows)})
    _apply_effective_zones(rows)
    return ZoneLayoutBatchResult(
        created=[ZoneLayoutCreated(temp_id=temp, id=real) for temp, real in created_ids.items()],
        zones=rows,
    )


@router.post("/zones/generate-shelves", response_model=list[ZoneRead])
def generate_shelves(
    payload: GenerateShelvesRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    if not payload.rack_ids:
        return []
    child_type = payload.child_type if payload.child_type in ("shelf", "bin") else "shelf"
    naming_format = payload.naming_format if payload.naming_format in ("numeric", "alphabetic") else "numeric"
    parents = list(db.scalars(select(Zone).where(Zone.id.in_(payload.rack_ids))).all())

    existing_children = list(db.scalars(
        select(Zone).where(Zone.parent_id.in_(payload.rack_ids))
    ).all())

    children_by_parent: dict[int, list[Zone]] = {}
    for child in existing_children:
        children_by_parent.setdefault(child.parent_id or 0, []).append(child)

    used_codes: set[str] = {
        str(z.code or "").lower()
        for z in existing_children if z.code
    }

    def _alpha_to_index(label: str) -> int:
        result = 0
        for ch in label.upper():
            result = result * 26 + (ord(ch) - 64)
        return result

    def _index_to_alpha(idx: int) -> str:
        parts: list[str] = []
        n = idx
        while n > 0:
            n, rem = divmod(n - 1, 26)
            parts.append(chr(65 + rem))
        return "".join(reversed(parts)) if parts else "A"

    created = []
    for parent in parents:
        parent_type = parent.zone_type or "rack"
        is_horizontal = child_type == "bin" and parent_type == "shelf"
        prefix = (payload.prefix or "").strip()
        code_prefix = f"{parent.code}-{prefix.upper()}" if prefix else parent.code

        siblings = children_by_parent.get(parent.id, [])
        if naming_format == "alphabetic":
            max_label = 0
            for s in siblings:
                sname = (s.name or "").strip()
                if prefix:
                    sname = sname[len(prefix):].strip()
                if sname and sname.isalpha():
                    idx = _alpha_to_index(sname)
                    if idx > max_label:
                        max_label = idx
            start = max_label + 1 if max_label > 0 else 1
        else:
            max_label = 0
            for s in siblings:
                sname = (s.name or "").strip()
                if prefix:
                    sname = sname[len(prefix):].strip()
                if sname.isdigit():
                    n = int(sname)
                    if n > max_label:
                        max_label = n
            start = max_label + 1

        sort_base = max((s.sort_order or 0) for s in siblings) + 1 if siblings else 0

        for i in range(payload.count):
            seq = start + i
            label = _index_to_alpha(seq) if naming_format == "alphabetic" else str(seq)

            if is_horizontal:
                rot = parent.rotation or 0
                rotated = rot in (90, 270)
                if rotated:
                    pos_x = round((parent.pos_x or 0) + ((parent.map_width or 0) - (payload.shelf_width or 0)) / 2)
                    shelf_center_y = (parent.pos_y or 0) + (parent.map_depth or 0) / 2
                    total_visual_h = payload.count * (payload.shelf_width or 0)
                    bin_visual_center_y = shelf_center_y - total_visual_h / 2 + i * (payload.shelf_width or 0) + (payload.shelf_width or 0) / 2
                    pos_y = round(bin_visual_center_y - (payload.shelf_depth or 0) / 2)
                else:
                    total_w = payload.count * (payload.shelf_width or 0)
                    start_edge = (parent.pos_x or 0) + ((parent.map_width or 0) - total_w) / 2
                    pos_x = round(start_edge + i * (payload.shelf_width or 0))
                    pos_y = parent.pos_y or 0
                pos_z = round((parent.pos_z or 0) + (parent.map_height or 0))
            else:
                rack_height = parent.map_height or 200
                child_total = payload.count * payload.shelf_height
                available = max(0, rack_height - child_total)
                gap = available / max(1, payload.count - 1) if payload.count > 1 else available / 2
                pos_x = parent.pos_x
                pos_y = parent.pos_y
                pos_z = round(parent.pos_z or 0) + round(i * (payload.shelf_height + gap))

            base_code = f"{code_prefix}-{label}"
            code = base_code
            suffix = 1
            while code.lower() in used_codes:
                code = f"{base_code}-{suffix}"
                suffix += 1
            used_codes.add(code.lower())

            name = f"{prefix} {label}".strip() if prefix else label
            child = Zone(
                code=code,
                name=name,
                zone_type=child_type,
                parent_id=parent.id,
                is_active=True,
                sort_order=sort_base + i,
                pos_x=pos_x,
                pos_y=pos_y,
                pos_z=pos_z,
                map_width=payload.shelf_width,
                map_depth=payload.shelf_depth,
                map_height=payload.shelf_height,
                rotation=parent.rotation or 0,
            )
            db.add(child)
            created.append(child)
    db.commit()
    for child in created:
        db.refresh(child)
    if created:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "children_generated", "child_type": child_type, "count": len(created)})
    _apply_effective_zones(created)
    return created


@router.get("/locations", response_model=list[ZoneRead])
def list_locations(db: Session = Depends(get_db)) -> list[Zone]:
    return list_zones(db)


@router.get("/locations/tree", response_model=list[ZoneTreeRead])
def list_locations_tree(db: Session = Depends(get_db)) -> list[ZoneTreeRead]:
    return list_zones_tree(db)


@router.post("/locations", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def create_location(payload: ZoneCreate, db: Session = Depends(get_db)) -> Zone:
    return create_zone(payload=payload, db=db)


@router.put("/locations/{location_id}", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def update_location(location_id: int, payload: ZoneUpdate, db: Session = Depends(get_db)) -> Zone:
    return update_zone(zone_id=location_id, payload=payload, db=db)


@router.post("/locations/{location_id}/move", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def move_location(location_id: int, payload: ZoneMove, db: Session = Depends(get_db)) -> Zone:
    return move_zone(zone_id=location_id, payload=payload, db=db)


@router.post("/locations/{location_id}/subzones/bulk", response_model=list[ZoneRead])
def create_subzones_bulk(
    location_id: int,
    payload: list[ZoneCreate],
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    parent = db.get(Zone, location_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Parent location not found")

    max_code_length = Zone.__table__.columns.code.type.length or 50
    created: list[Zone] = []
    # pre-check for conflicting codes to give a friendly 409 response
    requested_codes: list[str] = []
    requested_code_by_lower: dict[str, str] = {}
    duplicate_codes: set[str] = set()
    for item in payload:
        code = (item.code or "").strip()
        if not code:
            raise HTTPException(status_code=422, detail="Zone code is required")
        if len(code) > max_code_length:
            raise HTTPException(status_code=422, detail=f"Zone code must be at most {max_code_length} characters")
        lower_code = code.lower()
        previous = requested_code_by_lower.get(lower_code)
        if previous is not None:
            duplicate_codes.add(previous)
            duplicate_codes.add(code)
        else:
            requested_code_by_lower[lower_code] = code
        requested_codes.append(code)
    if duplicate_codes:
        raise HTTPException(
            status_code=409,
            detail={"message": "Code conflict", "conflicts": sorted(duplicate_codes, key=str.lower)},
        )
    if requested_codes:
        lower_codes = list(requested_code_by_lower.keys())
        existing = list(db.scalars(select(Zone.code).where(func.lower(Zone.code).in_(lower_codes))).all())
        if existing:
            raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": existing})
    for item, code in zip(payload, requested_codes):
        # ensure child uses the provided payload but force the parent assignment
        data = item.model_dump()
        data["code"] = code
        data["parent_id"] = location_id
        data["site_id"] = None
        zone = Zone(**data)
        db.add(zone)
        created.append(zone)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # attempt to extract conflicting codes if possible (Postgres / SQLite messages)
        conflicts: list[str] = []
        try:
            orig = getattr(exc, 'orig', None) or exc
            text = str(orig)

            # Postgres pattern: Key (code)=(abc) already exists.
            matches = re.findall(r"Key \(code\)=\(([^)]+)\)", text)
            if matches:
                conflicts.extend(matches)
            # SQLite pattern: UNIQUE constraint failed: zones.code: abc
            matches = re.findall(r"UNIQUE constraint failed: [^:]+: (.+)$", text)
            if matches:
                conflicts.extend([m.strip() for m in matches])
        except Exception:
            conflicts = []

        detail = {"message": "Code conflict", "conflicts": conflicts} if conflicts else "One or more zone codes conflict with existing entries"
        raise HTTPException(status_code=409, detail=detail) from exc
    except DataError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail="One or more zone values are invalid") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to create subzones") from exc

    # refresh created objects so fields like id are populated
    for zone in created:
        db.refresh(zone)

    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "bulk_create", "count": len(created)})
    return created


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
            children=[build_node(child) for child in children_by_parent.get(cat.id, [])],
        )

    roots = children_by_parent.get(None, [])
    return [build_node(root) for root in roots]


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


def _build_zone_tree(zones: list[Zone]) -> list[ZoneTreeRead]:
    children_by_parent: dict[int | None, list[Zone]] = defaultdict(list)
    for zone in zones:
        children_by_parent[zone.parent_id].append(zone)

    for bucket in children_by_parent.values():
        bucket.sort(key=lambda item: (item.sort_order, item.name.lower()))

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
            .order_by(InventoryCategory.sort_order, InventoryCategory.id)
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


def _validate_device_product_and_location(db: Session, payload: dict) -> None:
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

    if payload.get("parent_component_device_id") is not None:
        component_device = db.get(Device, payload["parent_component_device_id"])
        if component_device is None:
            raise HTTPException(status_code=404, detail="Component device not found")
        component_product = db.get(Product, component_device.product_id)
        if component_product is None:
            raise HTTPException(status_code=400, detail="Component device has no product")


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


def _effective_schedule_interval_value(db: Session, device_id: int, schedule: DeviceMaintenanceSchedule) -> int | None:
    if schedule.interval_value is not None:
        return schedule.interval_value

    device = db.get(Device, device_id)
    if device is None:
        return None
    product = db.get(Product, device.product_id)
    if product is None:
        return None
    return product.maintenance_interval_days


def _apply_schedule_values_to_task(db: Session, record: DeviceMaintenance, schedule: DeviceMaintenanceSchedule) -> None:
    record.maintenance_type = schedule.maintenance_type
    record.interval_mode = schedule.interval_mode
    record.notes = schedule.notes

    effective_interval_value = _effective_schedule_interval_value(db, record.device_id, schedule)
    record.interval_value = effective_interval_value

    device = db.get(Device, record.device_id)
    if schedule.interval_mode == "runtime":
        record.scheduled_date = None
        if effective_interval_value is None:
            record.due_usage_hours = None
            return
        current_usage = float(device.usage_hours or 0) if device is not None else 0.0
        record.due_usage_hours = current_usage + float(effective_interval_value)
        return

    record.due_usage_hours = None
    if schedule.scheduled_date is not None:
        record.scheduled_date = schedule.scheduled_date
        return
    if effective_interval_value is not None:
        base_date = device.purchase_date if device is not None else None
        record.scheduled_date = (base_date or date.today()) + timedelta(days=int(effective_interval_value))
    else:
        record.scheduled_date = None


def _pending_schedule_tasks(db: Session, schedule_id: int) -> list[DeviceMaintenance]:
    return list(
        db.scalars(
            select(DeviceMaintenance)
            .where(DeviceMaintenance.schedule_id == schedule_id)
            .where(DeviceMaintenance.status.in_(["scheduled", "in_progress"]))
            .order_by(DeviceMaintenance.id)
        ).all()
    )


def _pending_schedule_task_count(db: Session, schedule_id: int) -> int:
    return len(_pending_schedule_tasks(db, schedule_id))


def _apply_schedule_updates(db: Session, schedule: DeviceMaintenanceSchedule, updates: dict[str, Any]) -> None:
    if updates.get("maintenance_type") is not None:
        _validate_maintenance_type(updates["maintenance_type"])
    if updates.get("interval_mode") is not None:
        _validate_maintenance_interval_mode(updates["interval_mode"])

    for key, value in updates.items():
        setattr(schedule, key, value)

    pending_records = _pending_schedule_tasks(db, schedule.id)
    for record in pending_records:
        _apply_schedule_values_to_task(db, record, schedule)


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


def _get_defect_report_or_404(db: Session, report_id: int) -> DefectReport:
    row = db.get(DefectReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Defect report not found")
    return row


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


CLOSED_JOB_STATUSES = {"cancelled", "completed"}


def _resolve_job_for_scan(db: Session, job_code: str | None, *, going_out: bool = False) -> Job:
    candidate = (job_code or "").strip()
    if not candidate:
        raise ScanError(400, "job_code is required for job scan actions", "job_code_required")

    job = db.scalar(select(Job).where(Job.job_code == candidate))
    if job is None:
        raise ScanError(404, "Job not found", "job_not_found")
    # Gear can still come back from a closed job, but nothing new goes out on it.
    if going_out and job.status in CLOSED_JOB_STATUSES:
        raise ScanError(
            409,
            f"Job {job.job_code} is {job.status}; nothing can be scanned out to it",
            "job_cancelled" if job.status == "cancelled" else "job_completed",
            {"job": job.job_code},
        )
    return job


JOB_STATUSES_BEFORE_WORK = {"draft", "confirmed"}


def _start_job_on_scan_out(job: Job) -> str | None:
    """The first scan out means the job has started: move it to in progress.

    Returns the previous status when it changed (caller commits), else None."""
    if job.status not in JOB_STATUSES_BEFORE_WORK:
        return None
    previous = job.status
    job.status = "in_progress"
    return previous


def _announce_job_started(
    db: Session, job: Job, previous_status: str, user: User, background_tasks: BackgroundTasks | None
) -> None:
    record_change(
        db,
        entity_type="job",
        entity_id=job.id,
        before={"status": previous_status},
        after={"status": job.status},
        actor=user,
    )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "job", "action": "update", "id": job.id})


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


SCAN_OUT_STATUSES = {"available", "reserved"}
SCAN_ALREADY_OUT_DETAIL = "Device is already scanned out to job"


def _device_label(device: Device) -> str:
    return device.asset_tag or device.serial_number or f"Device #{device.id}"


def _job_out_blocker(db: Session, device: Device, current_job_id: int | None) -> ScanError | None:
    """Why a device cannot be scanned out right now (a 409 to raise), or None when it can."""
    label = _device_label(device)
    if current_job_id is not None:
        other = db.get(Job, current_job_id)
        job_code = other.job_code if other else str(current_job_id)
        return ScanError(409, f"{label} is out on job {job_code}", "device_out_on_job", {"device": label, "job": job_code})
    if device.status == "maintenance":
        return ScanError(409, f"{label} is in maintenance", "device_in_maintenance", {"device": label})
    if device.status not in SCAN_OUT_STATUSES:
        return ScanError(409, f"{label} is already in use", "device_in_use", {"device": label})
    return None


def _current_job_by_device(db: Session, device_ids: list[int]) -> dict[int, int]:
    """Map each device to the job it is currently scanned out to (``Device.current_job_id``)."""
    return current_job_by_device(db, device_ids)


def _lock_devices_for_update(db: Session, devices: list[Device]) -> list[Device]:
    if not devices:
        return []
    sorted_device_ids = sorted({row.id for row in devices})
    locked_devices_result = db.scalars(
        select(Device)
        .where(Device.id.in_(sorted_device_ids))
        .order_by(Device.id)
        .with_for_update()
        # Reload the rows: the scan already loaded these devices, and their status
        # and current job may have changed before the lock was granted.
        .execution_options(populate_existing=True)
    )
    locked_by_id = {row.id: row for row in locked_devices_result}
    if len(locked_by_id) != len(sorted_device_ids):
        raise ScanError(404, "One or more target devices were not found for scan", "scan_targets_missing")
    return [locked_by_id[row.id] for row in devices]


def _ensure_job_requirement(db: Session, job_id: int, product_id: int) -> None:
    existing = db.scalar(
        select(JobRequirement)
        .where(JobRequirement.job_id == job_id)
        .where(JobRequirement.product_id == product_id)
    )
    if existing is None:
        db.add(JobRequirement(job_id=job_id, product_id=product_id, quantity_required=0, quantity_picked=0))
        db.flush()


def _scan_response(
    action: str,
    device: Device,
    product: Product | None,
    message: str,
    job_id: int | None = None,
    zone_id: int | None = None,
    db: Session | None = None,
    include_full_details: bool = False,
    message_code: str | None = None,
    message_params: dict | None = None,
) -> InventoryScanResponse:
    device_details = None
    product_details = None
    location_details = None
    maintenance_details = None

    if include_full_details and db is not None:
        full_details = _build_lookup_details(db, device, product)
        device_details = full_details["device_details"]
        product_details = full_details["product_details"]
        location_details = full_details["location_details"]
        maintenance_details = full_details["maintenance_details"]

    return InventoryScanResponse(
        success=True,
        message=message,
        message_code=message_code,
        message_params=message_params or {},
        action=action,
        device_id=device.id,
        asset_tag=device.asset_tag,
        product_id=product.id if product else None,
        product_name=product.name if product else None,
        job_id=job_id,
        zone_id=zone_id,
        device_details=device_details,
        product_details=product_details,
        location_details=location_details,
        maintenance_details=maintenance_details,
    )


def _collect_case_devices(db: Session, case_device: Device) -> list[Device]:
    """The case and everything packed in it, including cases inside the case."""
    rows = [case_device]
    seen = {case_device.id}
    frontier = [case_device.id]
    while frontier:
        children = list(
            db.scalars(
                select(Device)
                .where(Device.case_device_id.in_(frontier))
                .order_by(Device.id)
            ).all()
        )
        frontier = []
        for child in children:
            if child.id in seen:
                continue
            seen.add(child.id)
            rows.append(child)
            frontier.append(child.id)
    return rows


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
            "location_zone_name": zone.name if zone else None,
            "case_device_id": device.case_device_id,
            "case_asset_tag": case_device.asset_tag if case_device else None,
            "status": device.status,
            "condition": device.condition,
            "purchase_date": device.purchase_date,
            "purchase_price": device.purchase_price,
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


def _record_scan_audit(
    db: Session,
    *,
    action: str,
    scan_code: str | None,
    success: bool,
    message: str,
    user_id: int | None,
    device_id: int | None = None,
    product_id: int | None = None,
    zone_id: int | None = None,
    job_id: int | None = None,
    details: dict[str, Any] | None = None,
    suppress_event: bool = False,
    message_code: str | None = None,
    message_params: dict[str, Any] | None = None,
) -> InventoryAuditLog:
    if message_code:
        # Kept with the row so history views can show the message in the
        # reader's language (see InventoryAuditRead.message_code).
        details = {**(details or {}), "message_code": message_code, "message_params": message_params or {}}
    row = InventoryAuditLog(
        source="scan",
        action=action,
        success=success,
        message=message,
        scan_code=scan_code,
        user_id=user_id,
        device_id=device_id,
        product_id=product_id,
        zone_id=zone_id,
        job_id=job_id,
        details_json=json.dumps(details, ensure_ascii=True) if details else None,
    )
    db.add(row)
    if not suppress_event:
        # Sent after the commit (see _emit_pending_scan_events): clients refetch on
        # this event and must not read the state from before the scan.
        db.info.setdefault(PENDING_SCAN_EVENTS_KEY, []).append(
            {
                "action": action,
                "success": success,
                "message": message,
                "device_id": device_id,
                "product_id": product_id,
                "zone_id": zone_id,
                "job_id": job_id,
                # A case scan changes its contents too; clients refresh just these.
                "device_ids": list((details or {}).get("affected_device_ids") or []),
            }
        )
    return row


PENDING_SCAN_EVENTS_KEY = "pending_inventory_scan_events"


@event.listens_for(Session, "after_commit")
def _emit_pending_scan_events(session: Session) -> None:
    for payload in session.info.pop(PENDING_SCAN_EVENTS_KEY, None) or []:
        emit_realtime_event("inventory.scan", payload)


@event.listens_for(Session, "after_rollback")
def _drop_pending_scan_events(session: Session) -> None:
    session.info.pop(PENDING_SCAN_EVENTS_KEY, None)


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


def _normalize_zone_sibling_sort_orders(db: Session, parent_id: int | None) -> None:
    siblings = list(
        db.scalars(
            select(Zone)
            .where(Zone.parent_id == parent_id)
            .order_by(Zone.sort_order, Zone.id)
        ).all()
    )
    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx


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
    if bulk_stock.is_bulk(product):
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
        }
    )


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


# ---------------------------------------------------------------------------
# Product Suppliers
# ---------------------------------------------------------------------------

@router.get("/products/{product_id}/suppliers", response_model=list[ProductSupplierRead])
def list_product_suppliers(product_id: int, db: Session = Depends(get_db)) -> list[ProductSupplierRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    rows = db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product_id)
    ).all()
    result = []
    for row in rows:
        supplier = db.get(Company, row.supplier_id)
        vp = db.get(VendorProduct, row.vendor_product_id) if row.vendor_product_id else None
        result.append(ProductSupplierRead(
            id=row.id,
            product_id=row.product_id,
            supplier_id=row.supplier_id,
            supplier_name=supplier.name if supplier else None,
            vendor_product_id=row.vendor_product_id,
            vendor_product=VendorProductLinkRead.model_validate(vp) if vp else None,
            is_primary=row.is_primary,
            lead_time_days=row.lead_time_days,
            unit_cost=row.unit_cost,
            notes=row.notes,
            created_at=row.created_at,
        ))
    return result


@router.put("/products/{product_id}/suppliers", response_model=list[ProductSupplierRead])
def upsert_product_suppliers(
    product_id: int,
    suppliers: list[ProductSupplierUpsert],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> list[ProductSupplierRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    for s in suppliers:
        company = db.get(Company, s.supplier_id)
        if company is None:
            raise HTTPException(status_code=404, detail=f"Supplier {s.supplier_id} not found")

    primary_count = sum(1 for s in suppliers if s.is_primary)
    if primary_count > 1:
        raise HTTPException(status_code=400, detail="Only one supplier can be marked as primary")

    existing = list(db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product_id)
    ).all())
    for row in existing:
        db.delete(row)
    db.flush()

    result = []
    for s in suppliers:
        row = ProductSupplier(
            product_id=product_id,
            supplier_id=s.supplier_id,
            vendor_product_id=s.vendor_product_id,
            is_primary=s.is_primary,
            lead_time_days=s.lead_time_days,
            unit_cost=s.unit_cost,
            notes=s.notes,
        )
        # Keep the supplier company in sync with the linked vendor catalog item
        # when it carries a vendor, so restock/reorder flows resolve the supplier.
        if s.vendor_product_id:
            vp = db.get(VendorProduct, s.vendor_product_id)
            if vp is None:
                raise HTTPException(
                    status_code=404, detail=f"Vendor product {s.vendor_product_id} not found"
                )
            if vp.vendor_id is not None:
                row.supplier_id = vp.vendor_id
            # Inherit a scannable barcode from the vendor catalog (e.g. an EAN
            # imported from Thomann) so the product can be scanned at receiving
            # without manual entry.
            if vp.barcode and not product.barcode:
                product.barcode = vp.barcode
            # A link must carry a price: either the catalog item's own cost or a
            # manually entered one. Otherwise the resulting PO line would have no
            # cost, which is almost always a mistake.
            if s.unit_cost is None and vp.unit_cost is None:
                raise HTTPException(
                    status_code=400,
                    detail="Linked vendor item has no unit cost; enter a unit cost or choose a priced item.",
                )
            # Carry the catalog price onto the supplier link when the caller
            # didn't supply one, so restock/PO building always has a unit cost.
            if s.unit_cost is None:
                row.unit_cost = vp.unit_cost
        db.add(row)
        db.flush()
        supplier = db.get(Company, s.supplier_id)
        vp = db.get(VendorProduct, row.vendor_product_id) if row.vendor_product_id else None
        result.append(ProductSupplierRead(
            id=row.id,
            product_id=row.product_id,
            supplier_id=row.supplier_id,
            supplier_name=supplier.name if supplier else None,
            vendor_product_id=row.vendor_product_id,
            vendor_product=VendorProductLinkRead.model_validate(vp) if vp else None,
            is_primary=row.is_primary,
            lead_time_days=row.lead_time_days,
            unit_cost=row.unit_cost,
            notes=row.notes,
            created_at=row.created_at,
        ))

    if suppliers:
        primary = next((s for s in suppliers if s.is_primary), None)
        if primary:
            supplier = db.get(Company, primary.supplier_id)
            product.supplier_name = supplier.name if supplier else product.supplier_name
    else:
        product.supplier_name = None

    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product_id})
    return result


@router.post("/products/{product_id}/suppliers/{link_id}/reorder")
def reorder_product_supplier(
    product_id: int,
    link_id: int,
    body: ProductReorderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    """Create a restock line for the product from its linked vendor catalog item.

    Adds the line to an existing draft/partial purchase order for the same vendor
    (when ``po_id`` is given and matches), or opens a new draft PO for that
    vendor when ``po_id`` is omitted.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    link = db.get(ProductSupplier, link_id)
    if link is None or link.product_id != product_id:
        raise HTTPException(status_code=404, detail="Supplier link not found")
    if not link.vendor_product_id:
        raise HTTPException(
            status_code=400, detail="Supplier link has no linked vendor catalog item"
        )
    vp = db.get(VendorProduct, link.vendor_product_id)
    if vp is None:
        raise HTTPException(status_code=404, detail="Vendor catalog item not found")
    vendor_id = vp.vendor_id
    if vendor_id is None:
        raise HTTPException(
            status_code=400, detail="Vendor catalog item has no supplier company"
        )

    qty = body.qty or product.min_order_qty or 1
    if qty <= 0:
        qty = 1

    extra = ManualPOItem(
        name=product.name,
        sku=vp.sku,
        qty=qty,
        unit_cost=float(vp.unit_cost) if vp.unit_cost is not None else None,
        currency=vp.currency,
        vendor_company_id=vendor_id,
        vendor_product_id=vp.id,
        product_id=product.id,
        is_restock=True,
    )

    if body.po_id is not None:
        po = db.get(PurchaseOrder, body.po_id)
        if po is None:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        if po.supplier_company_id != vendor_id:
            raise HTTPException(
                status_code=400,
                detail="Purchase order supplier does not match the vendor item's supplier",
            )
        if po.status not in OPEN_PO_STATUSES:
            raise HTTPException(
                status_code=400, detail="Can only reorder onto a draft or partial PO"
            )
        po = add_lines_to_po(db, po.id, [], extra_items=[extra])
    else:
        pos = build_purchase_orders(db, [], extra_items=[extra], include_restock=False)
        po = pos[0]

    line = next(
        (l for l in po.lines if l.product_id == product.id and l.is_restock), None
    )
    if line is None:
        raise HTTPException(
            status_code=400,
            detail="Restock line was not created for this product",
        )
    db.refresh(po)
    return {"po_id": po.id, "po_number": po.po_number, "line_id": line.id}


# ---------------------------------------------------------------------------
# Low Stock
# ---------------------------------------------------------------------------

@router.get("/low-stock")
def list_low_stock(db: Session = Depends(get_db)) -> list[dict]:
    products = list(db.scalars(
        select(Product).where(Product.min_stock_level.isnot(None))
    ).all())

    available = bulk_stock.stock_for_reorder(db, products)
    results = []
    for product in products:
        device_count = available.get(product.id, 0)
        if device_count < product.min_stock_level:
            primary_supplier_name = product.supplier_name
            primary_supplier_id = None
            ps = db.scalar(
                select(ProductSupplier).where(
                    ProductSupplier.product_id == product.id,
                    ProductSupplier.is_primary.is_(True),
                )
            )
            if ps:
                primary_supplier_id = ps.supplier_id
                supplier = db.get(Company, ps.supplier_id)
                if supplier:
                    primary_supplier_name = supplier.name
            results.append({
                "product_id": product.id,
                "sku": product.sku,
                "name": product.name,
                "product_type": product.product_type,
                "tracking_mode": product.tracking_mode,
                "current_count": device_count,
                "min_stock_level": product.min_stock_level,
                "min_order_qty": product.min_order_qty,
                "primary_supplier_id": primary_supplier_id,
                "primary_supplier_name": primary_supplier_name,
            })

    return results



# --- Bulk (quantity-tracked) stock -------------------------------------------------


def _bulk_product_or_404(db: Session, product_id: int, *, lock: bool = False) -> Product:
    product = bulk_stock.lock_product(db, product_id) if lock else db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def _product_stock_read(db: Session, product: Product) -> ProductStockRead:
    if not bulk_stock.is_bulk(product):
        return ProductStockRead(product_id=product.id, tracking_mode=product.tracking_mode or "serialized")
    levels = _bulk_levels_read(db, product.id)
    out = bulk_stock.out_by_job(db, product.id)
    jobs = {job.id: job for job in db.scalars(select(Job).where(Job.id.in_(list(out)))).all()} if out else {}
    out_on_jobs = [
        BulkJobOutRead(
            job_id=job_id,
            job_code=jobs[job_id].job_code if job_id in jobs else str(job_id),
            job_status=jobs[job_id].status if job_id in jobs else None,
            quantity=quantity,
        )
        for job_id, quantity in sorted(out.items())
    ]
    return ProductStockRead(
        product_id=product.id,
        tracking_mode=product.tracking_mode,
        consumable=bulk_stock.is_consumable(product),
        on_hand=sum(level.on_hand for level in levels),
        out=sum(out.values()),
        levels=levels,
        out_on_jobs=out_on_jobs,
    )


def _stock_changed(product_id: int, action: str) -> None:
    emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": action, "id": product_id})


@router.get("/products/{product_id}/stock", response_model=ProductStockRead)
def get_product_stock(product_id: int, db: Session = Depends(get_db)) -> ProductStockRead:
    """Where a bulk product's units are: on the shelf per location, and out per job."""
    return _product_stock_read(db, _bulk_product_or_404(db, product_id))


@router.post("/products/{product_id}/stock/receive", response_model=ProductStockRead)
def receive_bulk_stock(
    product_id: int,
    payload: BulkReceiveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> ProductStockRead:
    """Put units of a bulk product into stock without a purchase order (e.g. stock you already had)."""
    product = _bulk_product_or_404(db, product_id, lock=True)
    bulk_stock.receive(db, product, payload.quantity, payload.zone_id, user_id=current_user.id)
    db.commit()
    _stock_changed(product.id, "receive")
    return _product_stock_read(db, product)


@router.post("/products/{product_id}/stock/count", response_model=ProductStockRead)
def count_bulk_stock(
    product_id: int,
    payload: BulkCountRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> ProductStockRead:
    """Set the units in one location to what was counted on the shelf."""
    product = _bulk_product_or_404(db, product_id, lock=True)
    movement = bulk_stock.count(db, product, payload.zone_id, payload.counted, user_id=current_user.id)
    db.commit()
    if movement is not None:
        _stock_changed(product.id, "count")
    return _product_stock_read(db, product)


@router.post("/products/{product_id}/stock/move", response_model=ProductStockRead)
def move_bulk_stock(
    product_id: int,
    payload: BulkMoveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> ProductStockRead:
    product = _bulk_product_or_404(db, product_id, lock=True)
    bulk_stock.move(db, product, payload.quantity, payload.from_zone_id, payload.to_zone_id, user_id=current_user.id)
    db.commit()
    _stock_changed(product.id, "move")
    return _product_stock_read(db, product)


@router.get("/jobs/{job_id}/bulk-stock", response_model=list[JobBulkLineRead])
def list_job_bulk_stock(job_id: int, db: Session = Depends(get_db)) -> list[JobBulkLineRead]:
    """Bulk products that went out on a job: units still out, and units booked as used."""
    if db.get(Job, job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return [JobBulkLineRead(**line) for line in bulk_stock.job_bulk_lines(db, job_id)]


@router.post("/jobs/{job_id}/consumables/return", response_model=ConsumableReturnResult)
def return_job_consumables(
    job_id: int,
    payload: ConsumableReturnRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> ConsumableReturnResult:
    """Count consumables back in from a job, also after it is completed.

    The returned units go back on the shelf and whatever is still out is booked
    as used. Returning 0 books it all as used.
    """
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    product_ids = [item.product_id for item in payload.items]
    if len(set(product_ids)) != len(product_ids):
        raise HTTPException(status_code=400, detail="Each product can only be listed once")
    lines = []
    for item in sorted(payload.items, key=lambda row: row.product_id):
        product = _bulk_product_or_404(db, item.product_id, lock=True)
        returned, consumed = bulk_stock.settle_consumable(
            db, product, job, item.returned_quantity, to_zone_id=item.zone_id, user_id=current_user.id
        )
        if returned or consumed:
            # Nothing of it is out on the job any more: what came back is on the
            # shelf and the rest is used, so job and product checks for units
            # still out (delete, returns due) no longer count it.
            req = db.scalar(
                select(JobRequirement)
                .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
                .with_for_update()
            )
            if req is not None:
                req.quantity_picked = max(int(req.quantity_picked or 0) - returned - consumed, 0)
            job_returns.product_returned(db, job.id, product.id, current_user.id)
        lines.append(
            ConsumableReturnResultLine(product_id=product.id, returned_quantity=returned, consumed_quantity=consumed)
        )
    db.commit()
    for line in lines:
        _stock_changed(line.product_id, "consumable_return")
    emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "consumable_return", "id": job.id})
    return ConsumableReturnResult(job_id=job.id, lines=lines)
