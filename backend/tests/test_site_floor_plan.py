"""The reference image to trace over in the 3D layout editor: one per site."""

import uuid

from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.inventory.models import Site
from app.domain.storage.models import AssetFile
from app.main import app


def _site(client):
    token = uuid.uuid4().hex[:6]
    response = client.post("/api/v1/sites", json={"code": f"S-{token}", "name": f"Site {token}"})
    assert response.status_code == 200, response.text
    return response.json()


def _upload(db_session, site_id, entity_type="site"):
    row = AssetFile(
        entity_type=entity_type,
        entity_id=site_id,
        category="floor_plan",
        original_filename="plan.png",
        stored_filename="plan.png",
        content_type="image/png",
        size_bytes=3,
        storage_key=f"test/{uuid.uuid4().hex}.png",
    )
    db_session.add(row)
    db_session.commit()
    return row.id


def test_a_site_starts_without_a_floor_plan(client):
    assert _site(client)["floor_plan"] is None


def test_setting_moving_and_removing_the_floor_plan(client, db_session):
    site = _site(client)
    first = _upload(db_session, site["id"])
    body = {"file_id": first, "x": 100, "y": -50, "width": 4200, "rotation": 90, "opacity": 0.4, "locked": True}
    response = client.put(f"/api/v1/sites/{site['id']}/floor-plan", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["floor_plan"] == body
    listed = next(s for s in client.get("/api/v1/sites").json() if s["id"] == site["id"])
    assert listed["floor_plan"]["width"] == 4200

    # Moving keeps the image; swapping to a new image retires the old file.
    moved = client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={**body, "x": 0}).json()
    assert moved["floor_plan"]["x"] == 0
    second = _upload(db_session, site["id"])
    result = client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={**body, "file_id": second})
    assert result.status_code == 200
    db_session.expire_all()
    assert db_session.get(AssetFile, first).is_deleted is True
    assert db_session.get(AssetFile, second).is_deleted is False

    removed = client.put(f"/api/v1/sites/{site['id']}/floor-plan", content="null", headers={"Content-Type": "application/json"})
    assert removed.status_code == 200, removed.text
    assert removed.json()["floor_plan"] is None
    db_session.expire_all()
    assert db_session.get(Site, site["id"]).floor_plan is None
    assert db_session.get(AssetFile, second).is_deleted is True


def test_the_image_has_to_be_uploaded_for_that_site(client, db_session):
    site, other = _site(client), _site(client)
    foreign = _upload(db_session, other["id"])
    wrong_type = _upload(db_session, site["id"], entity_type="product")
    for file_id in (foreign, wrong_type, 999999):
        response = client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={"file_id": file_id})
        assert response.status_code == 400
    result = client.put("/api/v1/sites/999999/floor-plan", json={"file_id": 1})
    assert result.status_code == 404


def test_scale_and_opacity_are_validated(client, db_session):
    site = _site(client)
    file_id = _upload(db_session, site["id"])
    for bad in ({"width": 0}, {"width": -5}, {"opacity": 0}, {"opacity": 2}):
        result = client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={"file_id": file_id, **bad})
        assert result.status_code == 422


def test_a_viewer_cannot_change_the_floor_plan(client, db_session):
    site = _site(client)
    file_id = _upload(db_session, site["id"])
    viewer = User(id=998, email="v@example.com", password_hash="x", full_name="V", role="viewer", is_active=True, is_admin=False, auth_source="local")
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: viewer
    try:
        response = client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={"file_id": file_id})
        assert response.status_code == 403
    finally:
        app.dependency_overrides[get_current_user] = previous
    assert require_editor  # the guard under test


def test_a_picture_can_only_be_uploaded_for_a_site_that_exists(client):
    files = {"file": ("plan.png", b"\x89PNG\r\n", "image/png")}
    response = client.post("/api/v1/storage/files", files=files, data={"entity_type": "site", "entity_id": "999999", "category": "floor_plan"})
    assert response.status_code == 404


