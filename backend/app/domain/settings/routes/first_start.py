"""The progress of the first start guide, shared by all admins."""

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import require_admin
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.first_start import GuideStep, StepStatus, get_guide, locked_guide, read_guide

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(require_admin)])


class GuideRead(BaseModel):
    steps: dict[GuideStep, StepStatus | None]
    # Whether the reminder on the dashboard is hidden.
    hidden: bool


class GuideUpdate(BaseModel):
    hidden: bool


class GuideStepUpdate(BaseModel):
    status: StepStatus


def _save(db: Session, change) -> dict:
    setting = locked_guide(db)
    guide = read_guide(setting)
    change(guide)
    setting.value_json = json.dumps(guide)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "first_start", "action": "update"})
    return guide


@router.get("/first-start", response_model=GuideRead)
def get_first_start(db: Session = Depends(get_db)) -> dict:
    return get_guide(db)


@router.put("/first-start", response_model=GuideRead)
def update_first_start(payload: GuideUpdate, db: Session = Depends(get_db)) -> dict:
    return _save(db, lambda guide: guide.update(hidden=payload.hidden))


@router.put("/first-start/steps/{step}", response_model=GuideRead)
def update_first_start_step(step: GuideStep, payload: GuideStepUpdate, db: Session = Depends(get_db)) -> dict:
    def change(guide: dict) -> None:
        # Skipping past a step that was done before doesn't undo it.
        if guide["steps"][step] != "done":
            guide["steps"][step] = payload.status

    return _save(db, change)
