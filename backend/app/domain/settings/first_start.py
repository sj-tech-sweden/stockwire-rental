"""How far the first start guide has come.

The guide starts when the first admin account is created. An install without this setting is
older than the guide: nothing invites its admins to set up what they already use, but they can
still open the guide themselves.
"""

import json
from typing import Literal, get_args

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.settings.models import AppSetting

FIRST_START_KEY = "app.first_start"

# In the order of the guide. Keep in step with frontend/src/utils/first-start.js.
GuideStep = Literal["company", "modules", "categories", "email", "users"]
GUIDE_STEPS: tuple[str, ...] = get_args(GuideStep)
StepStatus = Literal["done", "skipped"]


def read_guide(setting: AppSetting | None) -> dict:
    try:
        stored = json.loads(setting.value_json) if setting else {"hidden": True}
    except ValueError:
        stored = None
    if not isinstance(stored, dict):
        stored = {"hidden": True}
    steps = stored.get("steps")
    steps = steps if isinstance(steps, dict) else {}
    return {
        "steps": {
            step: steps.get(step) if steps.get(step) in get_args(StepStatus) else None for step in GUIDE_STEPS
        },
        "hidden": bool(stored.get("hidden")),
    }


def get_guide(db: Session) -> dict:
    return read_guide(db.scalar(select(AppSetting).where(AppSetting.key == FIRST_START_KEY)))


def start_guide(db: Session) -> None:
    """Show the guide to the first admin. Does not commit."""
    if db.scalar(select(AppSetting.id).where(AppSetting.key == FIRST_START_KEY)) is None:
        db.add(AppSetting(key=FIRST_START_KEY, value_json=json.dumps({"steps": {}, "hidden": False})))


def locked_guide(db: Session) -> AppSetting:
    """The stored progress, locked so that two admins don't undo each other's steps."""
    query = select(AppSetting).where(AppSetting.key == FIRST_START_KEY).with_for_update()
    setting = db.scalar(query)
    if setting is None:
        try:
            db.add(AppSetting(key=FIRST_START_KEY, value_json=json.dumps({"steps": {}, "hidden": True})))
            db.commit()
        except IntegrityError:
            # Someone else made the first change at the same moment.
            db.rollback()
        setting = db.scalars(query).one()
    return setting
