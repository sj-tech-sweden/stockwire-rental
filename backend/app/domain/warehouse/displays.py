"""Paired display (TV) service.

Pairing: a display asks for a pairing and shows its 6-digit code and QR code.
A signed-in user claims the code, which creates a ``Display`` row and issues a
token. The display collects the token once by polling its pairing. Pairing
state lives in Valkey with a short TTL; the display token is stored only as a
SHA-256 hash.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.auth.models import User
from app.domain.realtime.events import emit_realtime_event
from app.domain.warehouse.display_data import (
    default_preset_layout,
    ensure_default_preset,
    normalize_preset_layout,
)
from app.domain.warehouse.models import Display, PackingSession
from app.domain.warehouse.packing import room_names
from app.domain.warehouse.valkey import get_valkey

PAIRING_TTL_SECONDS = 600
DISPLAY_ONLINE_SECONDS = 90
TOKEN_PREFIX = "dsp_"
VALID_MODES = ("general", "packing")
DEFAULT_OPTIONS = {"high_contrast": False, "large_type": False, "show_crew": False}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _require_valkey() -> Any:
    client = get_valkey()
    if client is None:
        raise HTTPException(status_code=503, detail="Display pairing needs Valkey, which is unavailable")
    return client


def create_pairing() -> dict[str, Any]:
    client = _require_valkey()
    code = ""
    for _ in range(10):
        candidate = f"{secrets.randbelow(10**6):06d}"
        if client.set(f"display:code:{candidate}", "pending", nx=True, ex=PAIRING_TTL_SECONDS):
            code = candidate
            break
    if not code:
        raise HTTPException(status_code=503, detail="No pairing code available, try again")

    pairing_id = secrets.token_urlsafe(12)
    secret = secrets.token_urlsafe(24)
    client.set(f"display:code:{code}", pairing_id, ex=PAIRING_TTL_SECONDS)
    client.hset(
        f"display:pairing:{pairing_id}",
        mapping={"code": code, "secret_hash": hash_token(secret), "status": "open"},
    )
    client.expire(f"display:pairing:{pairing_id}", PAIRING_TTL_SECONDS)
    return {"pairing_id": pairing_id, "secret": secret, "code": code, "expires_in": PAIRING_TTL_SECONDS}


def poll_pairing(pairing_id: str, secret: str) -> dict[str, Any]:
    client = _require_valkey()
    key = f"display:pairing:{pairing_id}"
    record = client.hgetall(key) or {}
    if not record or record.get("secret_hash") != hash_token(secret):
        return {"status": "expired"}
    if record.get("status") == "claimed":
        token = record.get("token")
        display_id = int(record.get("display_id") or 0) or None
        client.delete(key, f"display:code:{record.get('code')}")
        return {"status": "claimed", "token": token, "display_id": display_id}
    return {"status": "open"}


def claim_pairing(db: Session, code: str, name: str, user: User) -> Display:
    client = _require_valkey()
    pairing_id = client.get(f"display:code:{code}")
    if not pairing_id or pairing_id == "pending":
        raise HTTPException(status_code=404, detail="Code not found or expired")
    if not client.set(f"display:claim:{pairing_id}", str(user.id), nx=True, ex=PAIRING_TTL_SECONDS):
        raise HTTPException(status_code=409, detail="This code was already used")

    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    display = Display(
        name=name.strip(),
        token_hash=hash_token(token),
        mode="general",
        layout=[],
        preset_id=ensure_default_preset(db).id,
        options=dict(DEFAULT_OPTIONS),
        created_by_user_id=user.id,
    )
    db.add(display)
    db.commit()
    db.refresh(display)

    key = f"display:pairing:{pairing_id}"
    client.hset(key, mapping={"status": "claimed", "token": token, "display_id": str(display.id)})
    client.expire(key, PAIRING_TTL_SECONDS)
    client.delete(f"display:code:{code}")
    emit_realtime_event("displays.updated", {"entity": "display", "action": "create", "id": display.id})
    return display


def find_display_by_token(db: Session, token: str | None) -> Display | None:
    if not token or not token.startswith(TOKEN_PREFIX):
        return None
    return db.scalar(
        select(Display).where(Display.token_hash == hash_token(token), Display.revoked_at.is_(None))
    )


def display_rooms(display: Display) -> set[str]:
    rooms = {f"display:{display.id}"}
    if display.job_id is not None:
        rooms.add(f"job:{display.job_id}")
    return rooms


def touch_display(db: Session, display: Display) -> None:
    display.last_seen_at = datetime.now(UTC)
    db.commit()


def active_packing_session(db: Session, display: Display) -> PackingSession | None:
    if display.mode != "packing" or display.job_id is None:
        return None
    return db.scalar(
        select(PackingSession)
        # A check-in (return) session for the same job is not what a packing display shows.
        .where(
            PackingSession.job_id == display.job_id,
            PackingSession.status == "active",
            PackingSession.mode == "pack",
        )
        .order_by(PackingSession.id.desc())
    )


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def effective_layout(display: Display) -> list[dict]:
    if display.preset is not None:
        return normalize_preset_layout(display.preset.layout)
    if display.layout:
        return normalize_preset_layout(display.layout)
    return default_preset_layout()


def display_read(display: Display) -> dict[str, Any]:
    last_seen = display.last_seen_at
    online = bool(last_seen) and (datetime.now(UTC) - _as_utc(last_seen)).total_seconds() <= DISPLAY_ONLINE_SECONDS
    return {
        "id": display.id,
        "name": display.name,
        "mode": display.mode,
        "job_id": display.job_id,
        "layout": effective_layout(display),
        "preset_id": display.preset_id,
        "preset_name": display.preset.name if display.preset is not None else None,
        "options": {**DEFAULT_OPTIONS, **(display.options or {})},
        "created_at": display.created_at,
        "last_seen_at": display.last_seen_at,
        "online": online,
    }


def notify_presets_changed(db: Session, preset_id: int) -> None:
    """Tell every display that uses a preset to reload its layout."""
    displays = db.scalars(select(Display).where(Display.preset_id == preset_id, Display.revoked_at.is_(None))).all()
    for display in displays:
        notify_display(display, "preset")


def notify_display(display: Display, action: str) -> None:
    rooms = [f"display:{display.id}", "warehouse"]
    if display.job_id is not None:
        rooms.extend(room_names(display.job_id))
    emit_realtime_event(
        "displays.updated",
        {"entity": "display", "action": action, "id": display.id, "job_id": display.job_id},
        rooms=rooms,
    )


def ensure_mode(mode: str) -> str:
    if mode not in VALID_MODES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unsupported display mode")
    return mode
