"""Sorting locations: moving one keeps the others in the order they are shown."""

import pytest

URL = "/api/v1/inventory/zones"


@pytest.fixture
def make(client):
    def create(name, parent_id=None, sort_order=0):
        response = client.post(URL, json={"code": f"Z-{name}", "name": name, "parent_id": parent_id, "sort_order": sort_order})
        assert response.status_code == 200, response.text
        return response.json()["id"]

    return create


@pytest.fixture
def move(client):
    def run(zone_id, parent_id=None, before_id=None):
        response = client.post(f"{URL}/{zone_id}/move", json={"parent_id": parent_id, "before_id": before_id})
        assert response.status_code == 200, response.text

    return run


def shown(client):
    tree = client.get(f"{URL}/tree").json()
    in_order = {None: [row["name"] for row in tree]} | {row["name"]: [child["name"] for child in row["children"]] for row in tree}
    names = {row["id"]: row["name"] for row in client.get(URL).json()}
    flat = {}
    for row in client.get(URL).json():
        flat.setdefault(names.get(row["parent_id"]), []).append(row["name"])
    assert {key: value for key, value in in_order.items() if value} == flat
    return in_order


def test_a_location_goes_where_it_is_dropped(client, make, move):
    ids = {name: make(name, sort_order=index) for index, name in enumerate(("A", "B", "C"))}
    move(ids["C"], before_id=ids["A"])
    assert shown(client)[None] == ["C", "A", "B"]
    move(ids["C"])
    assert shown(client)[None] == ["A", "B", "C"]


def test_locations_with_the_same_sort_order_stay_as_they_are_shown(client, make, move):
    ids = {name: make(name) for name in ("Yard", "Attic", "office", "Hall")}
    move(ids["Yard"], before_id=ids["Hall"])
    assert shown(client)[None] == ["Attic", "Yard", "Hall", "office"]


def test_moving_to_another_location_sorts_both_places(client, make, move):
    first, second = make("First"), make("Second", sort_order=1)
    a, _, _ = (make(name, first, index) for index, name in enumerate(("a", "b", "c")))
    _, y = (make(name, second, index) for index, name in enumerate(("x", "y")))
    move(a, second, before_id=y)
    order = shown(client)
    assert order["First"] == ["b", "c"]
    assert order["Second"] == ["x", "a", "y"]
    assert [row["sort_order"] for row in client.get(URL).json() if row["parent_id"] == first] == [0, 1]
