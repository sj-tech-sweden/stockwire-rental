from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

from fastapi import WebSocket
from redis import asyncio as aioredis

from app.config import settings

logger = logging.getLogger(__name__)

REALTIME_CHANNEL = "stockwire:realtime"
INSTANCE_ID = uuid.uuid4().hex
SEND_TIMEOUT_SECONDS = 3.0


class RealtimeHub:
    """Broadcasts events to local sockets and fans them out over Valkey.

    ``broadcast`` is the single entry point used by ``emit_realtime_event``.
    It sends to the sockets attached to this worker, then publishes the same
    event to Valkey so other workers deliver it to their own sockets. The
    subscriber ignores events stamped with this worker's id to avoid echoing
    locally-originated events twice.
    """

    def __init__(self) -> None:
        self._connections: dict[WebSocket, set[str]] = {}
        self._lock = asyncio.Lock()
        self._redis: aioredis.Redis | None = None
        self._pubsub: Any = None
        self._listener_task: asyncio.Task | None = None
        # The app's event loop, for events sent from background threads.
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, websocket: WebSocket, rooms: set[str] | None = None) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[websocket] = set(rooms or ())

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.pop(websocket, None)

    async def subscribe(self, websocket: WebSocket, room: str) -> None:
        async with self._lock:
            if websocket in self._connections:
                self._connections[websocket].add(room)

    async def unsubscribe(self, websocket: WebSocket, room: str) -> None:
        async with self._lock:
            if websocket in self._connections:
                self._connections[websocket].discard(room)

    async def broadcast(self, event: dict[str, Any]) -> None:
        outgoing = dict(event)
        outgoing["_origin"] = INSTANCE_ID
        await self._broadcast_local(outgoing)
        await self._publish(outgoing)

    async def _broadcast_local(self, event: dict[str, Any]) -> None:
        rooms = set(event.get("rooms") or ())
        async with self._lock:
            if rooms:
                sockets = [ws for ws, subscribed in self._connections.items() if subscribed & rooms]
            else:
                sockets = list(self._connections)

        client_event = {key: value for key, value in event.items() if key != "_origin"}
        # Send to every socket at once, each with a time limit. A phone on bad
        # wifi can stall a send for minutes; sending one by one let that stall
        # every broadcast (and every request waiting on one).
        results = await asyncio.gather(*(self._send(ws, client_event) for ws in sockets))
        stale = [ws for ws in results if ws is not None]

        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.pop(ws, None)
            # The client reconnects on its own and refreshes after reconnecting.
            await asyncio.gather(*(self._close_quietly(ws) for ws in stale))

    async def _send(self, ws: WebSocket, event: dict[str, Any]) -> WebSocket | None:
        """Send one event; return the socket if it is dead or too slow to keep."""
        try:
            await asyncio.wait_for(ws.send_json(event), timeout=SEND_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001 - a dead or stuck socket must not stop the broadcast
            return ws
        return None

    async def _close_quietly(self, ws: WebSocket) -> None:
        try:
            await asyncio.wait_for(ws.close(code=1011), timeout=SEND_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001, S110 - the socket is already gone or stuck
            pass

    async def _publish(self, event: dict[str, Any]) -> None:
        if self._redis is None:
            return
        try:
            await self._redis.publish(REALTIME_CHANNEL, json.dumps(event, default=str))
        except Exception as exc:  # noqa: BLE001 - Valkey is an optimisation; local delivery worked
            logger.debug("Realtime publish failed: %s", exc)

    async def _connect(self) -> bool:
        try:
            client = aioredis.Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
            await client.ping()
            pubsub = client.pubsub()
            await pubsub.subscribe(REALTIME_CHANNEL)
        except Exception as exc:  # noqa: BLE001 - fall back to in-process delivery
            logger.debug("Realtime Valkey fan-out unavailable: %s", exc)
            return False
        self._redis = client
        self._pubsub = pubsub
        return True

    async def start_pubsub(self) -> None:
        self.loop = asyncio.get_running_loop()
        if self._listener_task is not None:
            return
        self._listener_task = asyncio.create_task(self._listen())

    async def _listen(self) -> None:
        while True:
            if self._pubsub is None and not await self._connect():
                await asyncio.sleep(2)
                continue
            try:
                async for message in self._pubsub.listen():
                    if message.get("type") != "message":
                        continue
                    try:
                        event = json.loads(message["data"])
                    except (TypeError, ValueError):
                        continue
                    if event.get("_origin") == INSTANCE_ID:
                        continue
                    event.pop("_origin", None)
                    await self._broadcast_local(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - local sockets remain usable
                logger.debug("Realtime Valkey listener stopped: %s", exc)
                await self._close_client()
                await asyncio.sleep(2)

    async def _close_client(self) -> None:
        if self._pubsub is not None:
            try:
                await self._pubsub.aclose()
            except Exception:  # noqa: BLE001, S110 - best-effort shutdown
                pass
            self._pubsub = None
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:  # noqa: BLE001, S110 - best-effort shutdown
                pass
            self._redis = None

    async def stop_pubsub(self) -> None:
        self.loop = None
        task = self._listener_task
        self._listener_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await self._close_client()


realtime_hub = RealtimeHub()
