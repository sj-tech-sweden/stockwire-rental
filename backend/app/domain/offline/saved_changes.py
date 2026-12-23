"""Save a change that was made offline only once.

The app keeps such a change until it gets an answer. When the connection drops after the server saved
it, the app can't know that and sends it again, with the same ``X-Change-Id``.

``recognise`` adds that id in the transaction of the request itself, so it is saved together with the
change or not at all. ``SavedChangeMiddleware`` adds the answer to it afterwards. The next request with
the same id gets that answer, and nothing is saved again. Without an answer, because the server was
stopped or failed after it had saved something, the app asks the user to check.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import delete, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.domain.offline.models import SavedChange

logger = logging.getLogger(__name__)

HEADER = "X-Change-Id"
# How long the first request may take before it is seen as stopped halfway.
STILL_RUNNING = timedelta(minutes=2)
# A device can be offline for long between two tries.
KEEP = timedelta(days=90)
# All that the app reads from the answer to a change it saved offline. The rest is not kept.
ANSWER_FIELDS = ("id", "kind", "message", "message_code", "message_params", "product_name")

MAYBE_SAVED = {
    "detail": "The server was interrupted while it saved this change. Check if it was saved.",
    "message_code": "maybe_saved",
}


class AlreadySaved(Exception):
    def __init__(self, status: int, answer: Any) -> None:
        super().__init__("This change was saved before")
        self.status = status
        self.answer = answer


async def already_saved_handler(_request: Request, exc: AlreadySaved) -> Response:
    if exc.status == 204:
        return Response(status_code=204)
    return JSONResponse(exc.answer, status_code=exc.status)


def recognise(request: Request, db: Session) -> None:
    """Called for every signed-in request, with the session that the request saves with."""
    change_id = request.headers.get(HEADER)
    if not change_id or request.method in ("GET", "HEAD"):
        return
    if getattr(request.state, "change_id", None) == change_id:
        return  # asked twice in one request
    if len(change_id) > 64:
        raise HTTPException(status_code=400, detail=f"{HEADER} is too long")
    insert = postgresql.insert if db.get_bind().dialect.name == "postgresql" else sqlite.insert
    # Waits for a request with the same id that is saving right now.
    added = db.scalar(
        insert(SavedChange)
        .values(change_id=change_id, created_at=datetime.now(UTC))
        .on_conflict_do_nothing()
        .returning(SavedChange.change_id)
    )
    if added is not None:
        request.state.change_id = change_id
        return
    saved = db.execute(
        select(SavedChange.status, SavedChange.answer, SavedChange.created_at).where(SavedChange.change_id == change_id)
    ).one_or_none()
    if saved is None or (saved.status is None and _age(saved.created_at) < STILL_RUNNING):
        raise HTTPException(status_code=425, detail="This change is being saved. Retry shortly.")
    if saved.status is None:
        # The server stopped halfway. Only a person can see whether the change itself was saved.
        raise AlreadySaved(409, MAYBE_SAVED)
    raise AlreadySaved(saved.status, saved.answer)


def _age(moment: datetime) -> timedelta:
    return datetime.now(UTC) - (moment if moment.tzinfo else moment.replace(tzinfo=UTC))


def _short(answer: Any) -> Any:
    if isinstance(answer, list):
        return [_short(item) for item in answer]
    if isinstance(answer, dict):
        return {key: answer[key] for key in ANSWER_FIELDS if key in answer}
    return None


def _finish(change_id: str, status: int, body: bytes) -> None:
    from app.db import session as db_session_module

    db = db_session_module.SessionLocal()  # looked up at call time so it can be rebound
    try:
        if status < 400:
            try:
                answer = _short(json.loads(body)) if body else None
            except ValueError:
                answer = None
            # Only a row that is there: without one, the request saved nothing.
            db.execute(
                update(SavedChange).where(SavedChange.change_id == change_id).values(status=status, answer=answer)
            )
        else:
            # Refused, though something was saved, such as a line in the log. It may be tried again.
            db.execute(delete(SavedChange).where(SavedChange.change_id == change_id))
        db.commit()
    except Exception:
        logger.exception("Could not save the answer to an offline change")
    finally:
        db.close()


class SavedChangeMiddleware:
    """Keep the answer to a change before it is sent, because the connection can drop from there on.

    After a server error the id stays, if the request had saved something by then: sending the change
    again would save that twice.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not any(name == HEADER.lower().encode() for name, _ in scope["headers"]):
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        messages: list[Message] = []
        body = bytearray()

        async def keeping_send(message: Message) -> None:
            messages.append(message)
            if message["type"] != "http.response.body":
                return
            body.extend(message.get("body", b""))
            if message.get("more_body"):
                return
            status = messages[0]["status"]
            if state.get("change_id") and status < 500:
                await run_in_threadpool(_finish, state["change_id"], status, bytes(body))
            for kept in messages:
                await send(kept)

        await self.app(scope, receive, keeping_send)


def forget_old_changes() -> None:
    """Scheduler job."""
    from app.db import session as db_session_module

    db = db_session_module.SessionLocal()
    try:
        db.execute(delete(SavedChange).where(SavedChange.created_at < datetime.now(UTC) - KEEP))
        db.commit()
    finally:
        db.close()
