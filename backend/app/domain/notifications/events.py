"""Tell staff about events in the app: jobs, crew, defects and maintenance.

Call these functions after the commit. They only take ids and return at once: the
work happens on a small thread pool with its own database session, so a slow mail
server never slows a request, and a failed message never fails one.

Only staff are told. Customers are never contacted from here. The person who made
the change is left out. Settings and each user's own choices are applied later, in
``send_notification``.
"""

from __future__ import annotations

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
from app.domain.notifications.service import _company_default_locale, send_notification
from app.domain.warehouse.valkey import get_valkey
from app.services.email import resolve_smtp_config

logger = logging.getLogger(__name__)

# Job pages save while you type, so one message goes out when the changes have stopped.
JOB_UPDATE_QUIET_SECONDS = 120

# Changes to these fields matter to the people on a job. Notes, prices and the rest do not.
JOB_UPDATE_FIELDS = frozenset(
    {"status", "start_date", "end_date", "venue_id", "venue_name", "location_in_venue"}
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
_pending_lock = Lock()
# Job id -> (timer, token, the people whose changes are waiting to be told about).
_pending_updates: dict[int, tuple[Timer, str, set[int | None]]] = {}


def job_created(job_id: int, actor_id: int | None = None) -> None:
    _submit(_send_job_event, "job.created", job_id, {actor_id})


def job_completed(job_id: int, actor_id: int | None = None) -> None:
    _submit(_send_job_event, "job.completed", job_id, {actor_id})


def job_changed(job_id: int, actor_id: int | None = None) -> None:
    """Tell the job's people about it once nobody has changed it for a while."""
    token = uuid.uuid4().hex
    timer = Timer(JOB_UPDATE_QUIET_SECONDS, _job_quiet, args=(job_id, token))
    timer.daemon = True
    with _pending_lock:
        earlier = _pending_updates.get(job_id)
        actors = {actor_id}
        if earlier is not None:
            earlier[0].cancel()
            actors |= earlier[2]
        _pending_updates[job_id] = (timer, token, actors)
    _set_latest_change(job_id, token)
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


def _latest_change_key(job_id: int) -> str:
    return f"notify:job-updated:{job_id}"


def _set_latest_change(job_id: int, token: str) -> None:
    client = get_valkey()
    if client is None:
        return
    try:
        client.set(_latest_change_key(job_id), token, ex=JOB_UPDATE_QUIET_SECONDS * 2)
    except Exception:
        logger.debug("Could not share a job change with the other workers", exc_info=True)


def _changed_on_another_worker(job_id: int, token: str) -> bool:
    """Whether a later change reached another worker, which then sends the message."""
    client = get_valkey()
    if client is None:
        return False
    try:
        latest = client.get(_latest_change_key(job_id))
    except Exception:
        return False
    return latest is not None and latest != token


def _job_quiet(job_id: int, token: str) -> None:
    with _pending_lock:
        pending = _pending_updates.get(job_id)
        if pending is None or pending[1] != token:
            return
        del _pending_updates[job_id]
    if not _changed_on_another_worker(job_id, token):
        _submit(_send_job_event, "job.updated", job_id, pending[2])


# ── Who is told, and what ────────────────────────────────────────────────────


def _managers(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User).where(User.role.in_(("admin", "manager")), User.is_active.is_(True)).order_by(User.id)
        ).all()
    )


def _job_people(db: Session, job: Any) -> list[User]:
    """The job's owner, or the admins and managers when it has none (nothing sets an owner yet)."""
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


def _send_job_event(db: Session, event_type: str, job_id: int, actors: set[int | None]) -> None:
    from app.domain.jobs.models import Job

    job = db.get(Job, job_id)
    if job is None:
        return
    people = _job_people(db, job)
    if event_type == "job.updated":
        people = [*people, *_job_crew(db, job_id)]
    # Someone who made every change knows. With several people, each may have missed the others'.
    recipients = [user for user in people if actors != {user.id}]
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

    # The rows were made together, so the first one has the type and date of them all.
    record = db.get(DeviceMaintenance, maintenance_ids[0])
    if record is None:
        return
    others = len(maintenance_ids) - 1
    context = {
        "device_name": _device_name(record.device) + (f" +{others}" if others else ""),
        "maintenance_type": _label(record.maintenance_type, _company_default_locale(db)),
        "due_date": record.scheduled_date,
        "description": record.notes,
    }
    _send(db, "maintenance.scheduled", [user for user in _managers(db) if user.id != actor_id], context)
