"""Tell staff about events in the app: jobs, crew, defects and maintenance.

Call these functions after the commit. They only take ids and return at once: the
work happens on a small thread pool with its own database session, so a slow mail
server never slows a request, and a failed message never fails one.

Only staff are told. Customers are never contacted from here. The person who made
the change is left out. Settings and each user's own choices are applied later, in
``send_notification``.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Lock, Timer
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.history.service import capture_before
from app.domain.notifications.service import _company_default_locale, send_notification
from app.domain.warehouse.valkey import get_valkey
from app.services.email import resolve_smtp_config

logger = logging.getLogger(__name__)

# Job pages save while you type, so one message goes out when the changes have stopped.
JOB_UPDATE_QUIET_SECONDS = 120

# Changes to these fields matter to the people on a job. Notes, prices and the rest do not.
JOB_UPDATE_FIELDS = frozenset(
    {"status", "start_date", "end_date", "venue_id", "venue_name", "location_in_venue", "owner_id"}
)

_SWEDISH_VALUES = {
    "draft": "Utkast",
    "confirmed": "Bekräftad",
    "in_progress": "Pågår",
    "completed": "Avslutad",
    "cancelled": "Avbokad",
    "low": "Låg",
    "medium": "Medel",
    "high": "Hög",
    "critical": "Kritisk",
    "inspection": "Inspektion",
    "cleaning": "Rengöring",
    "repair": "Reparation",
    "calibration": "Kalibrering",
    "pat_test": "PAT-test",
    "scheduled": "Schemalagt",
    "modification": "Modifiering",
}

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify")
_changes_lock = Lock()
# Job id -> the timer of its latest change in this process.
_timers: dict[int, Timer] = {}
# Changes that are waiting to be told about, for when there is no Valkey to share them in.
_local_changes: dict[int, dict[str, Any]] = {}


def job_created(job_id: int, actor_id: int | None = None) -> None:
    _submit(_send_job_event, "job.created", job_id, [actor_id])


def job_completed(job_id: int, actor_id: int | None = None) -> None:
    """Also drops a waiting message about earlier changes: the job is over."""
    with _changes_lock:
        timer = _timers.pop(job_id, None)
        if timer is not None:
            timer.cancel()
        _store_change(job_id, None)
    _submit(_send_job_event, "job.completed", job_id, [actor_id])


def job_changed(job_id: int, before: dict[str, Any], actor_id: int | None = None) -> None:
    """Tell the job's people about it once nobody has changed it for a while.

    ``before`` has the earlier values of the changed fields, as ``capture_before``
    gives them. Nothing is sent when they are back by then.
    """
    before = {key: value for key, value in before.items() if key in JOB_UPDATE_FIELDS}
    if not before:
        return
    token = uuid.uuid4().hex
    timer = Timer(JOB_UPDATE_QUIET_SECONDS, _job_quiet, args=(job_id, token))
    timer.daemon = True
    with _changes_lock:
        waiting = _waiting_change(job_id) or {"actors": [], "before": {}}
        actors = waiting["actors"] if actor_id in waiting["actors"] else [*waiting["actors"], actor_id]
        _store_change(job_id, {"token": token, "actors": actors, "before": {**before, **waiting["before"]}})
        earlier = _timers.get(job_id)
        if earlier is not None:
            earlier.cancel()
        _timers[job_id] = timer
    timer.start()


def crew_assigned(assignment_id: int, actor_id: int | None = None) -> None:
    _submit(_send_crew_assigned, assignment_id, actor_id)


def defect_reported(report_id: int, actor_id: int | None = None) -> None:
    _submit(_send_defect_reported, report_id, actor_id)


def maintenance_scheduled(maintenance_ids: Iterable[int], actor_id: int | None = None) -> None:
    """One message, also when many devices were scheduled together."""
    ids = list(maintenance_ids)
    if ids:
        _submit(_send_maintenance_scheduled, ids, actor_id)


def backup_failed(error: str, last_success_at: str | None) -> None:
    _submit(_send_backup_failed, error, last_success_at)


def _submit(send: Callable[..., None], *args: Any) -> None:
    try:
        _pool.submit(_run, send, *args)
    except RuntimeError:
        # The process is shutting down.
        logger.warning("Notification dropped at shutdown")


def _run(send: Callable[..., None], *args: Any) -> None:
    from app.db.session import SessionLocal

    try:
        with SessionLocal() as db:
            send(db, *args)
    except Exception:
        logger.exception("Could not send notifications")


# ── Changed jobs ─────────────────────────────────────────────────────────────


def _change_key(job_id: int) -> str:
    return f"notify:job-changed:{job_id}"


def _waiting_change(job_id: int) -> dict[str, Any] | None:
    """The change that waits to be told about, made on this worker or another one."""
    client = get_valkey()
    if client is not None:
        try:
            raw = client.get(_change_key(job_id))
            return json.loads(raw) if raw else None
        except Exception:
            logger.debug("Could not read the waiting change of job %s", job_id, exc_info=True)
    return _local_changes.get(job_id)


def _store_change(job_id: int, change: dict[str, Any] | None) -> None:
    if change is None:
        _local_changes.pop(job_id, None)
    else:
        _local_changes[job_id] = change
    client = get_valkey()
    if client is None:
        return
    try:
        if change is None:
            client.delete(_change_key(job_id))
        else:
            client.set(_change_key(job_id), json.dumps(change), ex=JOB_UPDATE_QUIET_SECONDS * 2)
    except Exception:
        logger.debug("Could not share the waiting change of job %s", job_id, exc_info=True)


def _job_quiet(job_id: int, token: str) -> None:
    with _changes_lock:
        change = _waiting_change(job_id)
        if change is None or change["token"] != token:
            # Told about already, or changed again: the later change's timer sends the message.
            # That can be on another worker, so this one's copy is no longer needed.
            if _local_changes.get(job_id, {}).get("token") == token:
                del _local_changes[job_id]
                _timers.pop(job_id, None)
            return
        _store_change(job_id, None)
        _timers.pop(job_id, None)
    _submit(_send_job_event, "job.updated", job_id, change["actors"], change["before"])


# ── Who is told, and what ────────────────────────────────────────────────────


def _managers(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User).where(User.role.in_(("admin", "manager")), User.is_active.is_(True)).order_by(User.id)
        ).all()
    )


def _send_backup_failed(db: Session, error: str, last_success_at: str | None) -> None:
    admins = [user for user in _managers(db) if user.role == "admin"]
    context = {"error": error, "last_success": (last_success_at or "")[:10]}
    _send(db, "backup.failed", admins, context)


def _job_people(db: Session, job: Any) -> list[User]:
    """The job's owner, or the admins and managers when it has none."""
    owner = db.get(User, job.owner_id) if job.owner_id else None
    return [owner] if owner is not None and owner.is_active else _managers(db)


