from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.history.models import EntityEditHistory, EntityEditState
from app.domain.history.registry import (
    entity_label,
    is_sensitive,
    label_for,
    side_effects_for,
)
from app.domain.realtime.events import emit_realtime_event

COALESCE_WINDOW_SECONDS = 10


@dataclass
class AutoSaveMeta:
    client_edit_id: str | None = None
    coalesce_key: str | None = None
    summary: str = ""
    fields: list[str] = field(default_factory=list)
    reversible: bool = True
    side_effects: list[str] = field(default_factory=list)
    source: str = "ui"
    action: str = "update"
    expected_revision: int | None = None


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def get_autosave_meta(request: Request) -> AutoSaveMeta | None:
    """FastAPI dependency: parse the optional auto-save context header."""
    raw = request.headers.get("X-Auto-Save-Meta")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return AutoSaveMeta(
        client_edit_id=str(data.get("clientEditId") or "")[:64] or None,
        coalesce_key=str(data.get("coalesceKey") or "")[:128] or None,
        summary=str(data.get("summary") or "")[:500],
        fields=[str(f) for f in (data.get("fields") or []) if isinstance(f, str)],
        reversible=bool(data.get("reversible", True)),
        side_effects=[str(s) for s in (data.get("sideEffects") or []) if isinstance(s, str)],
        source=str(data.get("source") or "ui")[:24],
        action=str(data.get("action") or "update")[:16],
        expected_revision=_optional_int(data.get("expectedRevision")),
    )


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool, float)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    return str(value)


def capture_before(obj: Any, keys: Any) -> dict[str, Any]:
    """Snapshot field values from an ORM object before an update is applied."""
    result: dict[str, Any] = {}
    for key in keys:
        if isinstance(key, str) and hasattr(obj, key) and not is_sensitive(key):
            result[key] = _jsonable(getattr(obj, key))
    return result


def actor_name(actor: User) -> str:
    return (actor.full_name or actor.email or "Unknown user") if actor else "Unknown user"


def _summarise(entity_type: str, changes: dict, meta: AutoSaveMeta) -> str:
    if meta.summary:
        return meta.summary
    if meta.action == "create":
        return f"Created {entity_label(entity_type)}"
    if meta.action == "delete":
        return f"Deleted {entity_label(entity_type)}"
    fields = [label_for(entity_type, field) for field in changes]
    if not fields:
        return f"Updated {entity_label(entity_type)}"
    if len(fields) == 1:
        return f"Changed {fields[0]}"
    return f"Changed {', '.join(fields[:-1])} and {fields[-1]}"


def _state(db: Session, entity_type: str, entity_id: int, for_update: bool = False) -> EntityEditState:
    row = (
        db.scalar(
            select(EntityEditState)
            .where(
                EntityEditState.entity_type == entity_type,
                EntityEditState.entity_id == entity_id,
            )
            .with_for_update()
        )
        if for_update
        else db.get(EntityEditState, (entity_type, entity_id))
    )
    if row is None:
        row = EntityEditState(entity_type=entity_type, entity_id=entity_id, revision=0)
        db.add(row)
        db.flush()
    return row


def _actor_user_id(actor: User | None) -> int | None:
    """The ``users.id`` to store as a history row's actor, or None when there is no real user.

    An API-key caller (Stagewire's sync, for example) is a stand-in ``User(id=None, email="api-key:<name>")``
    built by ``auth.deps._api_key_user`` and never stored, so its id is not in ``users``. Writing it
    breaks the ``entity_edit_history.actor_user_id`` foreign key on Postgres and turns every update
    made with a key into a 500 (SQLite in the tests does not enforce the key, so it went unseen). Such
    rows keep the key's name in ``actor_name`` and ``source="external"`` instead.
    """
    if actor is None or not actor.id or (actor.email or "").startswith("api-key:"):
        return None
    return actor.id


