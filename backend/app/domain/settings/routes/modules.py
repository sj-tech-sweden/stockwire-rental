"""Which optional modules the app shows.

Turning a module off only hides it in the app. Its data stays, and the API and the
integrations that use it keep working, so turning it back on loses nothing.

A module has a setting for everyone, and can have one for a role and one for a user. The most
specific one counts: the user's, then the role's, then the one for everyone.
"""

import json
from typing import Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.models import AppSetting, ModuleOverride

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])

MODULES_KEY = "app.disabled_modules"

# Keep in step with frontend/src/utils/modules.js.
Module = Literal[
    "purchasing",
    "transfers",
    "stocktake",
    "labels",
    "leds",
    "maintenance",
    "followUps",
    "projects",
    "crew",
    "routes",
    "finance",
    "displays",
    "companies",
    "persons",
    "venues",
    "reports",
    "activity",
    "assistant",
]
MODULES: tuple[str, ...] = get_args(Module)
RoleName = Literal["admin", "manager", "warehouse", "viewer"]


class ModulesRead(BaseModel):
    """What is off for the one who asks."""

    disabled: list[Module]


class ModuleRules(BaseModel):
    """Every setting. A role or user without its own setting for a module is left out."""

    # Off for everyone, unless a role or user has its own setting.
    disabled: list[Module]
    roles: dict[RoleName, dict[Module, bool]]
    users: dict[int, dict[Module, bool]]


class ModuleUpdate(BaseModel):
    enabled: bool


class ModuleOverrideUpdate(BaseModel):
    # Null takes the own setting away.
    enabled: bool | None


def _in_order(names: object) -> list[str]:
    return [name for name in MODULES if isinstance(names, list) and name in names]


def _stored(setting: AppSetting | None) -> list[str]:
    try:
        return _in_order(json.loads(setting.value_json or "[]")) if setting else []
    except ValueError:
        return []


def _disabled_for_everyone(db: Session) -> list[str]:
    return _stored(db.scalar(select(AppSetting).where(AppSetting.key == MODULES_KEY)))


def _rules(db: Session) -> dict:
    roles: dict[str, dict[str, bool]] = {}
    users: dict[int, dict[str, bool]] = {}
    for row in db.scalars(select(ModuleOverride).where(ModuleOverride.module.in_(MODULES))):
        own = roles.setdefault(row.role, {}) if row.user_id is None else users.setdefault(row.user_id, {})
        own[row.module] = row.enabled
    return {"disabled": _disabled_for_everyone(db), "roles": roles, "users": users}


@router.get("/modules", response_model=ModulesRead)
def get_modules(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    enabled = dict.fromkeys(MODULES, True) | dict.fromkeys(_disabled_for_everyone(db), False)
    # An API key is not a person, so only the setting for everyone counts for it.
    if user.id is not None:
        own = db.scalars(
            select(ModuleOverride)
            .where(or_(ModuleOverride.role == user.role, ModuleOverride.user_id == user.id))
            # The role first, so the user's own setting has the last word.
            .order_by(ModuleOverride.user_id.is_not(None))
        )
        enabled |= {row.module: row.enabled for row in own if row.module in enabled}
    return {"disabled": [name for name in MODULES if not enabled[name]]}


@router.get("/modules/rules", response_model=ModuleRules)
def get_module_rules(db: Session = Depends(get_db), _: User = Depends(require_admin)) -> dict:
    return _rules(db)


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
@router.put("/modules/{module}", response_model=ModuleRules)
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
    setting.value_json = json.dumps(_in_order(list(names)))
    return _saved(db)


@router.put("/modules/roles/{role}/{module}", response_model=ModuleRules)
def update_role_module(
    role: RoleName,
    module: Module,
    payload: ModuleOverrideUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    return _save_override(db, module, payload.enabled, role=role)


@router.put("/modules/users/{user_id}/{module}", response_model=ModuleRules)
def update_user_module(
    user_id: int,
    module: Module,
    payload: ModuleOverrideUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _save_override(db, module, payload.enabled, user_id=user_id)


def _save_override(db: Session, module: str, enabled: bool | None, **target: str | int) -> dict:
    # Every change waits for the same row, so two admins can't both add the same setting.
    _locked_setting(db)
    override = db.scalar(select(ModuleOverride).filter_by(module=module, **target))
    if enabled is None:
        if override is not None:
            db.delete(override)
    elif override is None:
        db.add(ModuleOverride(module=module, enabled=enabled, **target))
    else:
        override.enabled = enabled
    return _saved(db)


def _saved(db: Session) -> dict:
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "modules", "action": "update"})
    return _rules(db)
