"""Run the periodic integration jobs once across all worker processes.

Every worker process starts the same scheduler. ``run_job`` makes sure a job runs
on one worker at a time (a Valkey lock), and that a job which keeps failing waits
longer before its next try (exponential backoff, capped). Backoff state is kept in
Valkey so every worker sees it.

The lock is renewed while the job runs, so a long sync keeps it. Without Valkey
the lock and the backoff fall back to this process only; that is correct for a
single worker, and a warning is logged because several workers could then run a
job twice.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal

from app.domain.warehouse.valkey import get_valkey

logger = logging.getLogger(__name__)

# A lock lasts this long without renewal. The heartbeat renews it every third of it.
LOCK_TTL_SECONDS = 300
HEARTBEAT_SECONDS = LOCK_TTL_SECONDS / 3
BACKOFF_BASE_SECONDS = 60
BACKOFF_MAX_SECONDS = 3600

# Delete the lock only if it is still ours, in one step.
_RELEASE_SCRIPT = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"

Outcome = Literal["ran", "failed", "skipped-locked", "skipped-backoff"]

_local_lock = threading.Lock()
_local_locks: dict[str, str] = {}
_local_state: dict[str, dict] = {}
_warned_without_valkey = threading.Event()


def _warn_without_valkey() -> None:
    if not _warned_without_valkey.is_set():
        _warned_without_valkey.set()
        logger.warning("Valkey unavailable: periodic jobs are coordinated within this process only")


def _valkey_key(name: str) -> str:
    return f"job-lock:{name}"


def _try_claim_local(name: str, owner: str) -> bool:
    with _local_lock:
        if name in _local_locks:
            return False
        _local_locks[name] = owner
        return True


def _claim(name: str, owner: str) -> bool:
    client = get_valkey()
    if client is not None:
        try:
            return bool(client.set(_valkey_key(name), owner, nx=True, ex=LOCK_TTL_SECONDS))
        except Exception:
            logger.debug("Valkey lock for %s failed", name, exc_info=True)
    _warn_without_valkey()
    return _try_claim_local(name, owner)


def _release(name: str, owner: str) -> None:
    # Always clear the local lock: it is set whenever Valkey was unavailable at claim time.
    with _local_lock:
        if _local_locks.get(name) == owner:
            del _local_locks[name]
    client = get_valkey()
    if client is None:
        return
    try:
        try:
            client.eval(_RELEASE_SCRIPT, 1, _valkey_key(name), owner)
        except AttributeError:
            # Clients without scripting: check-then-delete (a rare race, not fatal).
            if client.get(_valkey_key(name)) == owner:
                client.delete(_valkey_key(name))
    except Exception:
        logger.debug("Valkey unlock for %s failed", name, exc_info=True)


def _renew(name: str, owner: str) -> None:
    client = get_valkey()
    if client is None:
        return
    try:
        if client.get(_valkey_key(name)) == owner:
            client.expire(_valkey_key(name), LOCK_TTL_SECONDS)
    except Exception:
        logger.debug("Valkey lock renewal for %s failed", name, exc_info=True)


@contextmanager
def job_lock(name: str) -> Iterator[bool]:
    """Hold the lock for ``name`` while the block runs. Yields False if another
    worker (or this process) holds it, and then the block should not do the work."""
    owner = uuid.uuid4().hex
    claimed = _claim(name, owner)
    stop = threading.Event()
    heartbeat: threading.Thread | None = None
    if claimed:
        heartbeat = threading.Thread(target=_beat, args=(stop, name, owner), daemon=True)
        heartbeat.start()
    try:
        yield claimed
    finally:
        if claimed:
            stop.set()
            if heartbeat is not None:
                heartbeat.join(timeout=5)
            _release(name, owner)


def _beat(stop: threading.Event, name: str, owner: str) -> None:
    while not stop.wait(HEARTBEAT_SECONDS):
        _renew(name, owner)


def _load_state(name: str) -> dict:
    fresh = {"failures": 0, "next_try": 0.0}
    client = get_valkey()
    if client is not None:
        try:
            raw = client.get(f"job-state:{name}")
            return json.loads(raw) if raw else fresh
        except (ValueError, TypeError):
            logger.warning("Ignoring unreadable backoff state for %s", name)
            return fresh
        except Exception:
            logger.debug("Valkey state read for %s failed", name, exc_info=True)
    with _local_lock:
        return dict(_local_state.get(name, fresh))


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

    with job_lock(name) as claimed:
        if not claimed:
            return "skipped-locked"
        try:
            fn()
        except Exception:
            failures = int(state.get("failures", 0)) + 1
            delay = backoff_seconds(failures)
            _save_state(name, {"failures": failures, "next_try": current + delay})
            logger.exception("Periodic job %s failed (failure %d); next try in %ds", name, failures, delay)
            return "failed"
        if state.get("failures") or state.get("next_try"):
            _save_state(name, {"failures": 0, "next_try": 0.0})
        return "ran"


def reset_for_tests() -> None:
    """Forget local locks and backoff state. Used by tests."""
    with _local_lock:
        _local_locks.clear()
        _local_state.clear()