def record_change(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    actor: User,
    meta: AutoSaveMeta | None = None,
) -> EntityEditHistory | None:
    """Stage a history row (caller commits) and emit ``history.updated``.

    Repeated edits with the same ``coalesce_key`` are merged into one row while
    keeping the original ``before`` values, so bursts of typing produce one
    clean undo step instead of one per keystroke.
    """
    meta = meta or AutoSaveMeta()
    before = {k: _jsonable(v) for k, v in (before or {}).items() if not is_sensitive(k)}
    after = {k: _jsonable(v) for k, v in (after or {}).items() if not is_sensitive(k)}

    keys = set(before) | set(after)
    changes = {
        key: {"before": before.get(key), "after": after.get(key)}
        for key in keys
        if before.get(key) != after.get(key)
    }
    if not changes and meta.action not in {"create", "delete"}:
        return None

    if meta.client_edit_id:
        existing = db.scalar(
            select(EntityEditHistory).where(
                EntityEditHistory.entity_type == entity_type,
                EntityEditHistory.entity_id == entity_id,
                EntityEditHistory.client_edit_id == meta.client_edit_id,
            )
        )
        if existing is not None:
            return existing

    actor_id = _actor_user_id(actor)
    source = meta.source
    if actor is not None and actor.email and actor.email.startswith("api-key:"):
        source = "external"

    effects = list(dict.fromkeys([*side_effects_for(entity_type, list(changes)), *meta.side_effects]))
    reversible = bool(meta.reversible and entity_type not in {"scan"})

    state_row = _state(db, entity_type, entity_id)
    state_row.revision = int(state_row.revision or 0) + 1

    row: EntityEditHistory | None = None
    if (
        meta.coalesce_key
        and meta.action == "update"
    ):
        row = db.scalar(
            select(EntityEditHistory)
            .where(
                EntityEditHistory.entity_type == entity_type,
                EntityEditHistory.entity_id == entity_id,
                EntityEditHistory.coalesce_key == meta.coalesce_key,
                # an API-key actor has no user id: match on its name instead
                EntityEditHistory.actor_user_id == actor_id
                if actor_id is not None
                else EntityEditHistory.actor_name == actor_name(actor),
                EntityEditHistory.state == "applied",
            )
            .order_by(EntityEditHistory.created_at.desc(), EntityEditHistory.id.desc())
        )
        if row is not None and datetime.now(UTC) - _as_utc(row.created_at) > timedelta(seconds=COALESCE_WINDOW_SECONDS):
            row = None

    if row is not None:
        merged = dict(row.changes_json or {})
        for key, change in changes.items():
            if key in merged:
                merged[key] = {"before": merged[key].get("before"), "after": change.get("after")}
            else:
                merged[key] = change
        row.changes_json = merged
        row.before_json = {**(row.before_json or {}), **before}
        row.after_json = {**(row.after_json or {}), **after}
        row.summary = _summarise(entity_type, merged, meta)
        row.created_at = datetime.now(UTC)
        row.client_edit_id = meta.client_edit_id
        row.revision = state_row.revision
        row.side_effects_json = effects
        row.reversible = reversible
    else:
        row = EntityEditHistory(
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user_id=actor_id,
            actor_name=actor_name(actor),
            created_at=datetime.now(UTC),
            summary=_summarise(entity_type, changes, meta),
            changes_json=changes,
            before_json=before,
            after_json=after,
            client_edit_id=meta.client_edit_id,
            coalesce_key=meta.coalesce_key,
            source=source,
            action=meta.action,
            state="applied",
            revision=state_row.revision,
            reversible=reversible,
            side_effects_json=effects,
        )
        db.add(row)
        db.flush()

    state_row.last_entry_id = row.id
    emit_realtime_event(
        "history.updated",
        {
            "entity": "edit_history",
            "action": "record",
            "entity_type": entity_type,
            "entity_id": entity_id,
            "id": row.id,
            "revision": state_row.revision,
        },
    )
    return row


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def track_update(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    obj: Any,
    before: dict[str, Any],
    actor: User,
    meta: AutoSaveMeta | None = None,
) -> EntityEditHistory | None:
    """Convenience wrapper for endpoint update paths after applying a patch."""
    return record_change(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        before=before,
        after=capture_before(obj, list(before)),
        actor=actor,
        meta=meta,
    )


def record_action(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    action: str,
    payload: dict[str, Any] | None,
    actor: User,
    meta: AutoSaveMeta | None = None,
) -> EntityEditHistory | None:
    """History for a create/delete where one side of the diff is empty."""
    meta = meta or AutoSaveMeta()
    meta.action = action
    clean = {k: _jsonable(v) for k, v in (payload or {}).items() if not is_sensitive(k)}
    if action == "delete":
        return record_change(
            db,
            entity_type=entity_type,
            entity_id=entity_id,
            before=clean,
            after={},
            actor=actor,
            meta=meta,
        )
    return record_change(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        before={},
        after=clean,
        actor=actor,
        meta=meta,
    )
