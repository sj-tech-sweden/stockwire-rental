import re
from pathlib import Path

import pytest
from sqlalchemy import delete

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.auth.security import create_access_token
from app.domain.settings.first_start import FIRST_START_KEY, GUIDE_STEPS
from app.domain.settings.models import AppSetting
from app.main import app

URL = "/api/v1/settings/first-start"
NOTHING_DONE = dict.fromkeys(GUIDE_STEPS)


def test_a_new_install_starts_the_guide_and_remembers_each_step(client, realtime_events):
    # The client fixture created the first admin through the setup page.
    assert client.get(URL).json() == {"steps": NOTHING_DONE, "hidden": False}

    client.put(f"{URL}/steps/company", json={"status": "done"})
    saved = client.put(f"{URL}/steps/email", json={"status": "skipped"})
    expected = {"steps": {**NOTHING_DONE, "company": "done", "email": "skipped"}, "hidden": False}
    assert saved.json() == expected
    assert client.get(URL).json() == expected
    assert ("settings.updated", {"entity": "first_start", "action": "update"}) in realtime_events

    # Going back later: a skipped step can be done, a done step stays done.
    client.put(f"{URL}/steps/email", json={"status": "done"})
    client.put(f"{URL}/steps/company", json={"status": "skipped"})
    assert client.get(URL).json()["steps"] == {**NOTHING_DONE, "company": "done", "email": "done"}

    assert client.put(URL, json={"hidden": True}).json()["hidden"] is True
    assert client.get(URL).json()["steps"]["company"] == "done"


def test_an_install_from_before_the_guide_is_left_alone(client, db_session):
    db_session.execute(delete(AppSetting).where(AppSetting.key == FIRST_START_KEY))
    db_session.commit()
    assert client.get(URL).json() == {"steps": NOTHING_DONE, "hidden": True}
    # Opening the guide by choice doesn't bring the reminder either.
    client.put(f"{URL}/steps/modules", json={"status": "done"})
    assert client.get(URL).json() == {"steps": {**NOTHING_DONE, "modules": "done"}, "hidden": True}


def test_unknown_steps_and_answers_are_refused(client):
    assert client.put(f"{URL}/steps/nothing", json={"status": "done"}).status_code == 422
    assert client.put(f"{URL}/steps/users", json={"status": "maybe"}).status_code == 422


def test_only_admins_see_the_guide(client, db_session):
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)
    user = User(email="manager@guide.test", password_hash="x", full_name="Manager", role="manager")
    db_session.add(user)
    db_session.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.email, user.role)}"}
    assert client.get(URL, headers=headers).status_code == 403
    assert client.put(URL, headers=headers, json={"hidden": True}).status_code == 403
    assert client.put(f"{URL}/steps/users", headers=headers, json={"status": "done"}).status_code == 403


def test_the_app_knows_the_same_steps():
    source = Path(__file__).parents[2] / "frontend" / "src" / "utils" / "first-start.js"
    if not source.exists():
        pytest.skip("the frontend is not checked out here")
    assert tuple(re.findall(r"key: '(\w+)'", source.read_text())) == GUIDE_STEPS


def _paths(tree, above=()):
    for node in tree:
        yield (*above, node["name"])
        yield from _paths(node["children"], (*above, node["name"]))


def test_only_the_chosen_categories_are_created(client):
    url = "/api/v1/inventory/categories"
    chosen = {"paths": [["Audio", "Cables", "XLR"], [" Audio ", "Speakers"], ["Tält"]]}
    assert client.post(f"{url}/prefill", json=chosen).status_code == 200
    # Again: what exists is kept, not doubled.
    client.post(f"{url}/prefill", json={"paths": [["audio", "speakers"]]})
    assert sorted(_paths(client.get(f"{url}/tree").json())) == [
        ("Audio",),
        ("Audio", "Cables"),
        ("Audio", "Cables", "XLR"),
        ("Audio", "Speakers"),
        ("Tält",),
    ]
    assert client.post(f"{url}/prefill", json={"paths": []}).status_code == 200
    assert len(client.get(url).json()) == 5
    for wrong in ([[]], [["Audio", " "]], [["x" * 121]]):
        assert client.post(f"{url}/prefill", json={"paths": wrong}).status_code == 422


def test_without_a_choice_the_suggestions_are_created(client):
    created = client.post("/api/v1/inventory/categories/prefill")
    assert created.status_code == 200
    assert len(created.json()) > 50
