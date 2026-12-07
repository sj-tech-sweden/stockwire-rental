"""Valkey helpers for warehouse coordination.

Valkey holds short-lived coordination state only: an in-flight lock per packing
``scan_id`` and device presence per packing session. The database remains the
source of truth (``packing_scans.scan_id`` is unique), so every helper here
degrades to ``None`` / empty results when Valkey is unreachable.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from redis import Redis

from app.config import settings

logger = logging.getLogger(__name__)

SCAN_LOCK_TTL_SECONDS = 30
PRESENCE_TTL_SECONDS = 60
RETRY_AFTER_FAILURE_SECONDS = 10.0

_client: Any = None
_failed_at: float | None = None


def get_valkey() -> Any:
    """Return a connected client, or ``None`` if Valkey is unavailable."""
    global _client, _failed_at
    if _client is not None:
        return _client
    if _failed_at is not None and time.monotonic() - _failed_at < RETRY_AFTER_FAILURE_SECONDS:
        return None
    try:
        client = Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        client.ping()
    except Exception as exc:  # noqa: BLE001 - Valkey is optional for correctness
        logger.debug("Valkey unavailable for warehouse coordination: %s", exc)
        _failed_at = time.monotonic()
        return None
    _client = client
    _failed_at = None
    return _client


def override_valkey(client: Any) -> None:
    """Replace the shared client. Used by tests to inject an in-memory double."""
    global _client, _failed_at
    _client = client
    _failed_at = None


def claim_scan_lock(scan_id: str) -> bool | None:
    """Take a short processing lock for a scan. ``None`` means Valkey is unavailable."""
    client = get_valkey()
    if client is None:
        return None
    try:
        return bool(client.set(f"packing:scan:{scan_id}", "1", nx=True, ex=SCAN_LOCK_TTL_SECONDS))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Valkey scan lock failed: %s", exc)
        return None


def touch_presence(session_id: int, client_id: str) -> None:
    client = get_valkey()
    if client is None:
        return
    key = f"packing:presence:{session_id}"
    try:
        client.hset(key, client_id, str(time.time()))
        client.expire(key, PRESENCE_TTL_SECONDS * 10)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Valkey presence update failed: %s", exc)


def active_presence(session_id: int) -> list[str]:
    client = get_valkey()
    if client is None:
        return []
    try:
        entries = client.hgetall(f"packing:presence:{session_id}") or {}
    except Exception as exc:  # noqa: BLE001
        logger.debug("Valkey presence read failed: %s", exc)
        return []
    now = time.time()
    return sorted(
        client_id
        for client_id, seen in entries.items()
        if now - float(seen) <= PRESENCE_TTL_SECONDS
    )
