from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.history.models import EntityEditHistory
from app.domain.history.schemas import (
    FlushPendingRequest,
    FlushPendingResult,
    HistoryEntryRead,
    HistoryStateRead,
    UndoRequest,
    UndoResult,
)
from app.domain.history.service import (
    AutoSaveMeta,
    _state,
    capture_before,
    record_action,
    record_change,
)
from app.domain.jobs.models import JobRequirement
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(
    prefix="/history", tags=["history"], dependencies=[Depends(get_current_user)]
)


def _to_read(row: EntityEditHistory) -> HistoryEntryRead:
    return HistoryEntryRead(
        id=row.id,
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        actor_user_id=row.actor_user_id,
        actor_name=row.actor_name,
        created_at=row.created_at,
        summary=row.summary,
        changes=row.changes_json or {},
        before=row.before_json or {},
        after=row.after_json or {},
        source=row.source,
        action=row.action,
        state=row.state,
        revision=row.revision,
        reversible=row.reversible,
        side_effects=row.side_effects_json or [],
        undo_of_id=row.undo_of_id,
        can_undo=row.state == "applied" and row.reversible,
    )


def _apply_patch(
    db: Session, entity_type: str, entity_id: int, patch: dict, actor: User, meta: AutoSaveMeta
) -> None:
    """Apply a field patch through the entity's real update endpoint."""
    if entity_type == "job":
        from app.domain.jobs.router import update_job
        from app.domain.jobs.schemas import JobUpdate

        update_job(entity_id, JobUpdate(**patch), db, actor, meta)
    elif entity_type == "company":
        from app.domain.customers.router import update_company
        from app.domain.customers.schemas import CompanyUpdate

        update_company(entity_id, CompanyUpdate(**patch), db, actor, meta)
    elif entity_type == "person":
        from app.domain.customers.router import update_person
        from app.domain.customers.schemas import PersonUpdate

        update_person(entity_id, PersonUpdate(**patch), db, actor, meta)
    elif entity_type == "venue":
        from app.domain.venues.router import update_venue
        from app.domain.venues.schemas import VenueUpdate

        update_venue(entity_id, VenueUpdate(**patch), db, actor, meta)
    elif entity_type == "product":
        from app.domain.inventory.routes.products import update_product
        from app.domain.inventory.schemas import ProductUpdate

        update_product(entity_id, ProductUpdate(**patch), db, actor, meta)
    elif entity_type == "device":
        from app.domain.inventory.routes.devices import update_device
        from app.domain.inventory.schemas import DeviceUpdate

        update_device(entity_id, DeviceUpdate(**patch), db, actor, meta)
    elif entity_type == "maintenance":
        from app.domain.inventory.routes.maintenance import update_maintenance
        from app.domain.inventory.schemas import DeviceMaintenanceUpdate

        update_maintenance(entity_id, DeviceMaintenanceUpdate(**patch), db, actor, meta)
    elif entity_type == "maintenance_schedule":
        from app.domain.inventory.routes.maintenance import update_maintenance_schedule
        from app.domain.inventory.schemas import MaintenanceScheduleUpdate

        update_maintenance_schedule(entity_id, MaintenanceScheduleUpdate(**patch), db, actor, meta)
    elif entity_type == "defect_report":
        from app.domain.inventory.routes.defects import update_defect_report
        from app.domain.inventory.schemas import DefectReportUpdate

        update_defect_report(entity_id, DefectReportUpdate(**patch), db, actor, meta)
    elif entity_type == "project":
        from app.domain.projects.router import update_project
        from app.domain.projects.schemas import ProjectUpdate

        update_project(entity_id, ProjectUpdate(**patch), db, actor, meta)
    elif entity_type == "job_requirement":
        from app.domain.jobs.router import update_requirement
        from app.domain.jobs.schemas import JobRequirementUpdate

        update_requirement(entity_id, JobRequirementUpdate(**patch), db, actor, meta)
    elif entity_type == "case_settings":
        if not actor.is_admin:
            raise HTTPException(status_code=403, detail="Admin role required")
        from app.domain.cases.router import update_case_settings
        from app.domain.cases.schemas import CaseSettingsUpdate

        update_case_settings(CaseSettingsUpdate.model_validate(patch), db, actor, meta)
    elif entity_type == "company_profile":
        if not actor.is_admin:
            raise HTTPException(status_code=403, detail="Admin role required")
        from app.domain.settings.routes.company import update_company_profile
        from app.domain.storage.schemas import CompanyProfileUpdate

        update_company_profile(CompanyProfileUpdate(**patch), db, actor, meta)
    elif entity_type == "quote_settings":
        if not actor.is_admin:
            raise HTTPException(status_code=403, detail="Admin role required")
        from app.domain.quotes.router import update_quotes_settings_endpoint

        update_quotes_settings_endpoint(patch, db, actor, meta)
    elif entity_type == "purchase_order":
        from app.domain.purchasing.router import update_purchase_order
        from app.domain.purchasing.schemas import POUpdateRequest

        update_purchase_order(entity_id, POUpdateRequest(**patch), db, actor, meta)
    elif entity_type == "purchase_order_line":
        from app.domain.purchasing.models import PurchaseOrderLine
        from app.domain.purchasing.router import update_purchase_order_line
        from app.domain.purchasing.schemas import POLineUpdateRequest

        line = db.get(PurchaseOrderLine, entity_id)
        if line is None:
            raise HTTPException(status_code=404, detail="Purchase order line not found")
        update_purchase_order_line(line.po_id, entity_id, POLineUpdateRequest(**patch), db, actor, meta)
    elif entity_type == "crew_member":
        from app.domain.crew.router import update_crew_member
        from app.domain.crew.schemas import CrewMemberUpdate

        update_crew_member(entity_id, CrewMemberUpdate(**patch), db, actor, meta)
    elif entity_type == "crew_role":
        from app.domain.crew.router import update_crew_role
        from app.domain.crew.schemas import CrewRoleUpdate

        update_crew_role(entity_id, CrewRoleUpdate(**patch), db, actor, meta)
    elif entity_type == "job_crew_requirement":
        from app.domain.crew.models import JobCrewRequirement
        from app.domain.crew.router import update_job_crew_requirement
        from app.domain.crew.schemas import JobCrewRequirementUpdate

        row = db.get(JobCrewRequirement, entity_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Crew requirement not found")
        update_job_crew_requirement(row.job_id, entity_id, JobCrewRequirementUpdate(**patch), db, actor, meta)
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported entity type: {entity_type}")


def _restore_requirement_row(
    db: Session, entity_id: int, payload: dict, actor: User, source: str
) -> None:
    row = db.get(JobRequirement, entity_id)
    if row is None:
        allowed = {
            "job_id", "product_id", "vendor_product_id", "unit_price", "quantity_required",
            "quantity_picked", "is_scannable", "notes", "label",
        }
        clean = {k: v for k, v in payload.items() if k in allowed and k != "id"}
        clean.setdefault("job_id", payload.get("job_id"))
        row = JobRequirement(id=entity_id, **clean)
        db.add(row)
        db.flush()
        emit_realtime_event(
            "jobs.updated",
            {"entity": "requirement", "action": "create", "id": entity_id, "job_id": row.job_id},
        )
        record_action(
            db,
            entity_type="job_requirement",
            entity_id=entity_id,
            action="create",
            payload=payload,
            actor=actor,
            meta=AutoSaveMeta(source=source),
        )


def _remove_requirement_row(db: Session, entity_id: int, actor: User, source: str) -> None:
    row = db.get(JobRequirement, entity_id)
    if row is None:
        return
    job_id, payload = row.job_id, capture_before(row, row.__table__.columns.keys())
    db.delete(row)
    db.flush()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "requirement", "action": "delete", "id": entity_id, "job_id": job_id},
    )
    record_action(
        db,
        entity_type="job_requirement",
        entity_id=entity_id,
        action="delete",
        payload=payload,
        actor=actor,
        meta=AutoSaveMeta(source=source),
    )


