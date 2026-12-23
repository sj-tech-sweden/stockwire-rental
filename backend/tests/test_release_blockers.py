"""Account security and the bugs found in the 1.0.0 readiness review."""

import importlib.util
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import jwt
import pytest
import sqlalchemy as sa
from slowapi import Limiter

from app import config
from app.assistant.mcp_oauth import create_auth_code
from app.assistant.mcp_oauth_models import McpAuthCode
from app.config import settings
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User, UserSession
from app.domain.auth.security import (
    MCP_SESSION,
    PASSWORD_RESET,
    create_access_token,
    create_single_purpose_token,
    hash_password,
    verify_password,
)
from app.domain.customers.models import Company, Person
from app.domain.inventory.models import Product, ProductSupplier
from app.domain.jobs.models import Job
from app.main import app

ADMIN = {"email": "admin@example.com", "password": "secret123"}


@pytest.fixture()
def real_auth(client):
    """The client, signed in as the real admin instead of the mocked one."""
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)
    return client


def _login(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _reset_token(user: User) -> str:
    return create_single_purpose_token(PASSWORD_RESET, user.id, user.password_hash, minutes=15)


def _admin(db_session) -> User:
    db_session.expire_all()
    return db_session.scalar(sa.select(User).where(User.email == ADMIN["email"]))


def test_stored_hash_is_not_accepted_as_password(client, db_session):
    stored = _admin(db_session).password_hash
    assert _login(client, ADMIN["email"], stored).status_code == 401
    assert _admin(db_session).password_hash == stored
    assert _login(client, **ADMIN).status_code == 200


def test_migration_hashes_plaintext_passwords(monkeypatch):
    path = next((Path(__file__).parents[1] / "alembic" / "versions").glob("*_0146_*.py"))
    spec = importlib.util.spec_from_file_location("migration_0146", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    hashed = hash_password("already-hashed")
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE users (id INTEGER, password_hash TEXT)"))
        for row in ((1, "change-me"), (2, hashed), (3, "")):
            conn.execute(
                sa.text("INSERT INTO users VALUES (:id, :pw)"), {"id": row[0], "pw": row[1]}
            )
        monkeypatch.setattr(migration.op, "get_bind", lambda: conn, raising=False)
        migration.upgrade()
        stored = dict(conn.execute(sa.text("SELECT id, password_hash FROM users")).all())
    assert verify_password("change-me", stored[1])
    assert stored[2] == hashed
    assert stored[3].startswith("$2") and not verify_password("", stored[3])


@pytest.mark.parametrize("password", ["", "short", "       "])
def test_new_passwords_need_eight_characters(client, password):
    created = client.post(
        "/api/v1/auth/users", json={"email": "new@example.com", "password": password}
    )
    assert created.status_code == 422


def test_editing_a_user_without_a_password_keeps_it(client):
    user = client.post(
        "/api/v1/auth/users", json={"email": "new@example.com", "password": "first-pass"}
    ).json()
    for extra in ({}, {"password": ""}):
        edited = client.put(
            f"/api/v1/auth/users/{user['id']}",
            json={"email": "new@example.com", "role": "manager", **extra},
        )
        assert edited.status_code == 200, edited.text
    assert _login(client, "new@example.com", "first-pass").status_code == 200


def test_reset_link_works_once_and_is_not_a_login(real_auth, db_session):
    user = _admin(db_session)
    token = _reset_token(user)
    assert (
        real_auth.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )

    def reset(password):
        return real_auth.post(
            "/api/v1/auth/reset-password", json={"token": token, "new_password": password}
        )

    assert reset("short").status_code == 422
    assert reset("brand-new-pass").status_code == 204
    assert reset("another-pass-1").status_code == 400
    assert _login(real_auth, ADMIN["email"], "brand-new-pass").status_code == 200


def test_access_token_cannot_reset_a_password(client):
    access = _login(client, **ADMIN).json()["access_token"]
    response = client.post(
        "/api/v1/auth/reset-password", json={"token": access, "new_password": "long-enough"}
    )
    assert response.status_code == 400


def test_password_reset_ends_sessions(real_auth, db_session):
    refresh = _login(real_auth, **ADMIN).json()["refresh_token"]
    user = _admin(db_session)
    token = _reset_token(user)
    real_auth.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "brand-new-pass"}
    )
    real_auth.cookies.clear()
    assert (
        real_auth.post("/api/v1/auth/refresh", headers={"X-Refresh-Token": refresh}).status_code
        == 401
    )


