from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.cases.engine import build_suggestions, job_lines, reclaimable_excess
from app.domain.cases.settings import get_case_rules, get_date_buffers
from app.domain.inventory.models import Product
from app.domain.inventory.scan_service import process_scan
from app.domain.inventory.scan_support import SCAN_ALREADY_OUT_DETAIL
from app.domain.inventory.scan_errors import ScanError, scan_error_code
from app.domain.inventory.schemas import InventoryScanRequest
from app.domain.jobs import prepacking, vehicle_loads
from app.domain.jobs.models import Job, JobRequirement
from app.domain.jobs.returns import check_in_view
from app.domain.realtime.events import emit_realtime_event
from app.domain.warehouse.models import PackingScan, PackingSession
from app.domain.warehouse.schemas import (
    ActivePackingSession,
    PackingLine,
    PackingScanRecord,
    PackingScanRequest,
    PackingScanResult,
    PackingSessionRead,
    PackingSnapshot,
)
from app.domain.warehouse.valkey import active_presence, claim_scan_lock, touch_presence

logger = logging.getLogger(__name__)

RESULT_PACKED = "packed"
RESULT_ALREADY_PACKED = "already_packed"
RESULT_REJECTED = "rejected"
RESULT_PENDING = "pending"
# A bulk product was scanned without a quantity. Sending the same scan_id again
# with a quantity packs it.
RESULT_NEEDS_QUANTITY = "needs_quantity"
RECENT_SCAN_LIMIT = 10

# A packing session scans gear out to the job; a return session checks it back in.
MODE_PACK = "pack"
MODE_RETURN = "return"
# Packing in two steps: a prepack session leaves the gear in the warehouse. At the venue, a load_home
# session loads it for the way home.
MODE_PREPACK = "prepack"
MODE_LOAD_HOME = "load_home"
SCAN_ACTIONS = {
    MODE_PACK: "job_out",
    MODE_PREPACK: "job_prepack",
    MODE_LOAD_HOME: "job_load_home",
    MODE_RETURN: "job_in",
}
SESSION_MODES = frozenset(SCAN_ACTIONS)


def room_names(job_id: int) -> list[str]:
    return [f"job:{job_id}", "warehouse"]


def _session_read(session: PackingSession, job: Job) -> PackingSessionRead:
    return PackingSessionRead(
        id=session.id,
        job_id=job.id,
        job_code=job.job_code,
        status=session.status,
        mode=session.mode or MODE_PACK,
        version=session.version,
        created_at=session.created_at,
        closed_at=session.closed_at,
    )


def broadcast_session(session: PackingSession, action: str) -> None:
    """Announce a session change. Call only after the change is committed."""
    emit_realtime_event(
        "packing.updated",
        {
            "entity": "session",
            "action": action,
            "id": session.id,
            "job_id": session.job_id,
            "version": session.version,
        },
        rooms=room_names(session.job_id),
    )


def get_or_create_session(db: Session, job: Job, user: User, mode: str = MODE_PACK) -> PackingSession:
    session = db.scalar(
        select(PackingSession)
        .where(PackingSession.job_id == job.id, PackingSession.status == "active", PackingSession.mode == mode)
        .order_by(PackingSession.id.desc())
    )
    if session is not None:
        return session
    session = PackingSession(job_id=job.id, status="active", mode=mode, version=0, created_by_user_id=user.id)
    db.add(session)
    db.flush()
    return session


def list_active_sessions(db: Session) -> list[ActivePackingSession]:
    sessions = db.scalars(
        select(PackingSession).where(PackingSession.status == "active").order_by(PackingSession.id)
    ).all()
    result: list[ActivePackingSession] = []
    for session in sessions:
        job = db.get(Job, session.job_id)
        if job is None:
            continue
        last = db.scalar(
            select(PackingScan.created_at)
            .where(PackingScan.session_id == session.id)
            .order_by(PackingScan.created_at.desc())
            .limit(1)
        )
        result.append(
            ActivePackingSession(
                session_id=session.id,
                job_id=job.id,
                job_code=job.job_code,
                mode=session.mode or MODE_PACK,
                version=session.version,
                updated_at=last or session.created_at,
            )
        )
    return result


