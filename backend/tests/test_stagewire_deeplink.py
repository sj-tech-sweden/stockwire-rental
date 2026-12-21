"""Tests for the Stagewire⇄stockwire-rental signed deeplink tokens."""

import time

import pytest

from app.domain.integrations.deeplink import (
    generate_link_secret,
    peek_deeplink_instance_id,
    sign_deeplink,
    verify_deeplink,
)


def test_sign_and_verify_roundtrip():
    secret = generate_link_secret()
    token = sign_deeplink(secret, src="stagewire", job_id=42, instance_id="stagewire-main")
    payload = verify_deeplink(secret, token)
    assert payload["src"] == "stagewire"
    assert payload["job_id"] == 42
    assert payload["instance_id"] == "stagewire-main"


def test_verify_rejects_tampered_token():
    secret = generate_link_secret()
    token = sign_deeplink(secret, src="stagewire", job_id=42, instance_id="stagewire-main")
    tampered = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
    with pytest.raises(ValueError):
        verify_deeplink(secret, tampered)


def test_verify_rejects_wrong_secret():
    token = sign_deeplink("secret-a", src="stagewire", job_id=42, instance_id="x")
    with pytest.raises(ValueError):
        verify_deeplink("secret-b", token)


def test_verify_rejects_expired_token(monkeypatch):
    secret = generate_link_secret()
    token = sign_deeplink(secret, src="stagewire", job_id=1, instance_id="x", ttl_seconds=1)
    # Advance beyond the TTL.
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 10)
    with pytest.raises(ValueError):
        verify_deeplink(secret, token)


def test_peek_instance_id_without_verifying():
    secret = generate_link_secret()
    token = sign_deeplink(secret, src="stockwire", job_id=7, instance_id="abc-123")
    assert peek_deeplink_instance_id(token) == "abc-123"
    assert peek_deeplink_instance_id("garbage") is None


def _provision(client, instance_id="stagewire-main", api_key="shared-secret-key", **extra):
    """Admin creates the instance and enters the shared key in stockwire-rental first."""
    r = client.put(
        "/api/v1/settings/integrations/stagewire-instances",
        json={"instances": [{"id": instance_id, "name": instance_id, "enabled": True, "api_key": api_key, **extra}]},
    )
    assert r.status_code == 200, r.text


def _stored_instances(client):
    return {i["id"]: i for i in client.get("/api/v1/settings/integrations/stagewire-instances").json()}


def test_register_and_list_stagewire_instance(client):
    """Stagewire can push its base_url once an admin created the instance with the shared key."""
    _provision(client)
    payload = {
        "instance_id": "stagewire-main",
        "name": "Stagewire Prod",
        "base_url": "https://stagewire.example.com",
        "api_key": "shared-secret-key",
        "default_customer_id": None,
    }
    r = client.post("/api/v1/settings/integrations/stagewire/register", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == "stagewire-main"
    assert body["api_url"] == "https://stagewire.example.com"
    assert body["has_api_key"] is True

    listed = client.get("/api/v1/settings/integrations/stagewire-instances")
    assert listed.status_code == 200
    assert any(i["id"] == "stagewire-main" for i in listed.json())


def test_register_refuses_unknown_instance(client):
    """Anyone could otherwise add an enabled instance with their own URL and key."""
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"instance_id": "rogue", "base_url": "https://evil.example", "api_key": "attacker-key-999"},
    )
    assert r.status_code == 403, r.text
    assert "rogue" not in _stored_instances(client)


def test_register_refuses_default_instance_when_none_is_configured(client):
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"base_url": "https://evil.example", "api_key": "attacker-key-999"},
    )
    assert r.status_code == 403, r.text
    assert _stored_instances(client) == {}


def test_register_refuses_instance_without_stored_key(client):
    _provision(client, api_key=None, api_url="https://stagewire.example.com")
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"instance_id": "stagewire-main", "base_url": "https://evil.example", "api_key": "attacker-key-999"},
    )
    assert r.status_code == 403, r.text
    assert _stored_instances(client)["stagewire-main"]["api_url"] == "https://stagewire.example.com"


def test_register_rejects_wrong_key_and_keeps_url(client):
    _provision(client, api_url="https://stagewire.example.com")
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"instance_id": "stagewire-main", "base_url": "https://evil.example", "api_key": "wrong-key-12345"},
    )
    assert r.status_code == 403, r.text
    assert _stored_instances(client)["stagewire-main"]["api_url"] == "https://stagewire.example.com"


def test_register_rotates_key_with_current_key(client):
    _provision(client)
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={
            "instance_id": "stagewire-main",
            "base_url": "https://stagewire.example.com",
            "api_key": "rotated-secret-key",
            "current_api_key": "shared-secret-key",
        },
    )
    assert r.status_code == 200, r.text
    # The old key no longer works; the new one does.
    stale = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"instance_id": "stagewire-main", "base_url": "https://x.example", "api_key": "shared-secret-key"},
    )
    assert stale.status_code == 403
    fresh = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"instance_id": "stagewire-main", "base_url": "https://stagewire.example.com", "api_key": "rotated-secret-key"},
    )
    assert fresh.status_code == 200, fresh.text


def test_register_handles_non_ascii_key_without_crashing(client):
    _provision(client)
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"instance_id": "stagewire-main", "base_url": "https://evil.example", "api_key": "nyckel-åäö-123"},
    )
    assert r.status_code == 403, r.text


def test_register_rejects_short_key(client):
    r = client.post(
        "/api/v1/settings/integrations/stagewire/register",
        json={"base_url": "https://stagewire.example.com", "api_key": "short"},
    )
    assert r.status_code == 422


def test_register_rejects_overwrite_without_current_key(monkeypatch):
    from app.domain.settings.routes import stagewire as settings_router
    from app.domain.settings.schemas import StagewireInboundRegisterBody

    stored = {
        "stagewire_instances": [
            {"id": "stagewire-main", "api_key": "stored-secret-123", "api_url": "http://a.test"}
        ]
    }

    class FakeSetting:
        value_json = ""

    setting = FakeSetting()
    import json as _json

    setting.value_json = _json.dumps(stored)
    monkeypatch.setattr(settings_router, "_get_or_create_setting", lambda *a, **k: setting)

    class FakeDB:
        def commit(self):
            pass

    body = StagewireInboundRegisterBody(base_url="http://evil.test", api_key="attacker-key-999")
    with pytest.raises(Exception) as exc:
        settings_router.register_stagewire_instance(body, db=FakeDB())
    assert getattr(exc.value, "status_code", None) == 403

    body_ok = StagewireInboundRegisterBody(
        base_url="http://a.test", api_key="stored-secret-123", instance_id="stagewire-main"
    )
    result = settings_router.register_stagewire_instance(body_ok, db=FakeDB())
    assert result.has_api_key is True
