"""Maintenance tasks, schedules and their comments."""

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    track_update,
)
from app.domain.inventory.inventory_rules import (
    _validate_maintenance_interval_mode,
    _validate_maintenance_payload,
    _validate_maintenance_status,
    _validate_maintenance_type,
)
from app.domain.inventory.models import (
    Device,
    DeviceMaintenance,
    DeviceMaintenanceSchedule,
    MaintenanceComment,
    Product,
)
from app.domain.inventory.schemas import (
    BulkDeleteRequest,
    BulkOperationResult,
    DeviceMaintenanceBulkUpdateRequest,
    DeviceMaintenanceComplete,
    DeviceMaintenanceCreate,
    DeviceMaintenanceRead,
    DeviceMaintenanceUpdate,
    MaintenanceBulkScheduleRequest,
    MaintenanceCommentCreate,
    MaintenanceCommentRead,
    MaintenanceCommentUpdate,
    MaintenanceScheduleBulkUpdateRequest,
    MaintenanceScheduleRead,
    MaintenanceScheduleUpdate,
)
from app.domain.inventory.serializers import _to_maintenance_read, _to_schedule_read
from app.domain.notifications import events as notification_events
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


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
def create_maintenance(payload: DeviceMaintenanceCreate, db: Session = Depends(get_db), current_user: User = Depends(require_editor)) -> DeviceMaintenanceRead:
    data = payload.model_dump()
    _validate_maintenance_payload(db, data)

    if data.get("status") == "completed" and data.get("completed_date") is None:
        data["completed_date"] = date.today()

    record = DeviceMaintenance(**data)
    db.add(record)
    db.commit()
    db.refresh(record)
    emit_realtime_event("inventory.updated", {"entity": "maintenance", "action": "create", "id": record.id, "device_id": record.device_id})
    if record.status == "scheduled":
        notification_events.maintenance_scheduled([record.id], current_user.id)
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
    current_user: User = Depends(require_editor),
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
    notification_events.maintenance_scheduled([record.id for record in created], current_user.id)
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
