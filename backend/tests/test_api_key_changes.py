"""Another system can make changes with an API key. A key is not a user, so nothing may point to one.

SQLite doesn't check that, so these tests are most useful on PostgreSQL (see TEST_DATABASE_URL).
"""

import pytest

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.crew.models import CrewMember
from app.domain.customers.models import Person
from app.main import app


@pytest.fixture()
def key_client(client):
    created = client.post("/api/v1/auth/api-keys", json={"name": "Website", "raw_key": "k" * 40, "is_admin": True})
    assert created.status_code == 201, created.text
    app.dependency_overrides.pop(get_current_user)
    app.dependency_overrides.pop(require_admin)
    client.headers.pop("Authorization")
    client.headers["X-API-Key"] = "k" * 40
    return client


def _ok(response):
    assert response.status_code < 300, response.text
    return response.json() if response.content else None


def test_a_key_can_change_the_stable_api(key_client):
    api = "/api/v1"
    assert key_client.get(f"{api}/auth/me").status_code == 403

    for path, body in (
        ("companies", {"name": "Key Company"}),
        ("persons", {"first_name": "Key", "last_name": "Person"}),
        ("venues", {"name": "Key Venue"}),
        ("projects", {"name": "Key Project"}),
    ):
        row = _ok(key_client.post(f"{api}/{path}", json=body))
        _ok(key_client.put(f"{api}/{path}/{row['id']}", json={**body, "notes": "changed"}))
        _ok(key_client.delete(f"{api}/{path}/{row['id']}"))

    product = _ok(key_client.post(f"{api}/inventory/products", json={"sku": "KEY-1", "name": "Speaker", "category": "Sound"}))
    _ok(key_client.put(f"{api}/inventory/products/{product['id']}", json={"name": "Loudspeaker"}))
    zone = _ok(key_client.post(f"{api}/inventory/zones", json={"name": "Shelf", "code": "KEY-A"}))
    device = _ok(
        key_client.post(f"{api}/inventory/devices", json={"product_id": product["id"], "asset_tag": "KEY-DEV"})
    )
    _ok(key_client.put(f"{api}/inventory/devices/{device['id']}", json={"location_zone_id": zone["id"]}))

    job = _ok(key_client.post(f"{api}/jobs", json={"job_code": "KEY-JOB", "status": "confirmed"}))
    _ok(key_client.put(f"{api}/jobs/{job['id']}", json={"job_code": "KEY-JOB", "description": "changed"}))
    _ok(
        key_client.post(
            f"{api}/jobs/{job['id']}/requirements", json={"product_id": product["id"], "quantity_required": 1}
        )
    )

    scanned = _ok(
        key_client.post(
            f"{api}/inventory/scan/process", json={"scan_code": "KEY-DEV", "action": "job_out", "job_code": "KEY-JOB"}
        )
    )
    assert scanned["success"], scanned
    _ok(key_client.post(f"{api}/stocktakes", json={"name": "Count", "scope_zone_id": zone["id"]}))
    _ok(key_client.post(f"{api}/route-planner/routes", json={"name": "Tour", "start_date": "2026-12-24"}))
    unused = _ok(key_client.post(f"{api}/jobs", json={"job_code": "KEY-UNUSED"}))
    _ok(key_client.delete(f"{api}/jobs/{unused['id']}"))


def test_a_key_is_nobody(key_client, db_session):
    """Crew members without a login have no user id either. A key must not be taken for one of them."""
    db_session.add(CrewMember(person=Person(first_name="No", last_name="Login")))
    db_session.commit()
    api = "/api/v1"
    assert key_client.get(f"{api}/crew/users/me/skills").status_code == 403
    assert key_client.post(f"{api}/crew/users/me/skills", json={"skill_id": 1}).status_code == 403
    feed = key_client.get(f"{api}/calendar/my-feed")
    assert feed.status_code == 200 and feed.json() is None
    assert key_client.put(f"{api}/sites/me/default", json={"site_id": None}).status_code == 403
    preference = {"email_enabled": True, "web_push_enabled": True}
    assert key_client.put(f"{api}/notifications/my-preferences/job.created", json=preference).status_code == 403
