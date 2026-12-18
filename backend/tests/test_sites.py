"""Sites: a physical warehouse that top-level zones belong to, and sub-zones inherit."""

import importlib.util
import uuid
from pathlib import Path

import sqlalchemy as sa

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.inventory.models import Site, Zone
from app.domain.inventory.sites import effective_site_id, zone_ids_of_site
from app.main import app


def _tok() -> str:
    return uuid.uuid4().hex[:6]


def _site(client, **extra):
    token = _tok()
    body = {"code": f"S-{token}", "name": f"Site {token}", **extra}
    response = client.post("/api/v1/sites", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _zone(client, **extra):
    token = _tok()
    response = client.post("/api/v1/inventory/zones", json={"code": f"Z-{token}", "name": f"Zone {token}", **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_migration_creates_a_default_site_and_puts_every_top_level_zone_in_it():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261229_0134_add_sites.py"
    spec = importlib.util.spec_from_file_location("migration_0134", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0134", "0133")

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE zones (id INTEGER PRIMARY KEY, parent_id INTEGER)")
        conn.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO zones VALUES (1, NULL), (2, 1), (3, NULL)")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        sites = conn.exec_driver_sql("SELECT id, code, is_default FROM sites").fetchall()
        zones = conn.exec_driver_sql("SELECT id, site_id FROM zones ORDER BY id").fetchall()
        assert [(code, bool(default)) for _, code, default in sites] == [("MAIN", True)]
        assert zones == [(1, sites[0][0]), (2, None), (3, sites[0][0])]  # sub-zones inherit
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert not sa.inspect(conn).has_table("sites")


def test_the_first_site_is_the_default_and_only_one_site_is_default(client):
    first = _site(client)
    second = _site(client, is_default=True)
    sites = {s["id"]: s for s in client.get("/api/v1/sites").json()}
    assert sites[second["id"]]["is_default"] is True
    assert sum(1 for s in sites.values() if s["is_default"]) == 1
    assert sites[first["id"]]["is_default"] is False


def test_a_duplicate_code_is_refused_and_the_default_cannot_be_deleted_or_demoted(client):
    site = _site(client, is_default=True)
    resp = client.post("/api/v1/sites", json={"code": site["code"], "name": "again"})
    assert resp.status_code == 409
    resp = client.delete(f"/api/v1/sites/{site['id']}")
    assert resp.status_code == 400
    resp = client.put(f"/api/v1/sites/{site['id']}", json={"is_default": False})
    assert resp.status_code == 400
    resp = client.put(f"/api/v1/sites/{site['id']}", json={"is_active": False})
    assert resp.status_code == 400


def test_a_top_level_zone_gets_the_default_site_and_a_sub_zone_inherits_its_parents(client):
    default = _site(client, is_default=True)
    other = _site(client)

    plain = _zone(client)
    assert plain["site_id"] == default["id"] and plain["effective_site_id"] == default["id"]

    room = _zone(client, site_id=other["id"])
    shelf = _zone(client, parent_id=room["id"])
    assert shelf["site_id"] is None and shelf["effective_site_id"] == other["id"]

    tree = client.get("/api/v1/inventory/zones").json()
    by_id = {z["id"]: z for z in tree}
    assert by_id[shelf["id"]]["effective_site_id"] == other["id"]


def test_a_sub_zone_cannot_be_given_its_own_site(client):
    site = _site(client)
    room = _zone(client)
    response = client.post(
        "/api/v1/inventory/zones", json={"code": f"Z-{_tok()}", "name": "x", "parent_id": room["id"], "site_id": site["id"]}
    )
    assert response.status_code == 400
    shelf = _zone(client, parent_id=room["id"])
    resp = client.put(f"/api/v1/inventory/zones/{shelf['id']}", json={"site_id": site["id"]})
    assert resp.status_code == 400


def test_moving_a_zone_between_sites_follows_its_new_parent_and_keeps_its_site_when_moved_out(client, db_session):
    a = _site(client, is_default=True)
    b = _site(client)
    room_a = _zone(client, site_id=a["id"])
    room_b = _zone(client, site_id=b["id"])
    shelf = _zone(client, parent_id=room_a["id"])

    moved = client.post(f"/api/v1/inventory/zones/{shelf['id']}/move", json={"parent_id": room_b["id"]}).json()
    assert moved["effective_site_id"] == b["id"] and moved["site_id"] is None

    out = client.post(f"/api/v1/inventory/zones/{shelf['id']}/move", json={"parent_id": None}).json()
    assert out["site_id"] == b["id"]  # taken out of room B, it stays in site B

    db_session.expire_all()
    assert effective_site_id(db_session, db_session.get(Zone, shelf["id"])) == b["id"]
    assert {room_b["id"]} <= zone_ids_of_site(db_session, b["id"])
    assert room_a["id"] not in zone_ids_of_site(db_session, b["id"])


def test_a_zone_can_be_moved_to_another_site_and_an_unknown_site_is_refused(client):
    a = _site(client, is_default=True)
    b = _site(client)
    room = _zone(client, site_id=a["id"])
    moved = client.put(f"/api/v1/inventory/zones/{room['id']}", json={"site_id": b["id"]}).json()
    assert moved["site_id"] == b["id"]
    resp = client.put(f"/api/v1/inventory/zones/{room['id']}", json={"site_id": 999999})
    assert resp.status_code == 404


def test_a_site_with_zones_cannot_be_deleted_but_an_empty_one_can(client):
    _site(client, is_default=True)
    used = _site(client)
    empty = _site(client)
    _zone(client, site_id=used["id"])
    resp = client.delete(f"/api/v1/sites/{used['id']}")
    assert resp.status_code == 409
    resp = client.delete(f"/api/v1/sites/{empty['id']}")
    assert resp.status_code == 204
    remaining = client.get("/api/v1/sites").json()
    assert all(s["id"] != empty["id"] for s in remaining)


def test_the_zone_count_and_the_led_warehouse_id_are_on_the_site(client):
    site = _site(client, mqtt_warehouse_id="  north ")
    _zone(client, site_id=site["id"])
    room = _zone(client, site_id=site["id"])
    _zone(client, parent_id=room["id"])
    read = next(s for s in client.get("/api/v1/sites").json() if s["id"] == site["id"])
    assert read["mqtt_warehouse_id"] == "north" and read["zone_count"] == 2


def test_a_user_picks_a_default_site_and_a_deleted_site_clears_it(client, db_session):
    _site(client, is_default=True)
    mine = _site(client)
    user = User(email=f"u-{_tok()}@example.com", password_hash="x", full_name="u", role="viewer", is_active=True,
                is_admin=False, auth_source="local")
    db_session.add(user)
    db_session.commit()
    previous = app.dependency_overrides.get(get_current_user)
    previous_admin = app.dependency_overrides.pop(require_admin, None)
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        before = client.get("/api/v1/sites/me/default").json()
        assert before["site_id"] is None
        body = client.put("/api/v1/sites/me/default", json={"site_id": mine["id"]}).json()
        assert body == {"site_id": mine["id"], "effective_site_id": mine["id"]}
        resp = client.put("/api/v1/sites/me/default", json={"site_id": 999999})
        assert resp.status_code == 404
        resp = client.post("/api/v1/sites", json={"code": "x", "name": "x"})
        assert resp.status_code in (401, 403)
    finally:
        if previous is not None:
            app.dependency_overrides[get_current_user] = previous
        if previous_admin is not None:
            app.dependency_overrides[require_admin] = previous_admin
    # Back as an administrator: deleting the site clears the user's choice.
    resp = client.delete(f"/api/v1/sites/{mine['id']}")
    assert resp.status_code == 204
    db_session.expire_all()
    assert db_session.get(User, user.id).default_site_id is None
    assert db_session.get(Site, mine["id"]) is None
