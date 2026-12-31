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
