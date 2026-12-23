"""Admit only as many API requests at once as the database pool can serve.

Sync endpoints and dependencies run in the shared worker-thread pool (40
threads by default), and a request hops between threads several times while
holding its database connection (auth dependency, then the endpoint, then the
session teardown). With fewer connections than threads, requests waiting for a
connection can take every thread while the requests that hold connections wait
for a thread to finish and give them back: everything stalls until
``pool_timeout`` and then fails with "QueuePool limit ... reached".

Requests over the limit wait here, on the event loop, before they take a
thread or a connection, so admitted requests find a free connection. A slot is
given back as soon as the response has been sent: background tasks that run
after it (imports, syncs) open their own sessions and must not hold a slot for
minutes. A request that cannot get a slot in time gets a 503 to retry, rather
than running long after its client (or the proxy) has given up.
"""

from __future__ import annotations

import asyncio
import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Paths that never use the request's database session, or that hold a
# connection open for a long time while using their own short sessions.
EXEMPT_PREFIXES = ("/api/v1/health", "/api/v1/backups/download", "/api/v1/backups/status", "/metrics", "/mcp")

# Below common proxy timeouts (60s) and the pool's own 30s timeout.
ACQUIRE_TIMEOUT_SECONDS = 20.0


class DatabaseRequestLimitMiddleware:
    def __init__(self, app: ASGIApp, limit: int, acquire_timeout: float = ACQUIRE_TIMEOUT_SECONDS) -> None:
        self.app = app
        self.limit = max(1, int(limit))
        self.acquire_timeout = acquire_timeout
        self._loop: asyncio.AbstractEventLoop | None = None
        self._semaphore: asyncio.Semaphore | None = None

    def _semaphore_for_loop(self) -> asyncio.Semaphore:
        # A semaphore belongs to one event loop; tests (and some tools) drive
        # the app from more than one.
        loop = asyncio.get_running_loop()
        if self._semaphore is None or self._loop is not loop:
            self._loop = loop
            self._semaphore = asyncio.Semaphore(self.limit)
        return self._semaphore

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # WebSockets hold no request session while open; lifespan is not a request.
        if scope["type"] != "http" or str(scope.get("path", "")).startswith(EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return

        semaphore = self._semaphore_for_loop()
        try:
            await asyncio.wait_for(semaphore.acquire(), timeout=self.acquire_timeout)
        except TimeoutError:
            await _send_busy(send)
            return

        released = False

        def release() -> None:
            nonlocal released
            if not released:
                released = True
                semaphore.release()

        async def send_and_release(message: Message) -> None:
            await send(message)
            # The response is complete; whatever runs after it (background
            # tasks) does not need this request's slot.
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                release()

        try:
            await self.app(scope, receive, send_and_release)
        finally:
            release()


async def _send_busy(send: Send) -> None:
    body = json.dumps({"detail": "Server is busy, please retry"}).encode()
    await send({
        "type": "http.response.start",
        "status": 503,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"retry-after", b"2"),
        ],
    })
    await send({"type": "http.response.body", "body": body})
