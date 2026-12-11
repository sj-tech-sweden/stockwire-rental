"""The API must not deadlock when more requests arrive than the database pool
has connections (QueuePool limit ... reached, seen in production)."""

import asyncio
import time
from typing import Annotated

import anyio
import httpx
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from app.db import session as db_session
from app.db.request_limit import DatabaseRequestLimitMiddleware
from app.main import app as real_app


def _app_shaped_like_ours(tmp_path, *, limit: int | None) -> FastAPI:
    # Sync get_db with yield, a sync auth dependency that queries, and a sync
    # endpoint: each request hops threads while holding its connection.
    engine = create_engine(
        f"sqlite:///{tmp_path / 'pool.db'}",
        poolclass=QueuePool,
        pool_size=3,
        max_overflow=0,
        pool_timeout=2,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(bind=engine)
    app = FastAPI()
    if limit is not None:
        app.add_middleware(DatabaseRequestLimitMiddleware, limit=limit)

    def get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    def current_user(db: Annotated[object, Depends(get_db)]):
        db.execute(text("select 1"))
        return 1

    @app.get("/api/v1/thing")
    def endpoint(_user: Annotated[int, Depends(current_user)], db: Annotated[object, Depends(get_db)]):
        time.sleep(0.02)
        db.execute(text("select 1"))
        return {"ok": True}

    return app


async def _burst(app: FastAPI, count: int) -> int:
    limiter = anyio.to_thread.current_default_thread_limiter()
    previous = limiter.total_tokens
    limiter.total_tokens = 6  # more threads than the pool's 3 connections, like production (40 vs 30)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
            results = await asyncio.gather(*[client.get("/api/v1/thing") for _ in range(count)], return_exceptions=True)
    finally:
        limiter.total_tokens = previous
    return sum(1 for r in results if not isinstance(r, Exception) and r.status_code == 200)


def test_a_burst_of_requests_queues_instead_of_exhausting_the_pool(tmp_path):
    assert asyncio.run(_burst(_app_shaped_like_ours(tmp_path, limit=2), 40)) == 40


def test_without_the_limit_the_same_burst_exhausts_the_pool(tmp_path):
    # Control: proves the setup above really reproduces the production failure.
    assert asyncio.run(_burst(_app_shaped_like_ours(tmp_path, limit=None), 40)) < 40


def test_the_pool_covers_the_threads_and_the_limit_leaves_room_for_the_rest():
    capacity = db_session.POOL_SIZE + db_session.MAX_OVERFLOW
    assert capacity >= 40  # anyio's default worker threads
    assert db_session.MAX_CONCURRENT_DB_REQUESTS <= capacity - 10
    assert db_session.engine.pool.size() == db_session.POOL_SIZE
    limits = [m for m in real_app.user_middleware if m.cls is DatabaseRequestLimitMiddleware]
    assert len(limits) == 1
    assert limits[0].kwargs["limit"] == db_session.MAX_CONCURRENT_DB_REQUESTS
    # Outermost: added last, after the metrics middleware.
    assert real_app.user_middleware[0].cls is DatabaseRequestLimitMiddleware


def test_websockets_health_and_mcp_are_not_queued():
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["path"])

    middleware = DatabaseRequestLimitMiddleware(inner, limit=1, acquire_timeout=0.05)

    async def run():
        semaphore = middleware._semaphore_for_loop()
        await semaphore.acquire()  # the only slot is taken: anything queued would get a 503
        for scope in (
            {"type": "websocket", "path": "/api/v1/realtime/ws"},
            {"type": "http", "path": "/api/v1/health/live"},
            {"type": "http", "path": "/mcp/"},
        ):
            await middleware(scope, None, None)

    asyncio.run(run())
    assert seen == ["/api/v1/realtime/ws", "/api/v1/health/live", "/mcp/"]


def test_the_slot_is_given_back_once_the_response_is_sent_not_after_background_work():
    finish_background = None

    async def endpoint_with_background_task(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})
        await finish_background.wait()  # e.g. a vendor import running after the response

    middleware = DatabaseRequestLimitMiddleware(endpoint_with_background_task, limit=1, acquire_timeout=1)

    async def run():
        nonlocal finish_background
        finish_background = asyncio.Event()
        sent = []

        async def send(message):
            sent.append(message)

        first = asyncio.create_task(middleware({"type": "http", "path": "/api/v1/x"}, None, send))
        await asyncio.sleep(0.05)
        semaphore = middleware._semaphore_for_loop()
        # The first request's background work is still running, yet its slot is free.
        await asyncio.wait_for(semaphore.acquire(), 0.5)
        semaphore.release()
        finish_background.set()
        await first

    asyncio.run(run())


def test_a_request_that_cannot_get_a_slot_in_time_gets_a_503_to_retry():
    async def never_called(scope, receive, send):
        raise AssertionError("must not run")

    middleware = DatabaseRequestLimitMiddleware(never_called, limit=1, acquire_timeout=0.05)
    sent = []

    async def send(message):
        sent.append(message)

    async def run():
        await middleware._semaphore_for_loop().acquire()
        await middleware({"type": "http", "path": "/api/v1/jobs"}, None, send)

    asyncio.run(run())
    assert sent[0]["status"] == 503
    assert (b"retry-after", b"2") in sent[0]["headers"]


def test_the_limit_works_across_event_loops():
    async def ok(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    middleware = DatabaseRequestLimitMiddleware(ok, limit=1)

    async def two_contending_requests():
        async def send(message):
            pass

        await asyncio.gather(*(middleware({"type": "http", "path": "/api/v1/x"}, None, send) for _ in range(2)))

    asyncio.run(two_contending_requests())
    asyncio.run(two_contending_requests())  # a new loop must not hit "bound to a different event loop"
