from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.settings.models import AppSetting

DATE_BUFFERS_KEY = "cases.date_buffers"
CASE_RULES_KEY = "cases.rules"

DEFAULT_DATE_BUFFERS: dict[str, int] = {"pre_days": 1, "post_days": 1}
DEFAULT_CASE_RULES: list[dict[str, Any]] = []

MATCH_TYPES = {"product", "category", "product_type", "tag"}


def _load(db: Session, key: str, default: Any) -> Any:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == key))
    if setting is None:
        return default
    try:
        value = json.loads(setting.value_json)
    except (TypeError, ValueError):
        return default
    return value if value is not None else default


def get_date_buffers(db: Session) -> dict[str, int]:
    data = _load(db, DATE_BUFFERS_KEY, {})
    result = dict(DEFAULT_DATE_BUFFERS)
    if isinstance(data, dict):
        for field in ("pre_days", "post_days"):
            value = data.get(field)
            if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 30:
                result[field] = value
    return result


def get_case_rules(db: Session) -> list[dict[str, Any]]:
    data = _load(db, CASE_RULES_KEY, [])
    if not isinstance(data, list):
        return []
    rules: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        match_type = str(item.get("matchType") or item.get("match_type") or "product")
        if match_type not in MATCH_TYPES:
            continue
        case_product_id = item.get("caseProductId") or item.get("case_product_id")
        try:
            case_id = int(case_product_id)
        except (TypeError, ValueError):
            continue
        rules.append(
            {
                "id": str(item.get("id") or ""),
                "matchType": match_type,
                "value": str(item.get("value") or ""),
                "caseProductId": case_id,
                "reason": str(item.get("reason") or ""),
                "enabled": bool(item.get("enabled", True)),
            }
        )
    return rules


def follow_category_rename(db: Session, old_name: str, new_name: str, *, still_used: bool) -> None:
    """Keep the rules for a category working after a rename: they hold its name.

    With `still_used`, another category has the old name too, so the rule stays and gets a copy.
    """
    rules: list[dict[str, Any]] = []
    changed = False
    for rule in get_case_rules(db):
        if rule["matchType"] != "category" or rule["value"].strip().lower() != old_name.strip().lower():
            rules.append(rule)
            continue
        changed = True
        if still_used:
            rules.append(rule)
        rules.append({**rule, "id": uuid4().hex if still_used else rule["id"], "value": new_name})
    if changed:
        _upsert(db, CASE_RULES_KEY, rules)


def _upsert(db: Session, key: str, value: Any) -> None:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == key))
    if setting is None:
        setting = AppSetting(key=key, value_json=json.dumps(value))
        db.add(setting)
    else:
        setting.value_json = json.dumps(value)
    db.flush()


def save_settings(db: Session, buffers: dict[str, int], rules: list[dict[str, Any]]) -> None:
    _upsert(db, DATE_BUFFERS_KEY, buffers)
    _upsert(db, CASE_RULES_KEY, rules)