def test_changing_own_password_keeps_only_this_session(real_auth, db_session):
    here = _login(real_auth, **ADMIN).json()["refresh_token"]
    elsewhere = _login(real_auth, **ADMIN).json()["refresh_token"]
    real_auth.cookies.clear()
    changed = real_auth.put(
        "/api/v1/auth/me",
        json={"email": ADMIN["email"], "password": "brand-new-pass"},
        headers={"X-Refresh-Token": here},
    )
    assert changed.status_code == 200, changed.text
    assert db_session.scalar(sa.select(sa.func.count()).select_from(UserSession)) == 1
    assert (
        real_auth.post("/api/v1/auth/refresh", headers={"X-Refresh-Token": elsewhere}).status_code
        == 401
    )
    assert (
        real_auth.post("/api/v1/auth/refresh", headers={"X-Refresh-Token": here}).status_code == 200
    )


def test_last_admin_cannot_be_removed(client, one_admin, db_session):
    admin_id = _admin(db_session).id
    url = f"/api/v1/auth/users/{admin_id}"
    deleted = client.delete(url)
    assert deleted.status_code == 409
    assert client.put(url, json={"email": ADMIN["email"], "role": "viewer"}).status_code == 409
    assert (
        client.put(
            url, json={"email": ADMIN["email"], "role": "admin", "is_active": False}
        ).status_code
        == 409
    )
    assert (
        client.put(
            url, json={"email": ADMIN["email"], "role": "admin", "full_name": "Renamed"}
        ).status_code
        == 200
    )

    # An inactive admin is no replacement; an active one is.
    second = {
        "email": "second@example.com",
        "password": "second-pass",
        "role": "admin",
        "is_active": False,
    }
    second_id = client.post("/api/v1/auth/users", json=second).json()["id"]
    deleted = client.delete(url)
    assert deleted.status_code == 409
    client.put(
        f"/api/v1/auth/users/{second_id}", json={**second, "password": "", "is_active": True}
    )
    deleted = client.delete(url)
    assert deleted.status_code == 204


def test_mcp_login_is_rate_limited(client, monkeypatch):
    from app.assistant import mcp_oauth_router

    assert isinstance(mcp_oauth_router.limiter, Limiter)
    monkeypatch.setattr(mcp_oauth_router.limiter, "enabled", True)
    mcp_oauth_router.limiter.reset()
    try:
        codes = [
            client.post(
                "/oauth/login", data={"email": ADMIN["email"], "password": "wrong"}
            ).status_code
            for _ in range(7)
        ]
        assert codes[:5] == [200] * 5
        assert codes[5:] == [429, 429]
        assert client.get("/oauth/login").status_code == 200
    finally:
        mcp_oauth_router.limiter.reset()


@pytest.mark.parametrize("unset", ["", config._JWT_SECRET_PLACEHOLDER])
def test_public_default_jwt_key_is_never_used(monkeypatch, unset):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY_FILE", raising=False)
    monkeypatch.setattr(settings, "jwt_secret_key", unset)
    monkeypatch.setenv("APP_ENV", "development")
    config.validate_jwt_secret()
    assert len(settings.jwt_secret_key) > 60
    assert settings.jwt_secret_key != config._JWT_SECRET_PLACEHOLDER

    monkeypatch.setattr(settings, "jwt_secret_key", config._JWT_SECRET_PLACEHOLDER)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError):
        config.validate_jwt_secret()


def test_token_signed_with_the_public_key_is_refused(real_auth, db_session):
    forged = jwt.encode(
        {"sub": str(_admin(db_session).id)}, config._JWT_SECRET_PLACEHOLDER, algorithm="HS256"
    )
    assert (
        real_auth.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )


