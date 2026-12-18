from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

DATABASE_URL = settings.database_url

POOL_SIZE = 10
# Capacity (size + overflow) matches the 40 worker threads, so no thread can
# wait for a connection while all of them are held by requests that need a
# thread to finish.
MAX_OVERFLOW = 30
# API requests allowed to work at once (see app.db.request_limit). The rest of
# the pool is for what runs outside that limit: display websocket checks,
# background syncs and tasks, and the MCP handlers' own sessions.
MAX_CONCURRENT_DB_REQUESTS = 25

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=POOL_SIZE,
    max_overflow=MAX_OVERFLOW,
    pool_timeout=30,
    pool_recycle=1800,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Registers the hook that queues changes of synced records (see integrations/outbox.py).
from app.domain.integrations import outbox  # noqa: E402

outbox.register()