def _restore_po_line_row(db: Session, entity_id: int, payload: dict, actor: User, source: str) -> None:
    from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
    from app.domain.purchasing import service as purchasing

    row = db.get(PurchaseOrderLine, entity_id)
    if row is not None:
        return
    allowed = {column.name for column in PurchaseOrderLine.__table__.columns} - {"id"}
    clean = {key: value for key, value in payload.items() if key in allowed}
    row = PurchaseOrderLine(id=entity_id, **clean)
    db.add(row)
    db.flush()
    po = db.get(PurchaseOrder, row.po_id)
    if po is not None:
        try:
            purchasing.recompute_po_line(db, row, po)
            purchasing.recompute_po_totals(po)
        except Exception:  # noqa: BLE001, S110 - totals are best effort on undo
            pass
    db.flush()
    emit_realtime_event("purchasing.updated", {"entity": "po_line", "action": "create", "id": entity_id})
    record_action(
        db,
        entity_type="purchase_order_line",
        entity_id=entity_id,
        action="create",
        payload=payload,
        actor=actor,
        meta=AutoSaveMeta(source=source),
    )


def _remove_po_line_row(db: Session, entity_id: int, actor: User, source: str) -> None:
    from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
    from app.domain.purchasing import service as purchasing

    row = db.get(PurchaseOrderLine, entity_id)
    if row is None:
        return
    payload = capture_before(row, [column.name for column in PurchaseOrderLine.__table__.columns])
    po_id = row.po_id
    db.delete(row)
    db.flush()
    po = db.get(PurchaseOrder, po_id)
    if po is not None:
        try:
            purchasing.recompute_po_totals(po)
        except Exception:  # noqa: BLE001, S110
            pass
    emit_realtime_event("purchasing.updated", {"entity": "po_line", "action": "delete", "id": entity_id})
    record_action(
        db,
        entity_type="purchase_order_line",
        entity_id=entity_id,
        action="delete",
        payload=payload,
        actor=actor,
        meta=AutoSaveMeta(source=source),
    )


