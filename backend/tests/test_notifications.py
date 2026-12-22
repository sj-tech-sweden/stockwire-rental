import json
import socket
from types import SimpleNamespace

import pytest
import requests
from py_vapid import Vapid
from pywebpush import WebPushException
from sqlalchemy import delete

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.notifications import web_push
from app.main import app


def test_customer_and_job_notification_toggles_are_persisted(client):
    company = client.post(
        "/api/v1/companies",
        json={
            "name": "Notify Company",
            "email_notifications_enabled": False,
        },
    )
    assert company.status_code == 200
    assert company.json()["email_notifications_enabled"] is False

    job = client.post(
        "/api/v1/jobs",
        json={
            "job_code": "JOB-9001",
            "company_id": company.json()["id"],
            "email_notifications_enabled": False,
        },
    )
    assert job.status_code == 200
    assert job.json()["email_notifications_enabled"] is False


def test_profile_notification_channel_can_be_updated(client, db_session):
    # The route saves the user that the client fixture acts as, which is not loaded from the database.
    db_session.execute(delete(User).where(User.email == "testadmin@example.com"))
    db_session.commit()
    me_before = client.get("/api/v1/auth/me")
    assert me_before.status_code == 200
    assert me_before.json()["notification_channel"] == "both"

    updated = client.put(
        "/api/v1/auth/me",
        json={
            "email": me_before.json()["email"],
            "full_name": me_before.json()["full_name"],
            "notification_channel": "web_push",
            "password": "",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["notification_channel"] == "web_push"


def test_push_subscription_and_dispatch_logging(client):
    created_user = client.post(
        "/api/v1/auth/users",
        json={
            "email": "staff@example.com",
            "password": "test-pass-123",
            "full_name": "Staff User",
            "role": "manager",
            "notification_channel": "web_push",
            "is_active": True,
        },
    )
    assert created_user.status_code == 201
    user_id = created_user.json()["id"]

    subscription = client.post(
        "/api/v1/notifications/subscriptions",
        json={
            "endpoint": "https://example.com/push/1",
            "keys": {"p256dh": "p256dh-key", "auth": "auth-key"},
            "user_agent": "pytest",
        },
    )
    assert subscription.status_code == 201

    template = client.post(
        "/api/v1/notifications/templates",
        json={
            "template_key": "daily_digest",
            "subject_template": "Digest",
            "text_template": "Hello {{ name }}",
        },
    )
    assert template.status_code == 201

    response = client.post(
        "/api/v1/notifications/dispatch",
        json={
            "template_key": "daily_digest",
            "recipient_type": "staff",
            "recipient_id": user_id,
            "channel": "web_push",
            "context": {"name": "Ops"},
        },
    )
    assert response.status_code == 200
    assert response.json()["results"][0]["channel"] == "web_push"
    assert response.json()["results"][0]["status"] == "skipped_by_preference"

    logs = client.get("/api/v1/notifications/logs")
    assert logs.status_code == 200
    assert any(log["template_key"] == "daily_digest" for log in logs.json())


ENDPOINT = "https://push.example.com/device/1"


def _subscribe(client, endpoint=ENDPOINT):
    # Sign in as the stored admin: the stubbed one has no row that a message could go to.
    for dependency in (get_current_user, require_admin):
        app.dependency_overrides.pop(dependency, None)
    return client.post(
        "/api/v1/notifications/subscriptions",
        json={"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "a"}, "user_agent": "pytest"},
    )


def _capture_push(monkeypatch, error=None):
    sent = []

    def fake_webpush(**kwargs):
        sent.append(kwargs)
        if error:
            raise error

    monkeypatch.setattr(web_push, "webpush", fake_webpush)
    monkeypatch.setattr(web_push, "_validate_outbound_integration_url", lambda url, **_: url)
    return sent


def test_vapid_keys_are_made_once_and_match(client):
    first = client.get("/api/v1/notifications/vapid-public-key").json()["public_key"]
    assert client.get("/api/v1/notifications/vapid-public-key").json()["public_key"] == first
    keys = web_push.generate_vapid_keys()
    assert Vapid.from_string(keys["private_key"]).public_key.public_numbers()
    assert len(keys["public_key"]) == 87


def test_a_device_can_enable_notifications_again(client):
    assert _subscribe(client).status_code == 201
    assert _subscribe(client).status_code == 201
    assert len(client.get("/api/v1/notifications/subscriptions").json()) == 1


def test_push_endpoint_must_use_https(client):
    assert _subscribe(client, "http://valkey:6379/").status_code == 422


def _send_test(client):
    assert client.post("/api/v1/notifications/seed-defaults").status_code == 200
    assert client.post("/api/v1/notifications/test").status_code == 200
    return next(log for log in client.get("/api/v1/notifications/logs").json() if log["channel"] == "web_push")


def test_push_shows_the_subject_and_text(client, monkeypatch):
    sent = _capture_push(monkeypatch)
    _subscribe(client)
    assert _send_test(client)["status"] == "sent"
    message = json.loads(sent[0]["data"])
    assert message["title"] == "New job created: TEST-001"
    assert message["body"].startswith("Customer: Test Customer")
    assert sent[0]["ttl"] > 0


def test_a_dropped_device_is_removed(client, monkeypatch):
    _capture_push(monkeypatch, WebPushException("gone", response=SimpleNamespace(status_code=410, text="")))
    _subscribe(client)
    assert _send_test(client)["status"] == "failed"
    assert client.get("/api/v1/notifications/subscriptions").json() == []


def test_an_unreachable_push_service_keeps_the_device(client, monkeypatch):
    _capture_push(monkeypatch, requests.ConnectionError("down"))
    _subscribe(client)
    assert _send_test(client)["status"] == "failed"
    assert len(client.get("/api/v1/notifications/subscriptions").json()) == 1


def test_push_never_goes_to_an_internal_address(client, monkeypatch):
    sent = []
    monkeypatch.setattr(web_push, "webpush", lambda **kwargs: sent.append(kwargs))
    _subscribe(client, "https://127.0.0.1/x")
    assert _send_test(client)["status"] == "failed"
    assert sent == []


def test_the_connected_address_is_checked_again():
    server = socket.create_server(("127.0.0.1", 0))
    try:
        with pytest.raises(OSError, match="disallowed network address"):
            web_push.push_session().get(f"https://127.0.0.1:{server.getsockname()[1]}/", timeout=2)
    finally:
        server.close()


def test_long_messages_fit_in_a_push():
    text = web_push._shorten("å" * 5000, web_push.MAX_BODY_BYTES)
    assert text.endswith("å…")
    assert len(text.encode()) <= web_push.MAX_BODY_BYTES


def test_empty_push_keys_are_refused(client):
    response = client.post(
        "/api/v1/notifications/subscriptions", json={"endpoint": ENDPOINT, "keys": {"p256dh": "", "auth": "a"}}
    )
    assert response.status_code == 422
