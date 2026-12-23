"""Devices: list, create, update, component devices and bulk edits."""



from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.pagination import PaginatedResponse, PaginationParams, paginate_query
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.crew.models import CrewMember
from app.domain.customers.models import Person
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    track_update,
)
from app.domain.inventory.inventory_rules import (
    _check_transition_or_409,
    _generate_asset_tag,
    _initial_status_or_409,
    _refuse_devices_for_bulk,
    _refuse_devices_out_on_job,
    _validate_device_product_and_location,
    is_inside,
)
from app.domain.inventory.models import (
    Device,
    Product,
    StockMovement,
    Zone,
)
from app.domain.inventory.movements import (
    move_case_contents,
    move_device,
    set_device_status,
)
from app.domain.inventory.schemas import (
    BulkDeleteRequest,
    BulkOperationResult,
    DeviceBulkUpdateRequest,
    DeviceCreate,
    DeviceRead,
    DeviceUpdate,
    InventoryCheckedOutDeviceRead,
    ProductDevicesBulkCreate,
)
from app.domain.inventory.serializers import _to_device_read
from app.domain.jobs.models import Job
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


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

    # Batch-load products and owners: the product's owner counts when a device has none
    product_ids = {d.product_id for d in rows if d.product_id is not None}
    product_cache: dict[int, Product] = {
        product.id: product
        for product in db.scalars(select(Product).where(Product.id.in_(product_ids)))
    }
    owner_ids = {d.owner_crew_id for d in rows} | {product.owner_crew_id for product in product_cache.values()}
    owner_ids.discard(None)
    crew_cache: dict[int, CrewMember] = {}
    if owner_ids:
        owners = select(CrewMember).where(CrewMember.id.in_(owner_ids)).options(
            selectinload(CrewMember.user), selectinload(CrewMember.person).selectinload(Person.company)
        )
        crew_cache = {member.id: member for member in db.scalars(owners)}

    results = []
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

    filtered_rows: list[InventoryCheckedOutDeviceRead] = []
    for device, product, zone in base_rows:
        if device.current_job_id != job.id:
            continue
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
    _validate_device_product_and_location(db, updates, {device.id})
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
    contents: list[StockMovement] = []
    if "location_zone_id" in updates:
        zone_id = updates.pop("location_zone_id")
        if move_device(db, device, zone_id, user_id=current_user.id) is not None:
            contents = move_case_contents(db, device, zone_id, user_id=current_user.id)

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
    for device_id in [device.id, *(row.device_id for row in contents)]:
        emit_realtime_event("inventory.updated", {"entity": "device", "action": "update", "id": device_id})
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
        if is_inside(db, Device.parent_component_device_id, device_id, {comp_id}):
            raise HTTPException(status_code=400, detail="A device cannot be a component of itself or of its own component")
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

    ids = sorted(set(payload.ids))
    _validate_device_product_and_location(db, updates, set(ids))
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
            if move_device(db, row, target_zone_id, user_id=current_user.id) is not None:
                move_case_contents(db, row, target_zone_id, user_id=current_user.id)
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
