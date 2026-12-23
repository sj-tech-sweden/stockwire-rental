from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import asyncio

import anyio

from app.domain.realtime.hub import realtime_hub


def emit_realtime_event(
    topic: str,
    payload: dict[str, Any] | None = None,
    rooms: list[str] | None = None,
) -> None:
    event = {
        "topic": topic,
        "payload": payload or {},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if rooms:
        # Room-scoped events reach only sockets subscribed to one of these rooms.
        event["rooms"] = list(rooms)

    # Never wait for delivery. Endpoints call this while their database session
    # may still hold a connection; waiting on slow sockets here used to hold
    # those connections until the pool ran out.
    try:
        anyio.from_thread.run_sync(_schedule_broadcast, event)
        return
    except RuntimeError:
        pass

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # A background thread, such as the scheduler: hand it to the app's loop, if there is one.
        loop = realtime_hub.loop
        if loop is not None:
            try:
                loop.call_soon_threadsafe(_schedule_broadcast, event)
            except RuntimeError:
                pass  # the app is shutting down
        return

    _schedule_broadcast(event)


# Strong references so scheduled broadcasts are not garbage-collected mid-flight.
_pending_broadcasts: set[asyncio.Task] = set()


def _schedule_broadcast(event: dict[str, Any]) -> None:
    """Start a broadcast on the running event loop and return immediately."""
    task = asyncio.get_running_loop().create_task(realtime_hub.broadcast(event))
    _pending_broadcasts.add(task)
    task.add_done_callback(_pending_broadcasts.discard)
