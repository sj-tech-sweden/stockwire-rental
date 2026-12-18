from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.domain.cases.engine import build_suggestions, job_lines, reclaimable_excess
from app.domain.cases.settings import get_case_rules, get_date_buffers
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.models import InventoryAuditLog, Product
from app.domain.inventory.sites import job_site_id
from app.domain.jobs.models import Job
from app.domain.warehouse.models import UserWarehousePreference
from app.domain.warehouse.schemas import (
    WIDGET_IDS,
    ActivityItem,
    CaseAlert,
    CaseAlertOverlap,
    JobProgress,
    ReturnDue,
    SavedFilter,
    ShortageItem,
    WarehouseDashboardRead,
    WarehousePreferencesRead,
    WarehousePreferencesUpdate,
    WidgetLayoutItem,
)

CLOSED_STATUSES = ("cancelled", "completed")
SHORTAGE_LOOKAHEAD_DAYS = 14
CASE_ALERT_JOB_LIMIT = 25
SHORTAGE_JOB_LIMIT = 25
ACTIVITY_LIMIT = 20

DEFAULT_LAYOUT: list[dict] = [
    {"id": "packing_today", "visible": True, "span": "full"},
    {"id": "this_week", "visible": True, "span": "wide"},
    {"id": "case_alerts", "visible": True, "span": "compact"},
    {"id": "returns_due", "visible": True, "span": "compact"},
    {"id": "shortages", "visible": True, "span": "compact"},
    {"id": "live_activity", "visible": True, "span": "wide"},
    {"id": "system_health", "visible": True, "span": "compact"},
    {"id": "inventory_counts", "visible": True, "span": "wide"},
    {"id": "jobs_overview", "visible": True, "span": "compact"},
    {"id": "low_availability", "visible": True, "span": "wide"},
    {"id": "led_snapshot", "visible": True, "span": "compact"},
    {"id": "crew_availability", "visible": True, "span": "compact"},
    {"id": "offline_queue", "visible": True, "span": "compact"},
    # Warehouse reports (reports/warehouse.py): hidden until turned on, since they
    # read the whole movements ledger.
    {"id": "utilisation", "visible": False, "span": "compact"},
    {"id": "idle_stock", "visible": False, "span": "compact"},
    {"id": "shrinkage", "visible": False, "span": "compact"},
]


def default_layout() -> list[WidgetLayoutItem]:
    return [WidgetLayoutItem(**item) for item in DEFAULT_LAYOUT]


def normalize_layout(stored: list | None) -> list[WidgetLayoutItem]:
    """Keep stored order and spans, drop unknown widgets, append any new ones."""
    known = set(WIDGET_IDS)
    result: list[WidgetLayoutItem] = []
    seen: set[str] = set()
    for item in stored or []:
        if not isinstance(item, dict):
            continue
        widget_id = item.get("id")
        if widget_id not in known or widget_id in seen:
            continue
        try:
            result.append(WidgetLayoutItem(**item))
        except ValueError:
            continue
        seen.add(widget_id)
    for item in DEFAULT_LAYOUT:
        if item["id"] not in seen:
            result.append(WidgetLayoutItem(**item))
    return result


def _saved_filters(stored: list | None) -> list[SavedFilter]:
    filters: list[SavedFilter] = []
    for item in stored or []:
        try:
            filters.append(SavedFilter(**item))
        except ValueError:
            continue
    return filters


def get_preferences(db: Session, user_id: int) -> WarehousePreferencesRead:
    row = db.scalar(select(UserWarehousePreference).where(UserWarehousePreference.user_id == user_id))
    if row is None:
        return WarehousePreferencesRead(layout=default_layout(), saved_filters=[], active_filter_id=None)
    filters = _saved_filters(row.saved_filters)
    active = (row.layout or {}).get("active_filter_id") if isinstance(row.layout, dict) else None
    if active not in {item.id for item in filters}:
        active = None
    return WarehousePreferencesRead(
        layout=normalize_layout((row.layout or {}).get("widgets") if isinstance(row.layout, dict) else None),
        saved_filters=filters,
        active_filter_id=active,
        updated_at=row.updated_at,
    )


