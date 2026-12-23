"""Defect reports, their comments and the defect timeline."""



from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor, require_warehouse
from app.domain.auth.models import User
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    track_update,
)
from app.domain.inventory.inventory_rules import (
    _normalize_defect_report_text_fields,
    _update_device_on_defect_change,
    _validate_defect_report_payload,
    _validate_defect_status,
)
from app.domain.inventory.models import (
    DefectComment,
    DefectReport,
    Device,
    DeviceMaintenance,
    Product,
)
from app.domain.inventory.schemas import (
    DefectCommentCreate,
    DefectCommentRead,
    DefectCommentUpdate,
    DefectReportCreate,
    DefectReportRead,
    DefectReportUpdate,
    DefectTimelineEntry,
)
from app.domain.inventory.serializers import _hydrate_defect_report_read, _to_defect_report_read
from app.domain.notifications import events as notification_events
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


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
    current_user: User = Depends(require_warehouse),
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
    notification_events.defect_reported(report.id, current_user.id)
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
    previous_device_id = report.device_id
    for key, value in updates.items():
        setattr(report, key, value)
    _update_device_on_defect_change(db, report.device_id)
    if previous_device_id != report.device_id:
        # Reported on the wrong device: that one is not damaged after all.
        _update_device_on_defect_change(db, previous_device_id)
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
    current_user: User = Depends(require_warehouse),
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


def _get_defect_report_or_404(db: Session, report_id: int) -> DefectReport:
    row = db.get(DefectReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Defect report not found")
    return row