def _check_concurrency(
    db: Session, entry: EntityEditHistory, expected_revision: int | None, expect_after: bool = True
) -> None:
    state = _state(db, entry.entity_type, entry.entity_id, for_update=True)
    if expected_revision is not None and expected_revision != state.revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "This entity changed since the edit. Refresh before undoing.",
                "current_revision": state.revision,
                "expected_revision": expected_revision,
            },
        )
    if not entry.changes_json:
        return
    model = {
        "job": "app.domain.jobs.models.Job",
        "company": "app.domain.customers.models.Company",
        "person": "app.domain.customers.models.Person",
        "venue": "app.domain.venues.models.Venue",
        "product": "app.domain.inventory.models.Product",
        "project": "app.domain.projects.models.Project",
        "job_requirement": "app.domain.jobs.models.JobRequirement",
        "job_crew_requirement": "app.domain.crew.models.JobCrewRequirement",
        "device": "app.domain.inventory.models.Device",
        "maintenance": "app.domain.inventory.models.DeviceMaintenance",
        "maintenance_schedule": "app.domain.inventory.models.DeviceMaintenanceSchedule",
        "defect_report": "app.domain.inventory.models.DefectReport",
        "purchase_order": "app.domain.purchasing.models.PurchaseOrder",
        "purchase_order_line": "app.domain.purchasing.models.PurchaseOrderLine",
        "crew_member": "app.domain.crew.models.CrewMember",
        "crew_role": "app.domain.crew.models.CrewRole",
    }.get(entry.entity_type)
    if not model:
        return
    module_name, class_name = model.rsplit(".", 1)
    cls = getattr(__import__(module_name, fromlist=[class_name]), class_name)
    obj = db.get(cls, entry.entity_id)
    if obj is None:
        return
    current = capture_before(obj, list(entry.changes_json))
    side = "after" if expect_after else "before"
    mismatches = {
        key: {"expected": change.get(side), "actual": current.get(key)}
        for key, change in entry.changes_json.items()
        if current.get(key) != change.get(side)
    }
    if mismatches:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "One or more fields changed since this edit. Refresh before undoing.",
                "conflicts": mismatches,
                "current_revision": state.revision,
            },
        )