def save_preferences(db: Session, user_id: int, payload: WarehousePreferencesUpdate) -> WarehousePreferencesRead:
    row = db.scalar(select(UserWarehousePreference).where(UserWarehousePreference.user_id == user_id))
    filter_ids = {item.id for item in payload.saved_filters}
    active = payload.active_filter_id if payload.active_filter_id in filter_ids else None
    layout_json = {
        "widgets": [item.model_dump(mode="json") for item in payload.layout],
        "active_filter_id": active,
    }
    filters_json = [item.model_dump(mode="json") for item in payload.saved_filters]
    if row is None:
        row = UserWarehousePreference(user_id=user_id, layout=layout_json, saved_filters=filters_json)
        db.add(row)
    else:
        row.layout = layout_json
        row.saved_filters = filters_json
    db.flush()
    return get_preferences(db, user_id)


def _week_bounds(today: date) -> tuple[date, date]:
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def _buffered(job: Job, pre_days: int, post_days: int) -> tuple[date, date]:
    return job.start_date - timedelta(days=pre_days), job.end_date + timedelta(days=post_days)


def _candidate_jobs(
    db: Session,
    lower: date,
    upper: date,
    search: str | None,
    statuses: list[str],
) -> list[Job]:
    stmt = (
        select(Job)
        .options(selectinload(Job.requirements))
        .where(
            Job.start_date.is_not(None),
            Job.end_date.is_not(None),
            Job.start_date <= upper,
            Job.end_date >= lower,
        )
        .order_by(Job.start_date, Job.id)
    )
    if statuses:
        stmt = stmt.where(Job.status.in_(statuses))
    else:
        stmt = stmt.where(Job.status.notin_(list(CLOSED_STATUSES)))
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Job.job_code.ilike(like), Job.description.ilike(like), Job.venue_name.ilike(like)))
    return list(db.scalars(stmt).all())


def _progress(job: Job, pre_days: int, post_days: int) -> JobProgress:
    buffered_start, buffered_end = _buffered(job, pre_days, post_days)
    lines = [item for item in job.requirements if int(item.quantity_required or 0) > 0]
    needed = sum(int(item.quantity_required or 0) for item in lines)
    packed = sum(min(int(item.quantity_picked or 0), int(item.quantity_required or 0)) for item in lines)
    complete = sum(1 for item in lines if int(item.quantity_picked or 0) >= int(item.quantity_required or 0))
    return JobProgress(
        job_id=job.id,
        job_code=job.job_code,
        description=job.description,
        venue_name=job.venue_name,
        status=job.status,
        start_date=job.start_date,
        end_date=job.end_date,
        buffered_start=buffered_start,
        buffered_end=buffered_end,
        lines_total=len(lines),
        lines_complete=complete,
        units_needed=needed,
        units_packed=packed,
    )


def _case_alerts(db: Session, jobs: list[Job], buffers: dict[str, int]) -> list[CaseAlert]:
    rules = get_case_rules(db)
    alerts: list[CaseAlert] = []
    for job in jobs[:CASE_ALERT_JOB_LIMIT]:
        lines = job_lines(db, job.id)
        if not lines:
            continue
        suggestions = build_suggestions(db, job, lines, rules)
        for excess in reclaimable_excess(db, job, lines, suggestions, buffers):
            if not excess.overlapping_jobs:
                continue
            alerts.append(
                CaseAlert(
                    job_id=job.id,
                    job_code=job.job_code,
                    product_id=excess.product_id,
                    product_name=excess.product_name,
                    excess_units=excess.excess_units,
                    carried_units=excess.carried_units,
                    overlapping_jobs=[
                        CaseAlertOverlap(
                            job_id=item.job_id,
                            job_code=item.job_code,
                            needed=item.needed,
                            shortfall=item.shortfall,
                            reclaimable_units=item.reclaimable_units,
                        )
                        for item in excess.overlapping_jobs
                    ],
                )
            )
    return alerts


def _shortages(db: Session, jobs: list[Job], buffers: dict[str, int]) -> list[ShortageItem]:
    items: list[ShortageItem] = []
    for job in jobs[:SHORTAGE_JOB_LIMIT]:
        requirements = [item for item in job.requirements if item.product_id is not None and int(item.quantity_required or 0) > 0]
        if not requirements:
            continue
        product_ids = sorted({item.product_id for item in requirements})
        availability = {
            int(row["product_id"]): int(row["available_quantity"])
            for row in calculate_product_availability(
                db, product_ids, job.start_date, job.end_date, buffers=buffers, exclude_job_id=job.id,
                site_id=job_site_id(db, job),
            )
        }
        products = {
            product.id: product
            for product in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()
        }
        for requirement in requirements:
            needed = int(requirement.quantity_required or 0)
            available = availability.get(requirement.product_id, 0)
            shortfall = needed - available
            if shortfall <= 0:
                continue
            product = products.get(requirement.product_id)
            items.append(
                ShortageItem(
                    job_id=job.id,
                    job_code=job.job_code,
                    start_date=job.start_date,
                    product_id=requirement.product_id,
                    product_name=product.name if product else "Unknown product",
                    needed=needed,
                    available=available,
                    shortfall=shortfall,
                )
            )
    return items


