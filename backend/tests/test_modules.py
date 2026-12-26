import re
from pathlib import Path

import pytest

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.auth.security import create_access_token, hash_password
from app.domain.settings.routes.modules import MODULES
from app.main import app

URL = "/api/v1/settings/modules"


@pytest.fixture
def headers(client, db_session):
    # Sign in for real instead of as the test client's stand-in admin.
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)

    def make(role):
        user = User(
            email=f"{role}@modules.test",
            password_hash=hash_password("long-enough-password"),
            full_name=role,
            role=role,
            is_active=True,
        )
        db_session.add(user)
        db_session.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id, user.email, role)}"}

    return make


def test_all_modules_are_on_until_an_admin_turns_one_off(client, headers, realtime_events):
    admin, viewer = headers("admin"), headers("viewer")
    assert client.get(URL, headers=viewer).json() == {"disabled": []}

    # Each change is about one module, so it leaves the others as they are.
    for name in ("crew", "finance", "purchasing"):
        saved = client.put(f"{URL}/{name}", headers=admin, json={"enabled": False})
        assert saved.status_code == 200, saved.text
    saved = client.put(f"{URL}/finance", headers=admin, json={"enabled": True})
    assert saved.json() == {"disabled": ["purchasing", "crew"], "roles": {}, "users": {}}
    assert client.get(URL, headers=viewer).json() == {"disabled": ["purchasing", "crew"]}
    assert ("settings.updated", {"entity": "modules", "action": "update"}) in [
        (event[0], event[1]) for event in realtime_events
    ]

    # The data stays reachable: integrations may still use it.
    assert client.get("/api/v1/crew/members", headers=admin).status_code == 200


def test_only_admins_change_modules(client, headers):
    for role in ("manager", "warehouse", "viewer"):
        response = client.put(f"{URL}/crew", headers=headers(role), json={"enabled": False})
        assert response.status_code == 403
    assert client.get(URL, headers={"Authorization": ""}).status_code == 401


def test_the_most_specific_setting_counts(client, headers, db_session):
    admin, warehouse, viewer = headers("admin"), headers("warehouse"), headers("viewer")
    user_id = db_session.query(User).filter_by(role="warehouse").one().id

    def save(path, enabled):
        response = client.put(f"{URL}/{path}", headers=admin, json={"enabled": enabled})
        assert response.status_code == 200, response.text
        return response.json()

    def off(who):
        return client.get(URL, headers=who).json()["disabled"]

    save("crew", False)
    save("roles/warehouse/crew", True)
    save("roles/warehouse/finance", False)
    assert (off(warehouse), off(viewer), off(admin)) == (["finance"], ["crew"], ["crew"])

    save(f"users/{user_id}/crew", False)
    rules = save(f"users/{user_id}/finance", True)
    assert off(warehouse) == ["crew"]
    assert rules == client.get(f"{URL}/rules", headers=admin).json() == {
        "disabled": ["crew"],
        "roles": {"warehouse": {"crew": True, "finance": False}},
        "users": {str(user_id): {"crew": False, "finance": True}},
    }

    # Without an own setting, the role's counts again, and then the one for everyone.
    save(f"users/{user_id}/crew", None)
    save(f"users/{user_id}/finance", None)
    assert off(warehouse) == ["finance"]
    save("roles/warehouse/crew", None)
    assert save("roles/warehouse/finance", None) == {"disabled": ["crew"], "roles": {}, "users": {}}
    assert off(warehouse) == ["crew"]


def test_an_api_key_gets_the_setting_for_everyone(client, headers):
    admin = headers("admin")
    client.post("/api/v1/auth/api-keys", headers=admin, json={"name": "k", "is_admin": True, "raw_key": "a-long-enough-key"})
    client.put(f"{URL}/crew", headers=admin, json={"enabled": False})
    client.put(f"{URL}/roles/admin/finance", headers=admin, json={"enabled": False})
    assert client.get(URL, headers=admin).json() == {"disabled": ["crew", "finance"]}
    assert client.get(URL, headers={"Authorization": "", "X-API-Key": "a-long-enough-key"}).json() == {"disabled": ["crew"]}


def test_only_admins_see_and_change_the_rules(client, headers):
    manager = headers("manager")
    assert client.get(f"{URL}/rules", headers=manager).status_code == 403
    for target in ("roles/manager", "users/1"):
        assert client.put(f"{URL}/{target}/crew", headers=manager, json={"enabled": False}).status_code == 403


def test_unknown_roles_and_users_are_refused(client, headers):
    admin = headers("admin")
    assert client.put(f"{URL}/roles/boss/crew", headers=admin, json={"enabled": False}).status_code == 422
    assert client.put(f"{URL}/users/99999/crew", headers=admin, json={"enabled": False}).status_code == 404


def test_unknown_modules_are_refused(client, headers):
    response = client.put(f"{URL}/jobs", headers=headers("admin"), json={"enabled": False})
    assert response.status_code == 422


def test_the_app_knows_the_same_modules():
    source = Path(__file__).parents[2] / "frontend" / "src" / "utils" / "modules.js"
    if not source.exists():
        pytest.skip("the frontend is not checked out here")
    keys = re.findall(r"key: '(\w+)'", source.read_text(encoding="utf-8"))
    assert tuple(keys) == MODULES
