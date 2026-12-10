"""Integration and email secrets are never returned to clients; Twenty writes are admin-only."""
import json

import pytest

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.settings.models import AppSetting
from app.main import app

EVENTORY = {
    "id": "ev1", "name": "Ev", "enabled": True, "api_url": "https://api.eventory.se",
    "api_key": "EV-SECRET-KEY", "username": "u", "password": "EV-SECRET-PW",
}
LLM = {"base_url": "https://llm.example/v1", "api_key": "LLM-SECRET-KEY", "model": "m"}
SMTP = {
    "host": "smtp.example", "port": 587, "username": "u", "password": "SMTP-SECRET-PW",
    "from_email": "a@example.com", "resend_api_key": "RESEND-SECRET",
}
SECRETS = ("EV-SECRET-KEY", "EV-SECRET-PW", "LLM-SECRET-KEY", "SMTP-SECRET-PW", "RESEND-SECRET")


def _as(role):
    user = User(id=990, email=f"{role}@example.com", password_hash="x", full_name=role, role=role,
                is_active=True, is_admin=role == "admin", auth_source="local")
    app.dependency_overrides[get_current_user] = lambda: user
    # conftest stubs require_admin to always pass; drop it so the real role check runs.
    app.dependency_overrides.pop(require_admin, None)


@pytest.fixture
def configured(client):
    assert client.put("/api/v1/settings/integrations", json={"eventory_instances": [EVENTORY], "llm": LLM}).status_code == 200
    assert client.put("/api/v1/settings/email-smtp", json=SMTP).status_code == 200
    return client


def _stored(db_session, key):
    db_session.expire_all()
    return json.loads(db_session.query(AppSetting).filter_by(key=key).one().value_json)


@pytest.mark.parametrize("role", ["viewer", "manager", "admin"])
def test_reads_never_include_secrets(configured, role):
    _as(role)
    integrations = configured.get("/api/v1/settings/integrations")
    smtp = configured.get("/api/v1/settings/email-smtp")

    assert integrations.status_code == 200 and smtp.status_code == 200
    for body in (integrations.text, smtp.text):
        assert not [s for s in SECRETS if s in body]
    ev = integrations.json()["eventory_instances"][0]
    assert ev["has_api_key"] is True and ev["has_password"] is True
    assert "api_key" not in ev and "password" not in ev
    assert integrations.json()["llm"]["has_api_key"] is True
    assert smtp.json()["has_password"] is True and smtp.json()["has_resend_api_key"] is True


def test_saving_with_blank_secrets_keeps_the_stored_ones(configured, db_session):
    resp = configured.put("/api/v1/settings/integrations", json={
        "eventory_instances": [{**EVENTORY, "api_key": "", "password": "", "name": "Renamed"}],
        "llm": {**LLM, "api_key": ""},
    })
    assert resp.status_code == 200, resp.text
    assert not [s for s in SECRETS if s in resp.text]

    stored = _stored(db_session, "integrations.plugins")
    assert stored["eventory_instances"][0]["name"] == "Renamed"
    assert stored["eventory_instances"][0]["api_key"] == "EV-SECRET-KEY"
    assert stored["eventory_instances"][0]["password"] == "EV-SECRET-PW"
    assert stored["llm"]["api_key"] == "LLM-SECRET-KEY"


def test_saving_a_new_secret_replaces_it(configured, db_session):
    configured.put("/api/v1/settings/integrations", json={
        "eventory_instances": [{**EVENTORY, "api_key": "NEW-KEY"}], "llm": {**LLM, "api_key": "NEW-LLM"},
    })
    stored = _stored(db_session, "integrations.plugins")
    assert stored["eventory_instances"][0]["api_key"] == "NEW-KEY"
    assert stored["llm"]["api_key"] == "NEW-LLM"


@pytest.mark.parametrize(("method", "path", "body"), [
    ("post", "/api/v1/integrations/twenty/config", {"base_url": "https://evil.example", "api_key": "x"}),
    ("put", "/api/v1/integrations/twenty/config", {"base_url": "https://evil.example"}),
    ("delete", "/api/v1/integrations/twenty/config", None),
    ("post", "/api/v1/integrations/twenty/test", None),
    ("post", "/api/v1/integrations/twenty/provision-schema", None),
    ("post", "/api/v1/integrations/twenty/sync", None),
])
@pytest.mark.parametrize("role", ["viewer", "manager"])
def test_twenty_writes_require_admin(client, role, method, path, body):
    _as(role)
    kwargs = {"json": body} if body is not None else {}
    assert getattr(client, method)(path, **kwargs).status_code == 403