def _message_code_fields(details_json: str | None) -> dict:
    """message_code/message_params a scan audit row stored in its details."""
    try:
        details = json.loads(details_json) if details_json else {}
    except json.JSONDecodeError:
        return {}
    if not isinstance(details, dict) or not details.get("message_code"):
        return {}
    return {"message_code": details["message_code"], "message_params": details.get("message_params") or {}}


def _recent_activity(db: Session) -> list[ActivityItem]:
    rows = list(
        db.scalars(
            select(InventoryAuditLog).order_by(InventoryAuditLog.created_at.desc(), InventoryAuditLog.id.desc()).limit(ACTIVITY_LIMIT)
        ).all()
    )
    job_ids = {row.job_id for row in rows if row.job_id is not None}
    codes = {}
    if job_ids:
        codes = {job.id: job.job_code for job in db.scalars(select(Job).where(Job.id.in_(job_ids))).all()}
    return [
        ActivityItem(
            id=row.id,
            created_at=row.created_at,
            action=row.action,
            success=bool(row.success),
            message=row.message,
            **_message_code_fields(row.details_json),
            scan_code=row.scan_code,
            job_id=row.job_id,
            job_code=codes.get(row.job_id) if row.job_id is not None else None,
        )
        for row in rows
    ]


def build_dashboard(
    db: Session,
    today: date,
    search: str | None = None,
    statuses: list[str] | None = None,
) -> WarehouseDashboardRead:
    buffers = get_date_buffers(db)
    pre_days = buffers["pre_days"]
    post_days = buffers["post_days"]
    week_start, week_end = _week_bounds(today)
    statuses = [s for s in (statuses or []) if s]

    lower = min(week_start, today - timedelta(days=post_days)) - timedelta(days=post_days)
    upper = max(week_end, today + timedelta(days=SHORTAGE_LOOKAHEAD_DAYS)) + timedelta(days=pre_days)
    jobs = _candidate_jobs(db, lower, upper, search, statuses)

    packing_jobs: list[Job] = []
    week_jobs: list[Job] = []
    return_jobs: list[Job] = []
    shortage_jobs: list[Job] = []
    for job in jobs:
        buffered_start, buffered_end = _buffered(job, pre_days, post_days)
        if buffered_start <= today <= job.end_date:
            packing_jobs.append(job)
        if buffered_start <= week_end and buffered_end >= week_start:
            week_jobs.append(job)
        if job.end_date <= today <= buffered_end:
            return_jobs.append(job)
        if today <= job.start_date <= today + timedelta(days=SHORTAGE_LOOKAHEAD_DAYS):
            shortage_jobs.append(job)

    alert_jobs: list[Job] = []
    seen: set[int] = set()
    for job in packing_jobs + week_jobs:
        if job.id not in seen:
            seen.add(job.id)
            alert_jobs.append(job)

    returns: list[ReturnDue] = []
    for job in return_jobs:
        _, buffered_end = _buffered(job, pre_days, post_days)
        lines_out = [item for item in job.requirements if int(item.quantity_picked or 0) > 0]
        returns.append(
            ReturnDue(
                job_id=job.id,
                job_code=job.job_code,
                description=job.description,
                venue_name=job.venue_name,
                status=job.status,
                end_date=job.end_date,
                buffered_end=buffered_end,
                units_out=sum(int(item.quantity_picked or 0) for item in lines_out),
                lines_out=len(lines_out),
            )
        )

    return WarehouseDashboardRead(
        today=today,
        week_start=week_start,
        week_end=week_end,
        buffers=buffers,
        generated_at=datetime.now(UTC),
        packing_today=[_progress(job, pre_days, post_days) for job in packing_jobs],
        this_week=[_progress(job, pre_days, post_days) for job in week_jobs],
        case_alerts=_case_alerts(db, alert_jobs, buffers),
        returns_due=returns,
        shortages=_shortages(db, shortage_jobs, buffers),
        live_activity=_recent_activity(db),
    )
