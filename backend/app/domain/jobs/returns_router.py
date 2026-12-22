"""Return check-in endpoints: the per-job check-in, its exceptions, closing a job
with gear still out, the follow-up list and releasing quarantined devices."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin, require_editor, require_warehouse
from app.domain.auth.models import User
from app.domain.history.models import EntityEditHistory
from app.domain.inventory.models import Device, DeviceMaintenance
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, ReturnException
from app.domain.jobs.router import update_job
from app.domain.jobs.schemas import (
    ChargeBackRequest,
    JobCheckInRead,
    JobCloseRequest,
    JobRead,
    JobUpdate,
    QuarantineReleaseRequest,
    ReturnExceptionCreate,
    ReturnExceptionRead,
    ReturnFoundRequest,
    ReturnSettings,
)
from app.domain.notifications import events as notification_events
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/returns", tags=["returns"], dependencies=[Depends(get_current_user)])


def _job_or_404(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _announce(job_id: int, action: str) -> None:
    emit_realtime_event("jobs.updated", {"entity": "return_exception", "action": action, "id": job_id})
    emit_realtime_event("inventory.updated", {"entity": "return_exception", "action": action, "id": job_id})


@router.get("/jobs/{job_id}", response_model=JobCheckInRead)
def read_job_check_in(job_id: int, db: Session = Depends(get_db)) -> dict:
    return job_returns.check_in_view(db, _job_or_404(db, job_id))


@router.post("/jobs/{job_id}/exceptions", response_model=JobCheckInRead)
def create_return_exception(
    job_id: int,
    payload: ReturnExceptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    job = _job_or_404(db, job_id)
    exception = job_returns.record_exception(db, job, payload, current_user.id)
    db.commit()
    _announce(job.id, payload.kind)
    if payload.kind == "damaged":
        emit_realtime_event("inventory.updated", {"entity": "defect_report", "action": "create", "device_id": payload.device_id})
        notification_events.defect_reported(exception.defect_report_id, current_user.id)
    return job_returns.check_in_view(db, job)


@router.post("/jobs/{job_id}/close", response_model=JobRead)
def close_job(
    job_id: int,
    payload: JobCloseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> Job:
    """Complete or cancel a job, saying first what happens to gear still out."""
    job = _job_or_404(db, job_id)
    if current_user.role == "warehouse" and "cancelled" in (payload.status, job.status):
        raise HTTPException(status_code=403, detail="Only admins and managers can cancel or restore a job")
    settled = 0
    if job.status not in job_returns.CLOSED_JOB_STATUSES:
        settled = job_returns.settle_before_close(db, job, payload.status, payload.outstanding, current_user.id)
    # update_job commits, records history and queues the status for Twenty like any other edit.
    result = update_job(job.id, JobUpdate(status=payload.status), db, current_user, None)
    if settled:
        # Undoing the status reopens the job but does not bring the gear back.
        entry = db.scalar(
            select(EntityEditHistory)
            .where(EntityEditHistory.entity_type == "job", EntityEditHistory.entity_id == job.id)
            .order_by(EntityEditHistory.id.desc())
            .limit(1)
        )
        if entry is not None:
            entry.reversible = False
            effect = (
                "gear marked missing (not undone)"
                if payload.outstanding == "mark_missing"
                else "gear put on the return follow-up list (not undone)"
            )
            entry.side_effects_json = [*(entry.side_effects_json or []), effect]
            db.commit()
    _announce(job.id, "close")
    return result


@router.get("/follow-ups", response_model=list[ReturnExceptionRead])
def list_follow_ups(db: Session = Depends(get_db)) -> list[dict]:
    return job_returns.follow_ups(db)


@router.post("/follow-ups/{exception_id}/write-off", response_model=ReturnExceptionRead)
def write_off_follow_up(
    exception_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    row = db.scalar(select(ReturnException).where(ReturnException.id == exception_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    job_returns.write_off(db, row, current_user.id)
    db.commit()
    _announce(row.job_id, "write_off")
    return job_returns.exception_read(db, row)


@router.post("/follow-ups/{exception_id}/found", response_model=ReturnExceptionRead)
def found_follow_up(
    exception_id: int,
    payload: ReturnFoundRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    """Missing counted units turned up. (A missing device is found by scanning it in.)"""
    row = db.scalar(select(ReturnException).where(ReturnException.id == exception_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    job_returns.find_missing_units(db, row, payload.quantity, to_zone_id=payload.zone_id, user_id=current_user.id)
    db.commit()
    _announce(row.job_id, "found")
    if row.product_id is not None:
        emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": "found", "id": row.product_id})
    return job_returns.exception_read(db, row)


@router.post("/exceptions/{exception_id}/charge-back", response_model=ReturnExceptionRead)
def charge_back(
    exception_id: int,
    payload: ChargeBackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    """Bill the customer for a missing or damaged item: a pending charge-back on the job."""
    row = db.scalar(select(ReturnException).where(ReturnException.id == exception_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Return exception not found")
    tx = job_returns.add_charge_back(db, row, payload.amount)
    db.commit()
    _announce(row.job_id, "charge_back")
    emit_realtime_event("finance.updated", {"entity": "transaction", "action": "create", "id": tx.id})
    return job_returns.exception_read(db, row)


@router.get("/settings", response_model=ReturnSettings)
def read_return_settings(db: Session = Depends(get_db)) -> dict:
    return job_returns.get_settings(db)


@router.put("/settings", response_model=ReturnSettings)
def update_return_settings(
    payload: ReturnSettings,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    result = job_returns.save_settings(db, payload.follow_up_days)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "returns", "action": "update", "id": 0})
    return result


@router.post("/devices/{device_id}/release-quarantine", status_code=204)
def release_quarantine(
    device_id: int,
    payload: QuarantineReleaseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> None:
    """The check is done: log it and make the device available again."""
    device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    job_returns.release_quarantine(db, device, current_user.id)
    db.add(
        DeviceMaintenance(
            device_id=device.id,
            maintenance_type=payload.check_type,
            status="completed",
            completed_date=date.today(),
            notes=(payload.notes or "").strip() or None,
        )
    )
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "device", "action": "release_quarantine", "id": device.id})