def test_supplier_info_and_company_delete(client, db_session):
    supplier = Company(name="Supplier AB", is_product_supplier=True)
    unused = Company(name="Unused AB")
    product = Product(sku="SUP-1", name="Speaker")
    db_session.add_all([supplier, unused, product])
    db_session.flush()
    db_session.add(ProductSupplier(product_id=product.id, supplier_id=supplier.id))
    db_session.commit()

    info = client.get(f"/api/v1/companies/{supplier.id}/info")
    assert info.status_code == 200, info.text
    assert "Speaker" in info.text
    deleted = client.delete(f"/api/v1/companies/{supplier.id}")
    assert deleted.status_code == 409
    deleted = client.delete(f"/api/v1/companies/{unused.id}")
    assert deleted.status_code == 204


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("draft", "quotation"),
        ("quotation", "quotation"),
        ("confirmed", "confirmed"),
        ("in_progress", "in_progress"),
    ],
)
def test_quote_only_moves_a_draft(client, db_session, before, after):
    job = Job(job_code=f"Q-{before}", status=before)
    db_session.add(job)
    db_session.commit()
    assert client.post(f"/api/v1/quotes/jobs/{job.id}/generate").status_code == 200
    db_session.refresh(job)
    assert job.status == after


def test_models_load_without_the_app():
    """The seed script and Alembic import only app.db.models, so it must name every model."""
    code = (
        "import app.db.models\n"
        "from sqlalchemy.orm import configure_mappers\n"
        "from app.db.base import Base\n"
        "configure_mappers()\n"
        "known = set(Base.metadata.tables)\n"
        "import app.main\n"
        "assert known == set(Base.metadata.tables), set(Base.metadata.tables) - known\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_demo_seed_creates_a_working_login(test_engine, client, db_session):
    from app.db.base import Base
    from app.db.seed import DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD, seed_demo_data

    with test_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(sa.delete(table))
    seed_demo_data()
    response = _login(client, DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD)
    assert response.status_code == 200, response.text
    assert response.json()["user"]["role"] == "admin"
    assert db_session.scalar(sa.select(sa.func.count()).select_from(Job)) == 1


def test_editing_a_user_keeps_first_and_last_name(client, db_session):
    admin = _admin(db_session)
    admin.first_name, admin.last_name, admin.full_name = "Anna", "Berg", "Anna Berg"
    db_session.commit()

    def edit(full_name):
        body = {"email": ADMIN["email"], "role": "admin", "full_name": full_name}
        user = client.put(f"/api/v1/auth/users/{admin.id}", json=body).json()
        return user["first_name"], user["last_name"], user["full_name"]

    assert edit("Anna Berg") == ("Anna", "Berg", "Anna Berg")
    assert edit("Anna af Berg") == ("Anna", "af Berg", "Anna af Berg")


def test_admin_changing_own_password_in_settings_stays_signed_in(real_auth, db_session):
    session = _login(real_auth, **ADMIN).json()
    real_auth.cookies.clear()
    headers = {
        "Authorization": f"Bearer {session['access_token']}",
        "X-Refresh-Token": session["refresh_token"],
    }
    body = {"email": ADMIN["email"], "role": "admin", "password": "brand-new-pass"}
    changed = real_auth.put(
        f"/api/v1/auth/users/{_admin(db_session).id}", json=body, headers=headers
    )
    assert changed.status_code == 200, changed.text
    kept = real_auth.post(
        "/api/v1/auth/refresh", headers={"X-Refresh-Token": session["refresh_token"]}
    )
    assert kept.status_code == 200


def _authorize(client, token):
    registered = client.post(
        "/oauth/register", json={"redirect_uris": ["http://localhost:9999/cb"]}
    ).json()
    client.cookies.clear()
    return client.get(
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": registered["client_id"],
            "redirect_uri": "http://localhost:9999/cb",
            "code_challenge": "x" * 43,
            "code_challenge_method": "S256",
        },
        headers={"Cookie": f"mcp_session={token}"},
        follow_redirects=False,
    )