@router.get("/state", response_model=HistoryStateRead)
def get_history_state(
    entity_type: str, entity_id: int, db: Session = Depends(get_db)
) -> HistoryStateRead:
    state = _state(db, entity_type, entity_id)
    return HistoryStateRead(
        entity_type=entity_type, entity_id=entity_id, revision=state.revision
    )


@router.get("/entries", response_model=list[HistoryEntryRead])
def list_history(
    entity_type: str,
    entity_id: int,
    limit: int = 50,
    db: Session = Depends(get_db),
) -> list[HistoryEntryRead]:
    safe_limit = min(max(limit, 1), 500)
    rows = list(
        db.scalars(
            select(EntityEditHistory)
            .where(
                EntityEditHistory.entity_type == entity_type,
                EntityEditHistory.entity_id == entity_id,
            )
            .order_by(EntityEditHistory.created_at.desc(), EntityEditHistory.id.desc())
            .limit(safe_limit)
        ).all()
    )
    return [_to_read(row) for row in rows]


@router.post("/entries", response_model=HistoryEntryRead)
def create_history_entry(
    payload: dict, db: Session = Depends(get_db), actor: User = Depends(require_editor)
) -> HistoryEntryRead:
    meta = AutoSaveMeta(
        client_edit_id=str(payload.get("clientEditId") or "")[:64] or None,
        coalesce_key=str(payload.get("coalesceKey") or "")[:128] or None,
        summary=str(payload.get("summary") or "")[:500],
        fields=list(payload.get("fields") or []),
        reversible=bool(payload.get("reversible", True)),
        side_effects=list(payload.get("sideEffects") or []),
        action=str(payload.get("action") or "update"),
    )
    row = record_change(
        db,
        entity_type=str(payload.get("entityType") or ""),
        entity_id=int(payload.get("entityId") or 0),
        before=payload.get("before") or {},
        after=payload.get("after") or {},
        actor=actor,
        meta=meta,
    )
    if row is None:
        raise HTTPException(status_code=400, detail="No changes to record")
    db.commit()
    return _to_read(row)


def _resolve_entry(db: Session, entry_id: int) -> EntityEditHistory:
    entry = db.get(EntityEditHistory, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="History entry not found")
    return entry


