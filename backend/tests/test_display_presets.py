"""Dashboard presets, their assignment to displays, and the display's own data."""
from datetime import date

from app.domain.inventory.models import Device, Product
from app.domain.warehouse.valkey import override_valkey


def _pair_display(client, name="Lager TV"):
    pairing = client.post("/api/v1/displays/pairings").json()
    display = client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": name}).json()
    token = client.get(
        f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
    ).json()["token"]
    return display, token


def _widgets(layout):
    return [item["id"] for item in layout]


def test_claimed_display_gets_the_standard_preset(client, valkey_fake):
    override_valkey(valkey_fake)
    try:
        display, token = _pair_display(client)
        assert display["preset_name"] == "Standard"
        state = client.get("/api/v1/displays/me", headers={"X-Display-Token": token}).json()
        assert "offline_queue" not in _widgets(state["display"]["layout"])
        assert "inventory_counts" in _widgets(state["display"]["layout"])
    finally:
        override_valkey(None)


def test_presets_can_be_created_assigned_and_edited_live(client, valkey_fake):
    override_valkey(valkey_fake)
    try:
        display, token = _pair_display(client)

        created = client.post(
            "/api/v1/displays/presets",
            json={"name": "Packing wall", "layout": [{"id": "packing_today", "visible": True, "span": "full"}]},
        )
        assert created.status_code == 201, created.text
        preset_id = created.json()["id"]
        assert _widgets(created.json()["layout"]) == ["packing_today"]

        assigned = client.put(f"/api/v1/displays/{display['id']}", json={"preset_id": preset_id})
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()["preset_name"] == "Packing wall"
        state = client.get("/api/v1/displays/me", headers={"X-Display-Token": token}).json()
        assert _widgets(state["display"]["layout"]) == ["packing_today"]

        # Editing the preset changes what the display shows without reassigning it.
        edited = client.put(
            f"/api/v1/displays/presets/{preset_id}",
            json={"layout": [{"id": "shortages", "visible": True, "span": "wide"}]},
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["assigned_displays"] == 1
        state = client.get("/api/v1/displays/me", headers={"X-Display-Token": token}).json()
        assert _widgets(state["display"]["layout"]) == ["shortages"]
    finally:
        override_valkey(None)


def test_preset_names_are_unique_and_in_use_presets_cannot_be_deleted(client, valkey_fake):
    override_valkey(valkey_fake)
    try:
        display, _ = _pair_display(client)
        duplicate = client.post("/api/v1/displays/presets", json={"name": "Standard"})
        assert duplicate.status_code == 409

        preset = client.post("/api/v1/displays/presets", json={"name": "Temporary"}).json()
        client.put(f"/api/v1/displays/{display['id']}", json={"preset_id": preset["id"]})
        assert client.delete(f"/api/v1/displays/presets/{preset['id']}").status_code == 409

        client.put(f"/api/v1/displays/{display['id']}", json={"clear_preset": True})
        assert client.delete(f"/api/v1/displays/presets/{preset['id']}").status_code == 204
    finally:
        override_valkey(None)


def test_list_presets_reports_how_many_displays_use_each(client, valkey_fake):
    override_valkey(valkey_fake)
    try:
        display, _ = _pair_display(client)
        presets = client.get("/api/v1/displays/presets").json()
        standard = next(item for item in presets if item["name"] == "Standard")
        assert standard["assigned_displays"] == 1
        assert display["preset_id"] == standard["id"]
    finally:
        override_valkey(None)


def test_display_dashboard_carries_data_for_every_widget(client, db_session, valkey_fake):
    override_valkey(valkey_fake)
    try:
        product = Product(sku="DD-1", name="Dashboard cable", product_type="equipment")
        db_session.add(product)
        db_session.flush()
        db_session.add(Device(product_id=product.id, asset_tag="DD-1-A", status="available"))
        db_session.add(Device(product_id=product.id, asset_tag="DD-1-B", status="in_use"))
        db_session.commit()

        _, token = _pair_display(client)
        response = client.get("/api/v1/displays/me/dashboard", headers={"X-Display-Token": token})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["system_health"] == "ok"
        assert body["inventory_counts"]["products"] == 1
        assert body["inventory_counts"]["available"] == 1
        assert body["inventory_counts"]["inUse"] == 1
        assert "jobs_overview" in body and "active" in body["jobs_overview"]
        assert body["low_availability"][0]["sku"] == "DD-1"
        assert body["crew"]["total"] == 0
        assert body["led"]["onlineControllers"] == 0
        assert date.fromisoformat(body["today"])
    finally:
        override_valkey(None)


def test_display_token_header_is_allowed_cross_origin(client):
    """A browser on another origin (the frontend dev server) must be allowed to send X-Display-Token."""
    response = client.options(
        "/api/v1/displays/me",
        headers={
            "Origin": "http://localhost:9000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-display-token",
        },
    )
    allowed = response.headers.get("access-control-allow-headers", "").lower()
    assert "x-display-token" in allowed, allowed


def test_heartbeat_marks_the_display_online(client, valkey_fake):
    override_valkey(valkey_fake)
    try:
        display, token = _pair_display(client)
        assert display["last_seen_at"] is None
        beat = client.post("/api/v1/displays/me/heartbeat", headers={"X-Display-Token": token})
        assert beat.status_code == 204, beat.text
        listed = next(item for item in client.get("/api/v1/displays").json() if item["id"] == display["id"])
        assert listed["last_seen_at"] is not None
        assert listed["online"] is True
    finally:
        override_valkey(None)


def test_crew_is_hidden_from_displays_unless_enabled_for_that_display(client, db_session, valkey_fake):
    from app.domain.crew.models import CrewMember
    from app.domain.customers.models import Person

    override_valkey(valkey_fake)
    try:
        person = Person(first_name="Ada", last_name="Crew")
        db_session.add(person)
        db_session.flush()
        db_session.add(CrewMember(person_id=person.id, is_active=True))
        db_session.commit()
        display, token = _pair_display(client)
        headers = {"X-Display-Token": token}

        hidden = client.get("/api/v1/displays/me/dashboard", headers=headers).json()
        assert hidden["crew"]["hidden"] is True
        assert hidden["crew"]["members"] == []
        assert hidden["crew"]["total"] == 0

        client.put(f"/api/v1/displays/{display['id']}", json={"options": {"show_crew": True}})
        shown = client.get("/api/v1/displays/me/dashboard", headers=headers).json()
        assert shown["crew"].get("hidden") is None
        assert shown["crew"]["total"] == 1
    finally:
        override_valkey(None)
