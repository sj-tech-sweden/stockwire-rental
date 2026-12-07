from __future__ import annotations

import asyncio
import json
import re

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from jwt import PyJWTError as JWTError

from app.db import session as db_session
from app.domain.auth.security import decode_token
from app.domain.realtime.hub import realtime_hub
from app.domain.warehouse.displays import TOKEN_PREFIX, display_rooms, find_display_by_token

router = APIRouter(prefix="/realtime", tags=["realtime"])

IDLE_TIMEOUT_SECONDS = 60
ROOM_PATTERN = re.compile(r"^(warehouse|job:\d+|display:\d+)$")


def _display_rooms(token: str) -> set[str] | None:
    db = db_session.SessionLocal()
    try:
        display = find_display_by_token(db, token)
        return display_rooms(display) if display is not None else None
    finally:
        db.close()


def _display_is_active(token: str) -> bool:
    db = db_session.SessionLocal()
    try:
        return find_display_by_token(db, token) is not None
    finally:
        db.close()


async def _authenticate(token: str) -> set[str] | None:
    """Return the rooms a connection starts in, or ``None`` if the token is rejected."""
    if token.startswith(TOKEN_PREFIX):
        return await anyio.to_thread.run_sync(_display_rooms, token)
    try:
        decode_token(token)
    except JWTError:
        return None
    return set()


@router.websocket("/ws")
async def websocket_updates(websocket: WebSocket, token: str | None = None) -> None:
    if not token:
        await websocket.close(code=1008, reason="Authentication required")
        return

    rooms = await _authenticate(token)
    if rooms is None:
        await websocket.close(code=1008, reason="Invalid token")
        return

    await realtime_hub.connect(websocket, rooms)
    display_token = token if token.startswith(TOKEN_PREFIX) else None

    try:
        while True:
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=IDLE_TIMEOUT_SECONDS)
            except TimeoutError:
                break
            if display_token is not None and not await anyio.to_thread.run_sync(_display_is_active, display_token):
                # A revoked display loses its socket on its next message.
                await websocket.close(code=1008, reason="Display revoked")
                break
            await _handle_message(websocket, raw, display_token)
    except WebSocketDisconnect:
        pass
    finally:
        await realtime_hub.disconnect(websocket)


def _display_allowed_rooms(token: str) -> set[str]:
    """Rooms a display may join: the shared warehouse room, itself, and its current job."""
    db = db_session.SessionLocal()
    try:
        display = find_display_by_token(db, token)
        if display is None:
            return set()
        return {"warehouse", *display_rooms(display)}
    finally:
        db.close()


async def _handle_message(websocket: WebSocket, raw: str, display_token: str | None = None) -> None:
    try:
        message = json.loads(raw)
    except (TypeError, ValueError):
        return
    if not isinstance(message, dict):
        return

    kind = message.get("type")
    if kind == "ping":
        await websocket.send_json({"type": "pong"})
        return

    room = str(message.get("room") or "")
    if kind in {"subscribe", "unsubscribe"} and ROOM_PATTERN.match(room):
        if display_token is not None and kind == "subscribe":
            allowed = await anyio.to_thread.run_sync(_display_allowed_rooms, display_token)
            if room not in allowed:
                await websocket.send_json({"type": "denied", "room": room})
                return
        if kind == "subscribe":
            await realtime_hub.subscribe(websocket, room)
        else:
            await realtime_hub.unsubscribe(websocket, room)
        await websocket.send_json({"type": kind + "d", "room": room})