def _job_crew(db: Session, job_id: int) -> list[User]:
    """Crew on the job who can sign in."""
    from app.domain.crew.models import CrewMember, JobCrewAssignment, JobCrewRequirement

    return list(
        db.scalars(
            select(User)
            .join(CrewMember, CrewMember.user_id == User.id)
            .join(JobCrewAssignment, JobCrewAssignment.crew_member_id == CrewMember.id)
            .join(JobCrewRequirement, JobCrewRequirement.id == JobCrewAssignment.job_crew_requirement_id)
            .where(JobCrewRequirement.job_id == job_id, User.is_active.is_(True))
            .distinct()
            .order_by(User.id)
        ).all()
    )


def _label(value: str | None, locale: str) -> str | None:
    if not value:
        return None
    if locale.startswith("sv") and value in _SWEDISH_VALUES:
        return _SWEDISH_VALUES[value]
    return value.replace("_", " ").capitalize()


def _job_context(db: Session, job: Any) -> dict[str, Any]:
    return {
        "job_code": job.job_code,
        "customer_name": job.company.name if job.company else job.company_name,
        "description": job.description,
        "start_date": job.start_date,
        "end_date": job.end_date,
        "status": _label(job.status, _company_default_locale(db)),
    }


def _device_name(device: Any) -> str:
    code = device.asset_tag or device.serial_number or f"#{device.id}"
    return f"{device.product.name} ({code})" if device.product else code


