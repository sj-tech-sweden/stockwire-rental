import os
import tempfile

# Force APP_ENV=test before any app.* imports so Settings() always reads the
# correct value, regardless of what the caller's environment has set.
os.environ["APP_ENV"] = "test"
os.environ["BACKUP_LOCAL_PATH"] = tempfile.mkdtemp(prefix="stockwire-test-backups-")

import sqlite3
from collections.abc import Generator
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, insert, inspect, update
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.auth.security import create_access_token, hash_password
from app.main import app

# Python 3.12 deprecated sqlite3's built-in datetime and date adapters. These are what they did
# (the same text format), so values written outside the ORM look as they always did.
sqlite3.register_adapter(datetime, lambda value: value.isoformat(" "))
sqlite3.register_adapter(date, lambda value: value.isoformat())


# The tests use SQLite in memory, which is fast and needs nothing. Set TEST_DATABASE_URL to run them
# on an empty PostgreSQL database instead, with the tables that the migrations make. CI does both.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")


def _postgres_engine(url: str):
    engine = create_engine(url)
    with engine.connect() as connection:
        if inspect(connection).get_table_names():
            pytest.exit("TEST_DATABASE_URL must point to an empty database", returncode=2)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    return engine


@pytest.fixture(scope="session")
def test_engine():
    if TEST_DATABASE_URL:
        engine = _postgres_engine(TEST_DATABASE_URL)
    else:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
    # Redirect the application's global session factory to the test database so
    # that background tasks, startup seeding, and the auto-sync scheduler query
    # the same (fully migrated) schema as the test suite, instead of the
    # production DATABASE_URL. The call sites import SessionLocal lazily, so
    # rebinding the module attribute here takes effect for them. (Note: `app`
    # is already bound to the FastAPI instance in this module, so reference the
    # session module explicitly to avoid the name clash.)
    from app.db import session as _session_module

    _session_module.SessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False
    )
    yield engine
    if not TEST_DATABASE_URL:
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session(test_engine) -> Generator[Session, None, None]:
    SessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(test_engine) -> Generator[TestClient, None, None]:
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    mock_admin_values = dict(
        id=999,
        email="testadmin@example.com",
        password_hash="irrelevant",
        full_name="Test Admin",
        role="admin",
        notification_channel="both",
        is_active=True,
        is_admin=True,
        auth_source="local",
        created_at=datetime.now(timezone.utc),
    )
    mock_admin = User(**mock_admin_values)

    with test_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(delete(table))

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: mock_admin
    app.dependency_overrides[require_admin] = lambda: mock_admin
    with TestClient(app) as test_client:
        setup = test_client.post(
            "/api/v1/auth/setup",
            json={
                "email": "admin@example.com",
                "password": "secret123",
                "full_name": "Admin User",
                "role": "admin",
                "is_active": True,
            },
        )
        assert setup.status_code == 201
        token = setup.json()["access_token"]
        test_client.headers.update({"Authorization": f"Bearer {token}"})
        # PostgreSQL only accepts changes by a user that exists. SQLite doesn't check.
        with test_engine.begin() as conn:
            conn.execute(insert(User).values(**mock_admin_values))
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def as_role(client, db_session):
    """Makes a request as a user with that role: ``as_role("viewer", "GET", "/jobs")``."""
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)

    def call(role, method, path, **kwargs):
        user = db_session.query(User).filter_by(email=f"{role}@example.com").first()
        if user is None:
            user = User(
                email=f"{role}@example.com",
                password_hash=hash_password("long-enough"),
                full_name=role,
                role=role,
                is_active=True,
                is_admin=role == "admin",
            )
            db_session.add(user)
            db_session.commit()
        token = create_access_token(user.id, user.email, role)
        return client.request(
            method, f"/api/v1{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs
        )

    return call


@pytest.fixture()
def one_admin(client, test_engine):
    """Only the user from the setup is stored as an admin, not the one that ``client`` acts as."""
    with test_engine.begin() as conn:
        conn.execute(
            update(User).where(User.email == "testadmin@example.com").values(role="viewer", is_admin=False)
        )


class FakeValkey:
    """In-memory stand-in for the subset of Valkey commands the warehouse code uses."""

    def __init__(self):
        self.values = {}
        self.hashes = {}

    def ping(self):
        return True

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return None
        self.values[key] = str(value)
        return True

    def get(self, key):
        return self.values.get(key)

    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)
            self.hashes.pop(key, None)

    def hset(self, key, field=None, value=None, mapping=None):
        bucket = self.hashes.setdefault(key, {})
        if mapping:
            bucket.update({k: str(v) for k, v in mapping.items()})
        if field is not None:
            bucket[field] = str(value)
        return 1

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def expire(self, key, seconds):
        return True


@pytest.fixture()
def valkey_fake():
    """An in-memory Valkey double shared by warehouse tests, installed for the test's duration."""
    from app.domain.warehouse.valkey import override_valkey

    fake = FakeValkey()
    override_valkey(fake)
    yield fake
    override_valkey(None)


@pytest.fixture()
def realtime_events(monkeypatch):
    """Every realtime event the app sends, as (topic, payload), whichever module sends it.

    Modules import ``emit_realtime_event`` by name, so it is replaced in each loaded
    ``app`` module that has it; a test doesn't need to know which module emits.
    """
    import sys

    events = []

    def capture(topic, payload=None, rooms=None):
        events.append((topic, payload))

    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "emit_realtime_event"):
            monkeypatch.setattr(module, "emit_realtime_event", capture)
    return events


@pytest.fixture(autouse=True)
def staff_notifications(monkeypatch):
    """Keep staff notifications off the thread pool: the tests share one SQLite connection.

    They are collected, not sent. ``send_all()`` sends them, waiting job changes included.
    """
    from app.domain.notifications import events


    class Timer:
        def __init__(self, _seconds, function, args):
            self.call = (function, args)
            self.cancelled = False

        def start(self):
            queued.append(self)

        def cancel(self):
            self.cancelled = True

    class Queue(list):
        def send_all(self):
            while self:
                item = self.pop(0)
                if not isinstance(item, Timer):
                    events._run(*item)
                elif not item.cancelled:
                    item.call[0](*item.call[1])

    queued = Queue()
    monkeypatch.setattr(events, "_submit", lambda *call: queued.append(call))
    monkeypatch.setattr(events, "Timer", Timer)
    monkeypatch.setattr(events, "_timers", {})
    monkeypatch.setattr(events, "_local_changes", {})
    return queued
