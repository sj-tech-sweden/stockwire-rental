from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.cases.engine import (
    build_suggestions,
    build_warnings,
    job_lines,
    reclaimable_excess,
)
from app.domain.cases.schemas import (
    CaseSuggestionsResponse,
    CaseSettingsRead,
    CaseSettingsUpdate,
    ReclaimableExcess,
)
from app.domain.cases.settings import (
    get_case_rules,
    get_date_buffers,
    save_settings,
)
from app.domain.history.service import (
    AutoSaveMeta,
    get_autosave_meta,
    record_change,
)
from app.domain.jobs.models import Job
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/cases", tags=["cases"], dependencies=[Depends(get_current_user)])


def _settings_payload(buffers: dict[str, int], rules: list[dict]) -> dict:
    return {
        "dateBuffers": {key: int(value) for key, value in buffers.items()},
        "rules": list(rules),
    }


@router.get("/settings", response_model=CaseSettingsRead)
def get_case_settings(db: Session = Depends(get_db)) -> CaseSettingsRead:
    return CaseSettingsRead.model_validate(_settings_payload(get_date_buffers(db), get_case_rules(db)))


@router.put("/settings", response_model=CaseSettingsRead)
def update_case_settings(
    payload: CaseSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    meta: AutoSaveMeta | None = Depends(get_autosave_meta),
) -> CaseSettingsRead:
    before = _settings_payload(get_date_buffers(db), get_case_rules(db))
    buffers = payload.dateBuffers.model_dump()
    rules = [rule.model_dump() for rule in payload.rules]
    save_settings(db, buffers, rules)
    after = _settings_payload(buffers, rules)
    record_change(
        db,
        entity_type="case_settings",
        entity_id=1,
        before=before,
        after=after,
        actor=current_user,
        meta=meta,
    )
    db.commit()
    emit_realtime_event("cases.updated", {"entity": "setting", "action": "update", "id": 1})
    return CaseSettingsRead.model_validate(after)


def _get_job(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/jobs/{job_id}/suggestions", response_model=CaseSuggestionsResponse)
def get_case_suggestions(job_id: int, db: Session = Depends(get_db)) -> CaseSuggestionsResponse:
    job = _get_job(db, job_id)
    buffers = get_date_buffers(db)
    lines = job_lines(db, job_id)
    suggestions = build_suggestions(db, job, lines, get_case_rules(db))
    return CaseSuggestionsResponse(
        job_id=job.id,
        effective_start=job.start_date,
        effective_end=job.end_date,
        pre_days=buffers["pre_days"],
        post_days=buffers["post_days"],
        suggestions=suggestions,
        warnings=build_warnings(lines, suggestions),
    )


@router.get("/jobs/{job_id}/reclaimable-excess", response_model=list[ReclaimableExcess])
def get_reclaimable_excess(job_id: int, db: Session = Depends(get_db)) -> list[ReclaimableExcess]:
    job = _get_job(db, job_id)
    buffers = get_date_buffers(db)
    lines = job_lines(db, job_id)
    suggestions = build_suggestions(db, job, lines, get_case_rules(db))
    return reclaimable_excess(db, job, lines, suggestions, buffers)