def _send(
    db: Session,
    event_type: str,
    recipients: Sequence[User],
    context: dict[str, Any],
    *,
    job_id: int | None = None,
) -> None:
    config = resolve_smtp_config(db)
    # Without a mail server every event would add a failed message to the log.
    channel = "both" if config.host or config.resend_api_key else "web_push"
    # Left out rather than None, so that the templates' default() texts apply.
    filled = {
        key: value.isoformat() if isinstance(value, date) else value
        for key, value in context.items()
        if value not in (None, "")
    }
    for user_id in dict.fromkeys(user.id for user in recipients):
        try:
            send_notification(
                db,
                {
                    "template_key": event_type,
                    "event_type": event_type,
                    "recipient_id": user_id,
                    "recipient_type": "staff",
                    "channel": channel,
                    "job_id": job_id,
                    "context": filled,
                },
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Could not send %s to user %s", event_type, user_id)


def _send_job_event(
    db: Session, event_type: str, job_id: int, actors: list[int | None], before: dict[str, Any] | None = None
) -> None:
    from app.domain.jobs.models import Job

    job = db.get(Job, job_id)
    if job is None:
        return
    before = before or {}
    changed = {key for key, value in capture_before(job, before).items() if value != before[key]}
    if event_type == "job.updated" and not changed:
        return
    people = _job_people(db, job)
    if "owner_id" in changed and before["owner_id"]:
        earlier_owner = db.get(User, before["owner_id"])
        people += [earlier_owner] if earlier_owner is not None and earlier_owner.is_active else []
    # A new owner is no news to the crew.
    if event_type != "job.created" and changed != {"owner_id"}:
        people = [*people, *_job_crew(db, job_id)]
    # Someone who made every change knows. With several people, each may have missed the others'.
    recipients = [user for user in people if actors != [user.id]]
    _send(db, event_type, recipients, _job_context(db, job), job_id=job_id)


def _send_crew_assigned(db: Session, assignment_id: int, actor_id: int | None) -> None:
    from app.domain.crew.models import JobCrewAssignment

    assignment = db.get(JobCrewAssignment, assignment_id)
    if assignment is None:
        return
    user = assignment.crew_member.user
    if user is None or not user.is_active or user.id == actor_id:
        return
    requirement = assignment.job_crew_requirement
    role = requirement.crew_role.name if requirement.crew_role else requirement.custom_role_name
    context = {**_job_context(db, requirement.job), "crew_role": role}
    _send(db, "crew.assigned", [user], context, job_id=requirement.job_id)


def _send_defect_reported(db: Session, report_id: int, actor_id: int | None) -> None:
    from app.domain.inventory.models import DefectReport, Device

    report = db.get(DefectReport, report_id)
    device = db.get(Device, report.device_id) if report is not None else None
    if report is None or device is None:
        return
    context = {
        "device_name": _device_name(device),
        "title": report.title,
        "description": report.description,
        "severity": _label(report.severity, _company_default_locale(db)),
    }
    _send(db, "defect.reported", [user for user in _managers(db) if user.id != actor_id], context)


def _send_maintenance_scheduled(db: Session, maintenance_ids: list[int], actor_id: int | None) -> None:
    from app.domain.inventory.models import DeviceMaintenance

    records = list(
        db.scalars(
            select(DeviceMaintenance).where(DeviceMaintenance.id.in_(maintenance_ids)).order_by(DeviceMaintenance.id)
        ).all()
    )
    if not records:
        return
    # Scheduled together, so they share type and notes. The date can depend on the device.
    record, others = records[0], len(records) - 1
    dates = sorted({row.scheduled_date.isoformat() for row in records if row.scheduled_date})
    context = {
        "device_name": _device_name(record.device) + (f" +{others}" if others else ""),
        "maintenance_type": _label(record.maintenance_type, _company_default_locale(db)),
        "due_date": " – ".join(dict.fromkeys([dates[0], dates[-1]])) if dates else None,
        "description": record.notes,
    }
    _send(db, "maintenance.scheduled", [user for user in _managers(db) if user.id != actor_id], context)
