"""Keep requests out while a restore replaces the database."""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Receive, Scope, Send

from app.domain.backups.folder import is_closed
from app.domain.backups.stale_work import begin_work

OPEN_PATHS = ("/api/v1/health", "/api/v1/backups/status", "/metrics")


class ClosedForRestoreMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] not in ("http", "websocket")
            or scope["path"].startswith(OPEN_PATHS)
            or scope.get("method") == "OPTIONS"
            or not is_closed()
        ):
            begin_work()
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1013})
            return
        body = json.dumps({"detail": "A backup is being restored. Try again in a few minutes.", "code": "restoring"})
        headers = [(b"content-type", b"application/json"), (b"retry-after", b"15")]
        await send({"type": "http.response.start", "status": 503, "headers": headers})
        await send({"type": "http.response.body", "body": body.encode()})
