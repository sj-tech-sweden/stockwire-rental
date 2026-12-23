"""The backup settings and how the last backups went, stored with the other settings."""

from __future__ import annotations

import json
import os
import secrets
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.settings.models import AppSetting

SETTINGS_KEY = "app.backup"
STATUS_KEY = "app.backup_status"
# Set by a restore: the other systems have moved on since the backup was made.
PAUSED_KEY = "app.paused_after_restore"

SERVER, S3 = "server", "s3"

DEFAULTS: dict[str, Any] = {
    "schedule": {
        "enabled": False,
        "frequency": "daily",
        "weekday": 0,
        "time": "03:00",
        "timezone": "UTC",
        "keep": 14,
    },
    SERVER: {"encrypt": False, "key": ""},
    S3: {
        "enabled": False,
        "endpoint_url": "",
        "region": "",
        "bucket": "",
        "prefix": "stockwire-backups",
        "access_key_id": "",
        "secret_access_key": "",
        "encrypt": False,
        "key": "",
    },
    # Keys that are no longer used, so that older backups in the list still open.
    "old_keys": [],
}


def _row(db: Session, key: str) -> AppSetting | None:
    return db.scalar(select(AppSetting).where(AppSetting.key == key))


def _read(db: Session, key: str) -> dict[str, Any] | None:
    row = _row(db, key)
    if row is None:
        return None
    try:
        stored = json.loads(row.value_json)
    except ValueError:
        return None
    return stored if isinstance(stored, dict) else None


def _write(db: Session, key: str, content: dict[str, Any]) -> None:
    row = _row(db, key)
    if row is None:
        row = AppSetting(key=key)
        db.add(row)
    row.value_json = json.dumps(content)
    db.commit()


def load(db: Session) -> dict[str, Any]:
    stored = _read(db, SETTINGS_KEY) or {}
    config = deepcopy(DEFAULTS)
    for part, defaults in DEFAULTS.items():
        if isinstance(defaults, dict) and isinstance(stored.get(part), dict):
            config[part].update({name: value for name, value in stored[part].items() if name in defaults})
        elif isinstance(defaults, list) and isinstance(stored.get(part), list):
            config[part] = stored[part]
    return config


def save(db: Session, config: dict[str, Any]) -> None:
    _write(db, SETTINGS_KEY, config)


def raw_values(db: Session) -> dict[str, str]:
    """The stored rows as they are, to put back after a restore."""
    return {key: row.value_json for key in (SETTINGS_KEY, STATUS_KEY) if (row := _row(db, key)) is not None}


def load_status(db: Session) -> dict[str, Any]:
    status = {"last_success_at": None, "last_slot_at": None, "last_error": None, "notified_at": None}
    return {**status, **(_read(db, STATUS_KEY) or {})}


def save_status(db: Session, **changes: Any) -> None:
    _write(db, STATUS_KEY, {**load_status(db), **changes})


def paused(db: Session) -> dict[str, Any] | None:
    return _read(db, PAUSED_KEY)


def resume(db: Session) -> None:
    row = _row(db, PAUSED_KEY)
    if row is not None:
        db.delete(row)
        db.commit()


# ── Keys ─────────────────────────────────────────────────────────────────────

# Without letters and digits that look alike.
_KEY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_key() -> str:
    """Eight groups of five, about 198 bits: easy to copy and impossible to guess."""
    return "-".join("".join(secrets.choice(_KEY_ALPHABET) for _ in range(5)) for _ in range(8))


def key_for(config: dict[str, Any], place: str) -> str | None:
    return config[place]["key"] if config[place]["encrypt"] else None


def known_keys(config: dict[str, Any]) -> list[str]:
    return [config[SERVER]["key"], config[S3]["key"], *config["old_keys"]]


# ── The environment ──────────────────────────────────────────────────────────

_ALSO = {
    "API_KEY_PEPPER",
    "PASSWORD_PEPPER",
    "API_KEY_PBKDF2_ITERATIONS",
    "FX_AUTO_SYNC",
    "PUBLIC_APP_URL",
    "STOCKWIRE_MCP_READONLY",
}
# Set by the compose file. They belong to the containers, not to the install.
_CONTAINER = {
    "APP_HOST",
    "APP_PORT",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "REDIS_URL",
    "MQTT_BROKER_HOST",
    "MQTT_BROKER_PORT",
    "STORAGE_LOCAL_PATH",
    "BACKUP_LOCAL_PATH",
    # The start command replaces it with the networks of the containers.
    "FORWARDED_ALLOW_IPS",
}
# A new server has a database password of its own, and a restore signs everyone out anyway.
_NOT_NEEDED_AFTER_MOVE = {"POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "JWT_SECRET_KEY"}


def environment() -> dict[str, str]:
    """The app's settings from ``infra/env/.env``. They hold secrets: only for encrypted backups."""
    names = ({name.upper() for name in Settings.model_fields} | _ALSO) - _CONTAINER
    return {name: os.environ[name] for name in names if os.environ.get(name)}


def environment_to_copy(saved_lines: dict[str, str]) -> list[str]:
    """The lines of a backup that this server doesn't have, for its own .env file."""
    from app.domain.backups.archive import environment_lines

    current = environment_lines(environment())
    return [
        line
        for name, line in sorted(saved_lines.items())
        if name not in _NOT_NEEDED_AFTER_MOVE and current.get(name) != line
    ]


# ── The schedule ─────────────────────────────────────────────────────────────


def latest_slot(schedule: dict[str, Any], now: datetime) -> datetime:
    """The last moment, up to ``now``, at which a backup should have started."""
    zone = ZoneInfo(schedule["timezone"])
    hour, minute = (int(part) for part in schedule["time"].split(":"))
    local = now.astimezone(zone)
    days = 7 if schedule["frequency"] == "weekly" else 1
    day = local.date()
    if days == 7:
        day -= timedelta(days=(day.weekday() - schedule["weekday"]) % 7)
    slot = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    if slot > local:
        day -= timedelta(days=days)
        slot = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    return slot.astimezone(UTC)


def parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
