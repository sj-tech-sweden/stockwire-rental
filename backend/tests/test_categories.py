"""Editing inventory categories: names per language, renames, order and deleting."""

import uuid

import pytest

from app.domain.cases.settings import CASE_RULES_KEY, _upsert, get_case_rules
from app.domain.inventory.models import InventoryCategory, Product

URL = "/api/v1/inventory/categories"


@pytest.fixture
def make(client):
    def create(name, parent_id=None, sort_order=0):
        response = client.post(URL, json={"name": name, "parent_id": parent_id, "sort_order": sort_order})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    return create


def add_product(db_session, category_id, category):
    product = Product(sku=f"C-{uuid.uuid4().hex[:8]}", name="Thing", category_id=category_id, category=category)
    db_session.add(product)
    db_session.commit()
    return product


def test_the_names_per_language_come_with_the_categories(client, make):
    audio = make("Audio")
    speakers = make("Speakers", audio)
    response = client.post(f"{URL}/{speakers}/translations", json={"locale": "sv", "name": "PA"})
    assert response.status_code == 201

    flat = {row["id"]: row["translations"] for row in client.get(URL).json()}
    assert flat == {audio: {}, speakers: {"sv": "PA"}}
    tree = client.get(f"{URL}/tree").json()
    assert tree[0]["translations"] == {}
    assert tree[0]["children"][0]["translations"] == {"sv": "PA"}
    response = client.put(f"{URL}/{speakers}", json={"is_active": False})
    assert response.json()["translations"] == {"sv": "PA"}


def test_a_rename_reaches_the_products(client, make, db_session):
    speakers = make("Speakers")
    product = add_product(db_session, speakers, "Speakers")
    synced = add_product(db_session, speakers, "Name from a partner")
    elsewhere = add_product(db_session, make("Speakers old"), "Speakers")

    response = client.put(f"{URL}/{speakers}", json={"name": "PA"})
    assert response.status_code == 200
    db_session.expire_all()
    assert [product.category, synced.category, elsewhere.category] == ["PA", "Name from a partner", "Speakers"]


def test_moving_one_keeps_the_others_in_the_order_they_are_shown(client, make):
    # As seeded: every sibling has the same sort order, so they are shown by name.
    ids = {name: make(name) for name in ("Video", "Audio", "power", "Lighting")}
    response = client.post(f"{URL}/{ids['Video']}/move", json={"parent_id": None, "before_id": ids["Lighting"]})
    assert response.status_code == 200
    assert [row["name"] for row in client.get(f"{URL}/tree").json()] == ["Audio", "Video", "Lighting", "power"]
    assert [row["name"] for row in client.get(URL).json()] == ["Audio", "Video", "Lighting", "power"]


def test_a_category_can_be_deleted_with_the_ones_in_it(client, make, db_session):
    audio = make("Audio")
    cables = make("Cables", audio)
    xlr = make("XLR", cables)
    video = make("Video")

    response = client.delete(f"{URL}/{audio}")
    assert response.status_code == 409
    product = add_product(db_session, xlr, "XLR")
    refused = client.delete(f"{URL}/{audio}", params={"include_children": True})
    assert refused.status_code == 409
    assert db_session.query(InventoryCategory).count() == 4

    db_session.delete(product)
    db_session.commit()
    response = client.delete(f"{URL}/{audio}", params={"include_children": True})
    assert response.status_code == 204
    assert [row["id"] for row in client.get(URL).json()] == [video]


def test_a_rename_reaches_the_case_rules_and_tells_everyone(client, make, db_session, realtime_events):
    speakers = make("Speakers")
    cables = make("Cables")
    make("Cables", speakers)
    rule = {"matchType": "category", "caseProductId": 1, "reason": "", "enabled": True}
    _upsert(db_session, CASE_RULES_KEY, [
        {**rule, "id": "a", "value": "speakers"},
        {**rule, "id": "b", "value": "Cables"},
        {**rule, "id": "c", "value": "Speakers", "matchType": "tag"},
    ])
    db_session.commit()

    response = client.put(f"{URL}/{speakers}", json={"name": "PA"})
    assert response.status_code == 200
    response = client.put(f"{URL}/{cables}", json={"name": "Leads"})
    assert response.status_code == 200
    db_session.expire_all()
    rules = get_case_rules(db_session)
    # Another category is still called Cables, so that rule stays too.
    assert [item["value"] for item in rules] == ["PA", "Cables", "Leads", "Speakers"]
    assert len({item["id"] for item in rules}) == 4
    client.put(f"{URL}/{cables}", json={"is_active": False})
    assert [payload["action"] for _, payload in realtime_events if payload["entity"] == "category"][-3:] == ["rename", "rename", "update"]
