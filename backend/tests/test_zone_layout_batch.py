"""The layout editor's save: new locations and layout changes to existing ones in one go."""
from sqlalchemy import select

from app.domain.inventory.models import Zone

URL = "/api/v1/inventory/zones/layout/batch"


def _zone(db, code, **extra):
    zone = Zone(code=code, name=code, zone_type=extra.pop("zone_type", "warehouse"), **extra)
    db.add(zone)
    db.commit()
    return zone


def _new(temp_id, code, parent_ref=None, **extra):
    return {"temp_id": temp_id, "code": code, "name": code, "parent_ref": parent_ref, **extra}


def test_creates_a_rack_with_shelves_and_updates_an_existing_location(client, db_session):
    db = db_session
    room = _zone(db, "LB-ROOM", pos_x=0, pos_y=0, map_width=1000, map_depth=800)
    other = _zone(db, "LB-OTHER", pos_x=5, pos_y=5, map_width=50, map_depth=50)

    response = client.post(URL, json={
        "create": [
            _new(-2, "LB-SHELF-1", parent_ref=-1, zone_type="shelf", pos_x=100, pos_y=100, pos_z=40, map_width=120, map_depth=60, map_height=3),
            _new(-1, "LB-RACK", parent_ref=room.id, zone_type="rack", pos_x=100, pos_y=100, map_width=120, map_depth=60, map_height=200, rotation=90),
        ],
        "update": [{"id": other.id, "pos_x": 700}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    ids = {row["temp_id"]: row["id"] for row in body["created"]}
    assert set(ids) == {-1, -2}

    rack = db.get(Zone, ids[-1])
    shelf = db.get(Zone, ids[-2])
    db.refresh(other)
    assert rack.parent_id == room.id and rack.rotation == 90 and rack.map_height == 200
    assert shelf.parent_id == rack.id and shelf.pos_z == 40  # created after the rack it sits in, whatever the order sent
    assert other.pos_x == 700 and other.pos_y == 5
    assert {row["code"] for row in body["zones"]} == {"LB-RACK", "LB-SHELF-1", "LB-OTHER"}


def test_nothing_is_saved_when_a_code_is_taken_or_repeated(client, db_session):
    db = db_session
    room = _zone(db, "LB2-ROOM")
    _zone(db, "LB2-TAKEN")

    taken = client.post(URL, json={"create": [_new(-1, "LB2-NEW", room.id), _new(-2, "lb2-taken", room.id)], "update": [{"id": room.id, "pos_x": 9}]})
    assert taken.status_code == 409
    assert taken.json()["detail"]["conflicts"] == ["LB2-TAKEN"]

    repeated = client.post(URL, json={"create": [_new(-1, "LB2-A", room.id), _new(-2, "lb2-a", room.id)]})
    assert repeated.status_code == 409

    db.refresh(room)
    assert room.pos_x is None  # the update in the failed request did not happen either
    assert db.scalars(select(Zone).where(Zone.code.in_(["LB2-NEW", "LB2-A"]))).all() == []


def test_refuses_a_missing_parent_and_a_parent_that_is_not_in_the_request(client, db_session):
    room = _zone(db_session, "LB3-ROOM")
    result = client.post(URL, json={"create": [_new(-1, "LB3-A", 999999)]})
    assert result.status_code == 404
    result = client.post(URL, json={"create": [_new(-1, "LB3-B", -7)]})
    assert result.status_code == 422
    result = client.post(URL, json={"create": [_new(-1, "LB3-C", -2), _new(-2, "LB3-D", -1)]})
    assert result.status_code == 422
    result = client.post(URL, json={"create": [_new(1, "LB3-E", room.id)]})
    assert result.status_code == 422  # temp ids are negative
    result = client.post(URL, json={"create": [_new(-1, " ", room.id)]})
    assert result.status_code == 422



L_SHAPE = {"outline": [[0, 0], [600, 0], [600, 300], [300, 300], [300, 700], [0, 700]], "holes": [], "openings": []}


def test_a_room_can_have_an_outline_with_a_hole_that_can_be_changed_and_cleared(client, db_session):
    db = db_session
    shape = {**L_SHAPE, "holes": [[[50, 50], [150, 50], [150, 150], [50, 150]]]}
    made = client.post(URL, json={"create": [_new(-1, "SH-ROOM", zone_type="warehouse", pos_x=0, pos_y=0, map_width=600, map_depth=700, map_shape=shape)]})
    assert made.status_code == 200, made.text
    zone_id = made.json()["created"][0]["id"]
    assert made.json()["zones"][0]["map_shape"] == shape
    assert db.get(Zone, zone_id).map_shape == shape

    changed = client.post(URL, json={"update": [{"id": zone_id, "map_shape": L_SHAPE}]})
    assert changed.status_code == 200, changed.text
    db.expire_all()
    assert db.get(Zone, zone_id).map_shape == L_SHAPE

    cleared = client.put("/api/v1/inventory/zones/layout/bulk", json={"items": [{"id": zone_id, "map_shape": None}]})
    assert cleared.status_code == 200, cleared.text
    db.expire_all()
    assert db.get(Zone, zone_id).map_shape is None


def test_an_outline_with_too_few_points_or_odd_values_is_refused(client):
    for bad in ({"outline": [[0, 0], [10, 0]]}, {"outline": [[0, 0], [10, 0], [10]]}, {"outline": [[0, 0], [10, 0], [9_999_999, 5]]},
                {"outline": L_SHAPE["outline"], "holes": [[[1, 1], [2, 2]]]}):
        response = client.post(URL, json={"create": [_new(-1, "SH-BAD", map_shape=bad)]})
        assert response.status_code == 422, bad


def test_a_layout_save_that_names_a_missing_or_repeated_location_is_refused(client, db_session):
    room = _zone(db_session, "MISS-A")
    bulk = "/api/v1/inventory/zones/layout/bulk"
    missing = client.put(bulk, json={"items": [{"id": room.id, "pos_x": 5}, {"id": 987654, "pos_x": 6}]})
    assert missing.status_code == 404 and "987654" in missing.json()["detail"]
    db_session.expire_all()
    assert db_session.get(Zone, room.id).pos_x != 5  # nothing was half saved
    result = client.put(bulk, json={"items": [{"id": room.id, "pos_x": 5}, {"id": room.id, "pos_x": 6}]})
    assert result.status_code == 422
    result = client.post(URL, json={"update": [{"id": 987654, "pos_x": 1}]})
    assert result.status_code == 404
    result = client.post(URL, json={"update": [{"id": room.id, "pos_x": 1}, {"id": room.id, "pos_x": 2}]})
    assert result.status_code == 422