def _load_job(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise ScanError(404, "Job not found", "job_not_found")
    return job


def _load_session(db: Session, session_id: int) -> tuple[PackingSession, Job]:
    session = db.get(PackingSession, session_id)
    if session is None:
        raise ScanError(404, "Packing session not found", "packing_session_not_found")
    return session, _load_job(db, session.job_id)


def _scan_record(row: PackingScan) -> PackingScanRecord:
    return PackingScanRecord(
        id=row.id,
        scan_id=row.scan_id,
        scan_code=row.scan_code,
        result=row.result,
        message=row.message,
        device_id=row.device_id,
        product_id=row.product_id,
        created_at=row.created_at,
    )


def _return_lines(db: Session, job: Job) -> list[PackingLine]:
    """Check-in lines per product: units that went out, and how many are back or accounted for."""
    view = check_in_view(db, job)
    per_product: dict[int, dict] = {}
    for group in view["groups"]:
        for line in group["lines"]:
            entry = per_product.setdefault(
                line["product_id"], {"name": line["product_name"], "sku": None, "out": 0, "back": 0, "settled": 0}
            )
            entry["out"] += 1
            if line["state"] == "returned":
                entry["back"] += 1
            elif line["state"] == "missing":
                entry["settled"] += 1
    for line in view["product_lines"]:
        entry = per_product.setdefault(
            line["product_id"], {"name": line["product_name"], "sku": line["sku"], "out": 0, "back": 0, "settled": 0}
        )
        entry["out"] += line["out_quantity"]
        entry["back"] += line["returned_quantity"]
        entry["settled"] += line["consumed_quantity"] + line["missing_quantity"] + line["partner_returned_quantity"]
    lines = []
    for product_id, entry in per_product.items():
        remaining = max(entry["out"] - entry["back"] - entry["settled"], 0)
        lines.append(
            PackingLine(
                requirement_id=0,
                product_id=product_id,
                product_name=entry["name"] or "Unknown product",
                sku=entry["sku"],
                needed=entry["out"],
                packed=entry["back"],
                remaining=remaining,
                over=0,
                complete=remaining == 0,
            )
        )
    lines.sort(key=lambda line: line.product_name.lower())
    return lines


def _load_home_lines(db: Session, job: Job) -> list[PackingLine]:
    """Per product at the venue: cases, loose devices and loose units, and how many are in a vehicle."""
    lines: dict[int, PackingLine] = {}
    for entry in vehicle_loads.job_loads(db, job)["entries"]:
        line = lines.setdefault(
            entry["product_id"],
            PackingLine(
                requirement_id=0, product_id=entry["product_id"], product_name=entry["product_name"],
                needed=0, packed=0, remaining=0, over=0, complete=False,
            ),
        )
        line.needed += entry["quantity"]
        line.packed += sum(part["quantity"] for part in entry["home"])
        line.remaining = line.needed - line.packed
        line.complete = line.remaining == 0
    return list(lines.values())


def build_snapshot(db: Session, session: PackingSession, job: Job) -> PackingSnapshot:
    if session.mode == MODE_RETURN:
        return _build_progress_snapshot(db, session, job, _return_lines(db, job))
    if session.mode == MODE_LOAD_HOME:
        return _build_progress_snapshot(db, session, job, _load_home_lines(db, job))
    prepacked_units = prepacking.prepacked_counts(db, [job.id])[job.id]
    requirements = db.scalars(
        select(JobRequirement).where(JobRequirement.job_id == job.id).order_by(JobRequirement.id)
    ).all()
    lines: list[PackingLine] = []
    for requirement in requirements:
        if int(requirement.quantity_required or 0) <= 0:
            continue
        product = db.get(Product, requirement.product_id) if requirement.product_id else None
        needed = int(requirement.quantity_required or 0)
        packed = int(requirement.quantity_picked or 0)
        prepacked = prepacked_units.get(requirement.product_id, 0)
        lines.append(
            PackingLine(
                requirement_id=requirement.id,
                product_id=requirement.product_id,
                product_name=product.name if product else (requirement.label or "Unknown product"),
                sku=product.sku if product else None,
                needed=needed,
                packed=packed,
                prepacked=prepacked,
                remaining=max(needed - packed - prepacked, 0),
                over=max(packed + prepacked - needed, 0),
                # What is prepacked still has to be loaded.
                complete=packed + (prepacked if session.mode == MODE_PREPACK else 0) >= needed,
            )
        )

    job_line_rows = job_lines(db, job.id)
    suggestions = build_suggestions(db, job, job_line_rows, get_case_rules(db)) if job_line_rows else []
    reclaim = (
        reclaimable_excess(db, job, job_line_rows, suggestions, get_date_buffers(db))
        if job_line_rows
        else []
    )

    recent = db.scalars(
        select(PackingScan)
        .where(PackingScan.session_id == session.id)
        .order_by(PackingScan.created_at.desc(), PackingScan.id.desc())
        .limit(RECENT_SCAN_LIMIT)
    ).all()

    # Bulk scans still waiting for a quantity, however old: they must stay answerable.
    waiting = db.scalars(
        select(PackingScan)
        .where(PackingScan.session_id == session.id, PackingScan.result == RESULT_NEEDS_QUANTITY)
        .order_by(PackingScan.created_at, PackingScan.id)
    ).all()

    return PackingSnapshot(
        session=_session_read(session, job),
        waiting_for_quantity=[_scan_record(row) for row in waiting],
        venue_name=job.venue_name,
        description=job.description,
        start_date=job.start_date,
        end_date=job.end_date,
        lines=lines,
        units_needed=sum(line.needed for line in lines),
        units_packed=sum(min(line.packed, line.needed) for line in lines),
        units_prepacked=sum(min(line.prepacked, max(line.needed - line.packed, 0)) for line in lines),
        lines_complete=sum(1 for line in lines if line.complete),
        lines_total=len(lines),
        suggestions=[item.model_dump(mode="json") for item in suggestions],
        reclaimable=[item.model_dump(mode="json") for item in reclaim],
        presence=active_presence(session.id),
        recent_scans=[_scan_record(row) for row in recent],
    )


def _recent_and_waiting(db: Session, session: PackingSession) -> tuple[list[PackingScan], list[PackingScan]]:
    recent = db.scalars(
        select(PackingScan)
        .where(PackingScan.session_id == session.id)
        .order_by(PackingScan.created_at.desc(), PackingScan.id.desc())
        .limit(RECENT_SCAN_LIMIT)
    ).all()
    waiting = db.scalars(
        select(PackingScan)
        .where(PackingScan.session_id == session.id, PackingScan.result == RESULT_NEEDS_QUANTITY)
        .order_by(PackingScan.created_at, PackingScan.id)
    ).all()
    return list(recent), list(waiting)


def _build_progress_snapshot(
    db: Session, session: PackingSession, job: Job, lines: list[PackingLine]
) -> PackingSnapshot:
    """A check-in, or loading at the venue: what is out on the job, and how much of it is done."""
    recent, waiting = _recent_and_waiting(db, session)
    return PackingSnapshot(
        session=_session_read(session, job),
        waiting_for_quantity=[_scan_record(row) for row in waiting],
        venue_name=job.venue_name,
        description=job.description,
        start_date=job.start_date,
        end_date=job.end_date,
        lines=lines,
        units_needed=sum(line.needed for line in lines),
        units_packed=sum(line.needed - line.remaining for line in lines),
        lines_complete=sum(1 for line in lines if line.complete),
        lines_total=len(lines),
        suggestions=[],
        reclaimable=[],
        presence=active_presence(session.id),
        recent_scans=[_scan_record(row) for row in recent],
    )


def get_snapshot(db: Session, session_id: int) -> PackingSnapshot:
    session, job = _load_session(db, session_id)
    return build_snapshot(db, session, job)


def record_presence(db: Session, session_id: int, client_id: str) -> list[str]:
    session, _ = _load_session(db, session_id)
    touch_presence(session.id, client_id)
    return active_presence(session.id)


def close_session(db: Session, session_id: int, pending_broadcast: list | None = None) -> PackingSnapshot:
    session, job = _load_session(db, session_id)
    if session.status != "closed":
        session.status = "closed"
        session.closed_at = datetime.now(UTC)
        session.version += 1
        db.flush()
        if pending_broadcast is not None:
            pending_broadcast.append((session, "close"))
    return build_snapshot(db, session, job)


def _duplicate_result(db: Session, session: PackingSession, job: Job, row: PackingScan) -> PackingScanResult:
    warnings = ["duplicate"] if row.result != RESULT_REJECTED else []
    return PackingScanResult(
        scan_id=row.scan_id,
        result=row.result,
        duplicate=True,
        message="This scan was already processed",
        warnings=warnings,
        snapshot=build_snapshot(db, session, job),
    )


def _over_pack_warning(db: Session, job: Job, device_product_id: int | None) -> list[str]:
    if device_product_id is None:
        return []
    requirement = db.scalar(
        select(JobRequirement).where(
            JobRequirement.job_id == job.id,
            JobRequirement.product_id == device_product_id,
        )
    )
    if requirement is None:
        return []
    prepacked = prepacking.prepacked_counts(db, [job.id])[job.id].get(device_product_id, 0)
    if int(requirement.quantity_picked or 0) + prepacked > int(requirement.quantity_required or 0):
        return ["over_pack"]
    return []


def submit_scan(
    db: Session, session_id: int, payload: PackingScanRequest, user: User, background_tasks: BackgroundTasks | None = None
) -> PackingScanResult:
    session, job = _load_session(db, session_id)
    if session.status != "active":
        raise ScanError(409, "Packing session is closed", "packing_session_closed")

    existing = db.scalar(select(PackingScan).where(PackingScan.scan_id == payload.scan_id))
    answering = (
        existing is not None
        and existing.result == RESULT_NEEDS_QUANTITY
        and existing.session_id == session.id
        and payload.quantity is not None
    )
    if existing is not None and not answering:
        return _duplicate_result(db, session, job, existing)

    # The answer with a quantity takes a lock of its own: the first try still holds the scan's.
    lock_key = f"{payload.scan_id}:quantity" if answering else payload.scan_id
    if claim_scan_lock(lock_key) is False:
        raise ScanError(409, "Scan is already being processed, retry shortly", "scan_in_progress")

    vehicle = vehicle_loads.find_vehicle(db, payload.vehicle_id)
    if answering:
        # The quantity for a bulk scan that asked for one: process it under the same
        # scan_id. Claim the row in one conditional update, so two answers to the
        # same scan (even without the Valkey lock) send the units out only once.
        claimed = db.execute(
            update(PackingScan)
            .where(PackingScan.id == existing.id, PackingScan.result == RESULT_NEEDS_QUANTITY)
            .values(result=RESULT_PENDING, user_id=user.id)
        ).rowcount
        db.commit()
        if not claimed:
            db.expire_all()
            session, job = _load_session(db, session_id)
            return _duplicate_result(db, session, job, db.get(PackingScan, existing.id))
        row = db.get(PackingScan, existing.id)
        db.refresh(row)
    else:
        row = PackingScan(
            scan_id=payload.scan_id,
            session_id=session.id,
            user_id=user.id,
            scan_code=payload.scan_code.strip(),
            into_case=(payload.into_case or "").strip() or None,
            vehicle_id=vehicle.id if vehicle is not None else None,
            result=RESULT_PENDING,
            message="",
        )
        db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(PackingScan).where(PackingScan.scan_id == payload.scan_id))
        session, job = _load_session(db, session_id)
        if existing is not None:
            return _duplicate_result(db, session, job, existing)
        raise ScanError(409, "Scan is already being processed, retry shortly", "scan_in_progress") from None

    row_id = row.id
    row_scan_code = row.scan_code
    row_into_case = row.into_case
    row_vehicle_id = row.vehicle_id
    mode = session.mode or MODE_PACK
    result = RESULT_REJECTED
    message = ""
    message_code: str | None = None
    message_params: dict = {}
    device_id: int | None = None
    device_ids: list[int] = []
    product_id: int | None = None
    warnings: list[str] = []
    candidates: list = []
    suggested_quantity: int | None = None
    owners: list = []
    scanned_case = None
    try:
        response = process_scan(
            db,
            InventoryScanRequest(
                scan_code=row_scan_code,
                action=SCAN_ACTIONS[mode],
                job_code=job.job_code,
                quantity=payload.quantity,
                owner_crew_id=payload.owner_crew_id,
                into_case=None if mode == MODE_RETURN else row_into_case,
                open_case=payload.open_case and mode != MODE_RETURN,
                vehicle_id=row_vehicle_id if mode in (MODE_PACK, MODE_LOAD_HOME) else None,
                take_prepacked=payload.take_prepacked,
                unload_only=payload.unload_only and mode == MODE_RETURN,
            ),
            user,
            background_tasks,
        )
        if response.success:
            result = RESULT_PACKED
            message = response.message
            message_code, message_params = response.message_code, response.message_params
            device_id = response.device_id
            device_ids = list(response.affected_device_ids or ([device_id] if device_id else []))
            product_id = response.product_id
            scanned_case = response.scanned_case
            # Moving something to another case packs nothing new, and a case that gear is packed in is
            # rarely on the list of what the job needs. What was prepacked is counted already.
            packs_more = (
                mode in (MODE_PACK, MODE_PREPACK)
                and message_code not in {"packed_in_case", "case_opened", "moved_to_vehicle", "loaded", "case_loaded"}
                and not payload.open_case
            )
            warnings = _over_pack_warning(db, job, product_id) if packs_more else []
        elif response.message_code == "bulk_quantity_required":
            result = RESULT_NEEDS_QUANTITY
            message = response.message
            message_code, message_params = response.message_code, response.message_params
            product_id = response.product_id
            suggested_quantity = response.suggested_quantity
            owners = response.owners
        else:
            message = response.message
            message_code, message_params = response.message_code, response.message_params
            candidates = list(response.candidates or [])
    except HTTPException as exc:
        db.rollback()
        # Other conflicts (out on another job, in maintenance) are real rejections.
        done_before = scan_error_code(exc)[0] in ("already_prepacked", "already_loaded")
        if exc.status_code == 409 and (done_before or str(exc.detail).startswith(SCAN_ALREADY_OUT_DETAIL)):
            result = RESULT_ALREADY_PACKED
            warnings = ["already_packed"]
        message = str(exc.detail)
        message_code, message_params = scan_error_code(exc)
    except Exception:  # a bad scan must not break the queue
        db.rollback()
        logger.exception("Packing scan failed for session %s", session_id)
        message = "Scan could not be processed"
        message_code, message_params = "scan_failed", {}

    row = db.get(PackingScan, row_id)
    session, job = _load_session(db, session_id)
    if row is not None:
        row.result = result
        row.message = message[:500]
        row.device_id = device_id
        row.product_id = product_id
    session.version += 1
    db.commit()
    broadcast_session(session, "scan")

    return PackingScanResult(
        scan_id=payload.scan_id,
        result=result,
        duplicate=False,
        message=message,
        message_code=message_code,
        message_params=message_params,
        warnings=warnings,
        device_ids=device_ids,
        candidates=candidates,
        scanned_case=scanned_case,
        product_id=product_id,
        suggested_quantity=suggested_quantity,
        owners=owners,
        snapshot=build_snapshot(db, session, job),
    )