def _apply_direction(
    db: Session,
    entry: EntityEditHistory,
    undo: bool,
    actor: User,
    expected_revision: int | None,
    confirm_external: bool,
) -> UndoResult:
    if entry.state == ("undone" if undo else "applied"):
        raise HTTPException(status_code=409, detail="This change is already in that state")
    if not entry.reversible and not confirm_external:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "This change has external effects that cannot be undone.",
                "side_effects": entry.side_effects_json or [],
            },
        )

    _check_concurrency(db, entry, expected_revision, expect_after=undo)
    direction = "undo" if undo else "redo"
    meta = AutoSaveMeta(
        source=direction,
        summary=f"{'Undo' if undo else 'Redo'}: {entry.summary}",
        reversible=True,
        side_effects=[],
    )

    if entry.action in {"create", "delete"} and entry.entity_type in {"job_requirement", "purchase_order_line"}:
        restore = entry.action == "delete" if undo else entry.action == "create"
        payload = entry.after_json or entry.before_json or {}
        if entry.entity_type == "job_requirement":
            if restore:
                _restore_requirement_row(db, entry.entity_id, payload, actor, direction)
            else:
                _remove_requirement_row(db, entry.entity_id, actor, direction)
        elif restore:
            _restore_po_line_row(db, entry.entity_id, payload, actor, direction)
        else:
            _remove_po_line_row(db, entry.entity_id, actor, direction)
    else:
        before = {k: v.get("before") for k, v in (entry.changes_json or {}).items()}
        after = {k: v.get("after") for k, v in (entry.changes_json or {}).items()}
        try:
            _apply_patch(db, entry.entity_type, entry.entity_id, before if undo else after, actor, meta)
        except ValidationError as exc:
            # The old value was saved before a rule that now refuses it.
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The earlier value is no longer allowed",
            ) from exc

    entry.state = "undone" if undo else "applied"
    db.flush()
    state = _state(db, entry.entity_type, entry.entity_id)
    new_row = db.get(EntityEditHistory, state.last_entry_id) if state.last_entry_id else None
    if new_row is not None and new_row.id != entry.id:
        new_row.undo_of_id = entry.id
    db.commit()
    return UndoResult(
        entry=_to_read(entry),
        revision=state.revision,
        skipped_side_effects=list(entry.side_effects_json or []),
    )


@router.post("/entries/{entry_id}/undo", response_model=UndoResult)
def undo_entry(
    entry_id: int,
    payload: UndoRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_editor),
) -> UndoResult:
    return _apply_direction(db, _resolve_entry(db, entry_id), True, actor, payload.expected_revision, payload.confirm_external)


@router.post("/entries/{entry_id}/redo", response_model=UndoResult)
def redo_entry(
    entry_id: int,
    payload: UndoRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_editor),
) -> UndoResult:
    return _apply_direction(db, _resolve_entry(db, entry_id), False, actor, payload.expected_revision, payload.confirm_external)


@router.post("/flush-pending", response_model=FlushPendingResult)
def flush_pending(
    payload: FlushPendingRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_editor),
) -> FlushPendingResult:
    """Apply the last dirty edits when the page unloads (keepalive request)."""
    result = FlushPendingResult()
    for edit in payload.edits:
        meta_data = edit.meta or {}
        meta = AutoSaveMeta(
            client_edit_id=str(meta_data.get("clientEditId") or "")[:64] or None,
            coalesce_key=str(meta_data.get("coalesceKey") or "")[:128] or None,
            summary=str(meta_data.get("summary") or "")[:500],
            fields=list(meta_data.get("fields") or []),
            reversible=bool(meta_data.get("reversible", True)),
            side_effects=list(meta_data.get("sideEffects") or []),
            action=str(meta_data.get("action") or "update"),
            expected_revision=(
                int(meta_data["expectedRevision"])
                if meta_data.get("expectedRevision") is not None else None
            ),
        )
        try:
            state_row = _state(db, edit.entity_type, edit.entity_id)
            if meta.expected_revision is not None and meta.expected_revision != state_row.revision:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Stale revision for {edit.entity_type}:{edit.entity_id}",
                )
            if edit.entity_type in {"job_requirement", "purchase_order_line"} and meta.action in {"create", "delete"}:
                if meta.action == "create":
                    if edit.entity_type == "job_requirement":
                        _restore_requirement_row(db, edit.entity_id, edit.patch, actor, "ui")
                    else:
                        _restore_po_line_row(db, edit.entity_id, edit.patch, actor, "ui")
                elif edit.entity_type == "job_requirement":
                    _remove_requirement_row(db, edit.entity_id, actor, "ui")
                else:
                    _remove_po_line_row(db, edit.entity_id, actor, "ui")
            else:
                _apply_patch(db, edit.entity_type, edit.entity_id, edit.patch, actor, meta)
            result.applied += 1
        except Exception as exc:  # noqa: BLE001 - keep flushing the remaining edits
            result.failed.append(f"{edit.entity_type}:{edit.entity_id}: {exc}")
            db.rollback()
    db.commit()
    return result
