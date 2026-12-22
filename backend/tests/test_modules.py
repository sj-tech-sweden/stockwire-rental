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
    assert saved.json() == {"disabled": ["purchasing", "crew"]}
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


def test_unknown_modules_are_refused(client, headers):
    response = client.put(f"{URL}/jobs", headers=headers("admin"), json={"enabled": False})
    assert response.status_code == 422


def test_the_app_knows_the_same_modules():
    source = Path(__file__).parents[2] / "frontend" / "src" / "utils" / "modules.js"
    if not source.exists():
        pytest.skip("the frontend is not checked out here")
    keys = re.findall(r"key: '(\w+)'", source.read_text(encoding="utf-8"))
    assert tuple(keys) == MODULES
