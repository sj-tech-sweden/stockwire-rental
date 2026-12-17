"""Run the periodic integration jobs once across all worker processes.

Every worker process starts the same scheduler. ``run_job`` makes sure a job runs
on one worker at a time (a Valkey lock), and that a job which keeps failing waits
longer before its next try (exponential backoff, capped). Backoff state is kept in
Valkey so every worker sees it.

Without Valkey the lock and the backoff fall back to this process only. That is
correct for a single worker; with several workers it can run a job twice, so a
warning is logged.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from typing import Literal

from app.domain.warehouse.valkey import get_valkey

logger = logging.getLogger(__name__)

# A job must finish within this, or another worker may start it again.
LOCK_TTL_SECONDS = 3600
BACKOFF_BASE_SECONDS = 60
BACKOFF_MAX_SECONDS = 3600

Outcome = Literal["ran", "failed", "skipped-locked", "skipped-backoff"]

_local_lock = threading.Lock()
_local_locks: dict[str, str] = {}
_local_state: dict[str, dict] = {}
_warned_without_valkey = False


def _warn_without_valkey() -> None:
    global _warned_without_valkey
    if not _warned_without_valkey:
        _warned_without_valkey = True
        logger.warning("Valkey unavailable: periodic jobs are coordinated within this process only")


def _claim(name: str, owner: str) -> bool:
    client = get_valkey()
    if client is not None:
        try:
            return bool(client.set(f"job-lock:{name}", owner, nx=True, ex=LOCK_TTL_SECONDS))
        except Exception:
            logger.debug("Valkey lock for %s failed", name, exc_info=True)
    _warn_without_valkey()
    with _local_lock:
        if name in _local_locks:
            return False
        _local_locks[name] = owner
        return True


def _release(name: str, owner: str) -> None:
    client = get_valkey()
    if client is not None:
        try:
            if client.get(f"job-lock:{name}") == owner:
                client.delete(f"job-lock:{name}")
            return
        except Exception:
            logger.debug("Valkey unlock for %s failed", name, exc_info=True)
    with _local_lock:
        if _local_locks.get(name) == owner:
            del _local_locks[name]


def _load_state(name: str) -> dict:
    client = get_valkey()
    if client is not None:
        try:
            raw = client.get(f"job-state:{name}")
            return json.loads(raw) if raw else {"failures": 0, "next_try": 0.0}
        except Exception:
            logger.debug("Valkey state read for %s failed", name, exc_info=True)
    with _local_lock:
        return dict(_local_state.get(name, {"failures": 0, "next_try": 0.0}))


def _save_state(name: str, state: dict) -> None:
    client = get_valkey()
    if client is not None:
        try:
            client.set(f"job-state:{name}", json.dumps(state))
            return
        except Exception:
            logger.debug("Valkey state write for %s failed", name, exc_info=True)
    with _local_lock:
        _local_state[name] = state


def backoff_seconds(failures: int) -> int:
    return min(BACKOFF_BASE_SECONDS * (2 ** max(failures - 1, 0)), BACKOFF_MAX_SECONDS)


def run_job(name: str, fn: Callable[[], object], *, now: float | None = None) -> Outcome:
    """Run ``fn`` if the job is due, not locked by another worker, and not backing off.

    ``fn`` must raise on failure; the runner counts the failure and backs off.
    """
    current = time.time() if now is None else now
    state = _load_state(name)
    if current < state.get("next_try", 0.0):
        return "skipped-backoff"

    owner = uuid.uuid4().hex
    if not _claim(name, owner):
        return "skipped-locked"
    try:
        fn()
    except Exception:
        failures = int(state.get("failures", 0)) + 1
        delay = backoff_seconds(failures)
        _save_state(name, {"failures": failures, "next_try": current + delay})
        logger.exception("Periodic job %s failed (failure %d); next try in %ds", name, failures, delay)
        return "failed"
    else:
        _save_state(name, {"failures": 0, "next_try": 0.0})
        return "ran"
    finally:
        _release(name, owner)


def reset_for_tests() -> None:
    """Forget local locks and backoff state. Used by tests."""
    with _local_lock:
        _local_locks.clear()
        _local_state.clear()