def test_password_change_closes_the_mcp_sign_in(real_auth, db_session):
    user = _admin(db_session)
    session = create_single_purpose_token(MCP_SESSION, user.id, user.password_hash, minutes=15)
    # An ordinary access token is not a session for this flow.
    access = create_access_token(user.id, user.email, user.role)
    assert "Sign in" in _authorize(real_auth, access).text
    assert "Allow" in _authorize(real_auth, session).text
    create_auth_code(
        db_session,
        client_id="app",
        user_id=user.id,
        code_challenge="x",
        redirect_uri="http://localhost:9999/cb",
        scopes=["mcp"],
    )
    assert db_session.scalar(sa.select(sa.func.count()).select_from(McpAuthCode)) == 1

    reset = {"token": _reset_token(user), "new_password": "brand-new-pass"}
    assert real_auth.post("/api/v1/auth/reset-password", json=reset).status_code == 204
    assert db_session.scalar(sa.select(sa.func.count()).select_from(McpAuthCode)) == 0
    assert "Sign in" in _authorize(real_auth, session).text


def test_deleting_a_company_keeps_its_contacts(client, db_session):
    company = Company(name="Crew AB")
    db_session.add(company)
    db_session.flush()
    person = Person(first_name="Anna", last_name="Berg", company_id=company.id)
    db_session.add(person)
    db_session.commit()
    company_id, person_id = company.id, person.id
    deleted = client.delete(f"/api/v1/companies/{company_id}")
    assert deleted.status_code == 204
    db_session.expire_all()
    assert db_session.get(Company, company_id) is None
    assert db_session.get(Person, person_id).company_id is None


@pytest.mark.asyncio
async def test_new_quote_for_a_confirmed_job_reaches_twenty(client, db_session, monkeypatch):
    from app.domain.integrations import sync_engine
    from app.domain.integrations.links import remember_link

    job = Job(job_code="Q-TW", status="confirmed")
    db_session.add(job)
    db_session.flush()
    remember_link(db_session, "job", job, "twenty", "opp-1")
    db_session.commit()
    sent = []

    async def push(db, _client, synced, **_):
        sent.append(synced.id)
        synced.quote_synced_at = datetime.now(UTC).replace(
            tzinfo=None
        )  # SQLite returns naive times
        db.commit()
        return {"synced": True}

    monkeypatch.setattr(sync_engine, "sync_quote_to_twenty", push)
    await sync_engine.sync_quotes_to_twenty(db_session, None)
    assert sent == []
    assert client.post(f"/api/v1/quotes/jobs/{job.id}/generate").status_code == 200
    db_session.expire_all()
    await sync_engine.sync_quotes_to_twenty(db_session, None)
    db_session.expire_all()
    await sync_engine.sync_quotes_to_twenty(db_session, None)
    assert sent == [job.id]


@pytest.mark.parametrize(("role", "allowed"), [("viewer", False), ("manager", True)])
def test_history_edits_need_the_editor_role(real_auth, db_session, role, allowed):
    user = User(
        email=f"{role}@example.com",
        password_hash=hash_password("long-enough"),
        full_name=role,
        role=role,
        is_active=True,
    )
    job = Job(job_code="H-1", status="confirmed")
    db_session.add_all([user, job])
    db_session.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.email, role)}"}

    def post(path, body):
        return real_auth.post(f"/api/v1/history/{path}", json=body, headers=headers)

    edit = {"entity_type": "job", "entity_id": job.id, "patch": {"description": "changed"}}
    flushed = post("flush-pending", {"edits": [edit]})
    assert flushed.status_code == (200 if allowed else 403), flushed.text
    db_session.refresh(job)
    assert (job.description == "changed") is allowed
    if not allowed:
        for path in ("entries", "entries/1/undo", "entries/1/redo"):
            assert post(path, {}).status_code == 403

    # Quote settings are for admins only, also through this route.
    edit = {"entity_type": "quote_settings", "entity_id": 1, "patch": {"vat_rate": 0.5}}
    if allowed:
        assert "Admin role required" in post("flush-pending", {"edits": [edit]}).text