def test_deleting_a_site_removes_its_pictures(client, db_session):
    first = _site(client)  # the first site is the default and cannot be deleted
    site = _site(client)
    file_id = _upload(db_session, site["id"])
    assert first["id"] != site["id"]
    deleted = client.delete(f"/api/v1/sites/{site['id']}")
    assert deleted.status_code == 204
    db_session.expire_all()
    assert db_session.get(AssetFile, file_id).is_deleted is True


def _warehouse(client, site_id, **extra):
    code = f"W-{uuid.uuid4().hex[:6]}"
    response = client.post("/api/v1/inventory/zones", json={"code": code, "name": code, "zone_type": "warehouse", "site_id": site_id, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_warehouse_has_a_floor_plan_of_its_own(client, db_session):
    _site(client)  # the first site is the default and cannot be deleted
    site = _site(client)
    zone = _warehouse(client, site["id"])
    first, second = _upload(db_session, site["id"]), _upload(db_session, site["id"])
    url = f"/api/v1/inventory/zones/{zone['id']}/floor-plan"
    saved = client.put(url, json={"file_id": first, "x": 5})
    assert saved.status_code == 200, saved.text
    assert saved.json()["floor_plan"]["x"] == 5
    listed = next(z for z in client.get("/api/v1/inventory/zones").json() if z["id"] == zone["id"])
    assert listed["floor_plan"]["file_id"] == first
    assert next(s for s in client.get("/api/v1/sites").json() if s["id"] == site["id"])["floor_plan"] is None

    assert client.put(url, json={"file_id": second}).status_code == 200
    db_session.expire_all()
    assert db_session.get(AssetFile, first).is_deleted is True

    # Moved to another site it keeps its image, which can still be adjusted there.
    other = _site(client)
    assert client.put(f"/api/v1/inventory/zones/{zone['id']}", json={"site_id": other["id"]}).status_code == 200
    assert client.put(url, json={"file_id": second, "x": 9}).json()["floor_plan"]["x"] == 9
    # Also when the site it came from goes.
    deleted = client.delete(f"/api/v1/sites/{site['id']}")
    assert deleted.status_code == 204
    db_session.expire_all()
    assert db_session.get(AssetFile, second).is_deleted is False
    assert db_session.get(AssetFile, second).entity_id == other["id"]

    # The other address there keeps the site from being empty, so nothing is left to use the image.
    _warehouse(client, other["id"], address_line1="Storgatan 1")
    client.put(f"/api/v1/inventory/zones/{zone['id']}", json={"address_line1": "Hamnvägen 5"})
    deleted = client.post("/api/v1/inventory/locations/bulk-delete", json={"ids": [zone["id"]]})
    assert deleted.json()["deleted"] == 1, deleted.text
    db_session.expire_all()
    assert db_session.get(AssetFile, second).is_deleted is True


def test_a_floor_plan_on_a_location_is_checked(client, db_session):
    site, other = _site(client), _site(client)
    zone = _warehouse(client, site["id"])
    rack = client.post("/api/v1/inventory/zones", json={"code": f"R-{uuid.uuid4().hex[:6]}", "name": "R", "parent_id": zone["id"]}).json()
    own, foreign = _upload(db_session, site["id"]), _upload(db_session, other["id"])
    assert client.put(f"/api/v1/inventory/zones/{zone['id']}/floor-plan", json={"file_id": foreign}).status_code == 400
    assert client.put(f"/api/v1/inventory/zones/{rack['id']}/floor-plan", json={"file_id": own}).status_code == 400
    assert client.put("/api/v1/inventory/zones/999999/floor-plan", json={"file_id": own}).status_code == 404


def test_a_floor_has_a_reference_image_of_its_own(client, db_session):
    site = _site(client)
    zone = _warehouse(client, site["id"])
    code = f"F-{uuid.uuid4().hex[:6]}"
    floor = client.post("/api/v1/inventory/zones", json={"code": code, "name": code, "zone_type": "floor", "parent_id": zone["id"], "pos_z": 300}).json()
    own = _upload(db_session, site["id"])
    saved = client.put(f"/api/v1/inventory/zones/{floor['id']}/floor-plan", json={"file_id": own})
    assert saved.status_code == 200, saved.text
    assert saved.json()["floor_plan"]["file_id"] == own


def test_a_room_drawn_on_a_map_is_saved_with_the_address_of_that_map(client):
    code = f"D-{uuid.uuid4().hex[:6]}"
    item = {"temp_id": -1, "code": code, "name": code, "zone_type": "warehouse", "address_line1": "Storgatan 1", "postal_code": "111 47", "city": "Stockholm", "latitude": 59.3, "longitude": 18.1}
    response = client.post("/api/v1/inventory/zones/layout/batch", json={"create": [item]})
    assert response.status_code == 200, response.text
    zone = response.json()["zones"][0]
    assert (zone["address_line1"], zone["city"], zone["latitude"]) == ("Storgatan 1", "Stockholm", 59.3)


def _plans(client, site_id):
    """The image on the site and on each of its locations."""
    site = next(s for s in client.get("/api/v1/sites").json() if s["id"] == site_id)
    zones = {z["id"]: z["floor_plan"]["file_id"] for z in client.get("/api/v1/inventory/zones").json() if z["floor_plan"] and z["effective_site_id"] == site_id}
    return (site["floor_plan"] or {}).get("file_id"), zones


def _delete(client, *ids):
    response = client.post("/api/v1/inventory/locations/bulk-delete", json={"ids": list(ids)})
    assert response.json()["deleted"] == len(ids), response.text


def test_the_image_of_the_site_does_not_go_to_another_address(client, db_session):
    site = _site(client)
    first = _warehouse(client, site["id"], address_line1="Storgatan 1", city="Stockholm")
    same = _warehouse(client, site["id"], address_line1="storgatan  1", city="Stockholm")
    _warehouse(client, site["id"], address_line1="Hamnvägen 5", city="Stockholm")
    file_id = _upload(db_session, site["id"])
    url = f"/api/v1/sites/{site['id']}/floor-plan"
    client.put(url, json={"file_id": file_id})

    # The oldest location goes: the image stays at its address, and goes with the last location there.
    _delete(client, first["id"])
    assert _plans(client, site["id"]) == (None, {same["id"]: file_id})
    # A change from someone who still had it on the site reaches it.
    late = client.put(url, json={"file_id": file_id, "x": 7})
    assert late.status_code == 200, late.text
    assert _plans(client, site["id"]) == (None, {same["id"]: file_id})
    _delete(client, same["id"])
    assert _plans(client, site["id"]) == (None, {})
    db_session.expire_all()
    assert db_session.get(AssetFile, file_id).is_deleted is True


def test_an_image_stays_with_the_site_when_its_last_location_goes(client, db_session):
    site = _site(client)
    rooms = [_warehouse(client, site["id"]) for _ in range(2)]
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={"file_id": file_id})
    _delete(client, *[room["id"] for room in rooms])
    assert _plans(client, site["id"]) == (file_id, {})


def test_an_image_stays_on_the_map_when_its_location_leaves(client, db_session):
    site, other = _site(client), _site(client)
    first, second = (_warehouse(client, site["id"], address_line1="Storgatan 1") for _ in range(2))
    _warehouse(client, site["id"], address_line1="Hamnvägen 5")
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{first['id']}/floor-plan", json={"file_id": file_id})
    # Another address, or another site.
    client.put(f"/api/v1/inventory/zones/{first['id']}", json={"address_line1": "Nygatan 3"})
    assert _plans(client, site["id"]) == (None, {second["id"]: file_id})
    client.put(f"/api/v1/inventory/zones/{first['id']}", json={"address_line1": "Storgatan 1"})
    client.put(f"/api/v1/inventory/zones/{second['id']}", json={"site_id": other["id"]})
    assert _plans(client, site["id"]) == (None, {first["id"]: file_id})
    # Put inside another location.
    third = _warehouse(client, site["id"], address_line1="Storgatan 1")
    client.post(f"/api/v1/inventory/zones/{first['id']}/move", json={"parent_id": third["id"]})
    assert _plans(client, site["id"]) == (None, {third["id"]: file_id})


def test_filling_in_addresses_keeps_the_image_on_its_location(client, db_session):
    site = _site(client)
    first, second = _warehouse(client, site["id"]), _warehouse(client, site["id"])
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/sites/{site['id']}/floor-plan", json={"file_id": file_id})
    client.put(f"/api/v1/inventory/zones/{second['id']}", json={"address_line1": "Hamnvägen 5"})
    client.put("/api/v1/inventory/zones/bulk", json={"ids": [first["id"]], "address_line1": "Storgatan 1"})
    client.put(f"/api/v1/inventory/zones/{first['id']}", json={"address_line1": "Storgatan 1"})
    assert _plans(client, site["id"]) == (None, {first["id"]: file_id})


def test_a_late_change_reaches_the_image_where_it_is_now(client, db_session):
    site = _site(client)
    first, second = (_warehouse(client, site["id"], address_line1="Storgatan 5 Ö") for _ in range(2))
    _warehouse(client, site["id"], address_line1="Hamnvägen 5")
    old, new = _upload(db_session, site["id"]), _upload(db_session, site["id"])
    url = f"/api/v1/sites/{site['id']}/floor-plan"
    client.put(url, json={"file_id": old})
    client.put(f"/api/v1/inventory/zones/{first['id']}", json={"address_line1": "Nygatan 3"})
    assert _plans(client, site["id"]) == (None, {second["id"]: old})
    # Sent for the location that had it: it is not put on two of them.
    client.put(f"/api/v1/inventory/zones/{first['id']}/floor-plan", json={"file_id": old, "x": 4})
    assert _plans(client, site["id"]) == (None, {second["id"]: old})
    # Sent for the site, when its oldest location has the image.
    client.put(f"/api/v1/inventory/zones/{first['id']}", json={"address_line1": "storgatan 5ö"})
    client.put(url, json={"file_id": new})
    assert _plans(client, site["id"]) == (None, {second["id"]: new})
    null = {"content": "null", "headers": {"Content-Type": "application/json"}}
    client.put(url, params={"file_id": new}, **null)
    assert _plans(client, site["id"]) == (None, {})


def test_moving_some_of_the_locations_leaves_the_image_with_the_rest(client, db_session):
    site, other = _site(client), _site(client)
    first, second, third = (_warehouse(client, site["id"], address_line1="Storgatan 1") for _ in range(3))
    _warehouse(client, site["id"], address_line1="Hamnvägen 5")
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{first['id']}/floor-plan", json={"file_id": file_id})
    ids = [first["id"], second["id"]]
    parent = _warehouse(client, other["id"])
    client.put("/api/v1/inventory/zones/bulk", json={"ids": ids, "parent_id": parent["id"]})
    assert _plans(client, site["id"]) == (None, {third["id"]: file_id})


def test_an_image_left_on_another_site_survives_the_site_it_was_uploaded_for(client, db_session):
    _site(client)
    site, other = _site(client), _site(client)
    zone = _warehouse(client, site["id"])
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{zone['id']}/floor-plan", json={"file_id": file_id})
    client.put(f"/api/v1/inventory/zones/{zone['id']}", json={"site_id": other["id"]})
    _delete(client, zone["id"])
    assert _plans(client, other["id"]) == (file_id, {})
    deleted = client.delete(f"/api/v1/sites/{site['id']}")
    assert deleted.status_code == 204
    db_session.expire_all()
    assert db_session.get(AssetFile, file_id).is_deleted is False


def test_a_late_removal_reaches_the_location_that_took_the_image_over(client, db_session):
    site = _site(client)
    first, second = (_warehouse(client, site["id"], address_line1="Storgatan 1") for _ in range(2))
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{second['id']}/floor-plan", json={"file_id": file_id})
    url = f"/api/v1/inventory/zones/{first['id']}/floor-plan"
    null = {"content": "null", "headers": {"Content-Type": "application/json"}}
    # The removal of an image that is gone already leaves the other one alone.
    client.put(url, params={"file_id": file_id + 1000}, **null)
    client.put(url, **null)
    assert _plans(client, site["id"]) == (None, {second["id"]: file_id})
    removed = client.put(url, params={"file_id": file_id}, **null)
    assert removed.json()["id"] == first["id"]
    assert _plans(client, site["id"]) == (None, {})


def test_the_image_of_a_floor_stays_while_a_part_of_it_does(client, db_session):
    site = _site(client)
    building = _warehouse(client, site["id"])

    def floor(pos_z):
        code = f"F-{uuid.uuid4().hex[:6]}"
        return client.post("/api/v1/inventory/zones", json={"code": code, "name": code, "zone_type": "floor", "parent_id": building["id"], "pos_z": pos_z}).json()

    # 340 belongs with 300, although it is as near to 380.
    above, left, right = floor(380), floor(340), floor(300)
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{left['id']}/floor-plan", json={"file_id": file_id})
    _delete(client, left["id"])
    assert _plans(client, site["id"]) == (None, {right["id"]: file_id})
    _delete(client, right["id"])
    assert _plans(client, site["id"]) == (None, {})
    assert above["id"]


def test_the_image_of_a_floor_stays_when_the_part_that_holds_it_leaves(client, db_session):
    site = _site(client)
    building = _warehouse(client, site["id"])

    def floor():
        code = f"F-{uuid.uuid4().hex[:6]}"
        return client.post("/api/v1/inventory/zones", json={"code": code, "name": code, "zone_type": "floor", "parent_id": building["id"], "pos_z": 300}).json()

    left, right = floor(), floor()
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{left['id']}/floor-plan", json={"file_id": file_id})
    zones = "/api/v1/inventory/zones"
    on_left, on_right = (None, {left["id"]: file_id}), (None, {right["id"]: file_id})

    # Both raised together, or only made larger: nothing changes.
    client.put(f"{zones}/layout/bulk", json={"items": [{"id": left["id"], "pos_z": 350}, {"id": right["id"], "pos_z": 350}]})
    client.put(f"{zones}/{left['id']}/layout", json={"map_width": 900})
    assert _plans(client, site["id"]) == on_left
    # The other one a little too, in the same save.
    client.put(f"{zones}/layout/bulk", json={"items": [{"id": left["id"], "pos_z": 900}, {"id": right["id"], "pos_z": 360}]})
    assert _plans(client, site["id"]) == on_right
    client.put(f"{zones}/layout/bulk", json={"items": [{"id": right["id"], "pos_z": 900}, {"id": left["id"], "pos_z": 350}]})
    client.put(f"{zones}/{right['id']}/floor-plan", json={"file_id": file_id})
    assert _plans(client, site["id"]) == on_right
    client.put(f"{zones}/{right['id']}/layout", json={"pos_z": 350})
    client.put(f"{zones}/{right['id']}", json={"zone_type": "warehouse"})
    client.put(f"{zones}/{right['id']}", json={"zone_type": "floor"})
    assert _plans(client, site["id"]) == on_left
    # Raised alone, no longer a floor, moved to another building.
    client.post(f"{zones}/layout/batch", json={"update": [{"id": left["id"], "pos_z": 700}]})
    assert _plans(client, site["id"]) == on_right
    client.put(f"{zones}/{left['id']}/layout", json={"pos_z": 350})
    client.put(f"{zones}/{right['id']}", json={"zone_type": "warehouse"})
    assert _plans(client, site["id"]) == on_left
    client.put(f"{zones}/{right['id']}", json={"zone_type": "floor"})
    other = _warehouse(client, _site(client)["id"])
    client.post(f"{zones}/{left['id']}/move", json={"parent_id": other["id"]})
    assert _plans(client, site["id"]) == on_right


def test_a_raised_floor_keeps_its_image_when_a_new_one_is_drawn_below(client, db_session):
    site = _site(client)
    building = _warehouse(client, site["id"])
    code = f"F-{uuid.uuid4().hex[:6]}"
    floor = {"name": "F", "zone_type": "floor", "pos_z": 300}
    old = client.post("/api/v1/inventory/zones", json={**floor, "code": code, "parent_id": building["id"]}).json()
    file_id = _upload(db_session, site["id"])
    client.put(f"/api/v1/inventory/zones/{old['id']}/floor-plan", json={"file_id": file_id})
    batch = {"create": [{**floor, "code": f"{code}-2", "temp_id": -1, "parent_ref": building["id"]}], "update": [{"id": old["id"], "pos_z": 600}]}
    saved = client.post("/api/v1/inventory/zones/layout/batch", json=batch)
    assert saved.status_code == 200, saved.text
    assert _plans(client, site["id"]) == (None, {old["id"]: file_id})
