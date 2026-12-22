"""Which optional modules the app shows.

Turning a module off only hides it in the app. Its data stays, and the API and the
integrations that use it keep working, so turning it back on loses nothing.
"""

import json
from typing import Literal, get_args

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.models import AppSetting

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])

MODULES_KEY = "app.disabled_modules"

# Keep in step with frontend/src/utils/modules.js.
Module = Literal[
    "purchasing",
    "stocktake",
    "labels",
    "leds",
    "projects",
    "crew",
    "routes",
    "finance",
    "displays",
]
MODULES: tuple[str, ...] = get_args(Module)


class ModulesRead(BaseModel):
    disabled: list[Module]


class ModuleUpdate(BaseModel):
    enabled: bool


def _in_order(names: object) -> list[str]:
    return [name for name in MODULES if isinstance(names, list) and name in names]


def _stored(setting: AppSetting | None) -> list[str]:
    try:
        return _in_order(json.loads(setting.value_json or "[]")) if setting else []
    except ValueError:
        return []


@router.get("/modules", response_model=ModulesRead)
def get_modules(db: Session = Depends(get_db)) -> dict:
    return {"disabled": _stored(db.scalar(select(AppSetting).where(AppSetting.key == MODULES_KEY)))}


def _locked_setting(db: Session) -> AppSetting:
    query = select(AppSetting).where(AppSetting.key == MODULES_KEY).with_for_update()
    setting = db.scalar(query)
    if setting is None:
        try:
            db.add(AppSetting(key=MODULES_KEY, value_json="[]"))
            db.commit()
        except IntegrityError:
            # Someone else made the first change at the same moment.
            db.rollback()
        setting = db.scalars(query).one()
    return setting


# One module at a time, so two admins (or a change queued offline) do not undo each other.
@router.put("/modules/{module}", response_model=ModulesRead)
def update_module(
    module: Module,
    payload: ModuleUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    setting = _locked_setting(db)
    names = set(_stored(setting))
    if payload.enabled:
        names.discard(module)
    else:
        names.add(module)
    disabled = _in_order(list(names))
    setting.value_json = json.dumps(disabled)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "modules", "action": "update"})
    return {"disabled": disabled}
