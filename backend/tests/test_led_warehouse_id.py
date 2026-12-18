"""A site's LED warehouse id becomes a level in its controllers' MQTT topics."""

import types
import uuid

from app.domain.warehouse_leds import mqtt_client
from app.domain.warehouse_leds.esp_home import generate_esphome_yaml
from app.domain.warehouse_leds.models import LEDController, LEDControllerZone
from app.domain.warehouse_leds.topics import topic_base, warehouse_id_for

BINS = [(7, "A-1", 0, 9)]


def _tok() -> str:
    return uuid.uuid4().hex[:6]


def _site(client, **extra):
    token = _tok()
    response = client.post("/api/v1/sites", json={"code": f"S-{token}", "name": f"Site {token}", **extra})
    assert response.status_code == 200, response.text
    return response.json()


def _controller_at(client, db_session, site, *, suffix=None, with_zone=True):
    token = _tok()
    response = client.post(
        "/api/v1/inventory/zones", json={"code": f"Z-{token}", "name": f"Zone {token}", "site_id": site["id"]}
    )
    assert response.status_code == 200, response.text
    controller = LEDController(controller_id=f"ctrl-{token}", topic_suffix=suffix, is_active=True)
    db_session.add(controller)
    db_session.flush()
    if with_zone:
        db_session.add(LEDControllerZone(controller_id=controller.id, zone_id=response.json()["id"]))
    db_session.commit()
    return controller


def test_a_controller_at_a_site_with_a_warehouse_id_gets_it_in_its_topic(client, db_session):
    site = _site(client, mqtt_warehouse_id="north")
    controller = _controller_at(client, db_session, site, suffix="shelf-a")
    assert warehouse_id_for(db_session, controller) == "north"
    assert topic_base(db_session, controller) == "north/shelf-a"


def test_a_site_without_a_warehouse_id_keeps_the_existing_topic(client, db_session):
    site = _site(client)
    controller = _controller_at(client, db_session, site)
    assert warehouse_id_for(db_session, controller) is None
    assert topic_base(db_session, controller) == controller.controller_id


def test_a_controller_without_zones_has_no_warehouse_id(client, db_session):
    site = _site(client, mqtt_warehouse_id="north")
    controller = _controller_at(client, db_session, site, with_zone=False)
    assert topic_base(db_session, controller) == controller.controller_id


def test_the_yaml_listens_below_the_warehouse_id():
    yaml = generate_esphome_yaml("ctrl-1", topic_suffix="shelf-a", bins=BINS, warehouse_id="north")
    assert 'topic: "stockwire/north/shelf-a/cmd"' in yaml
    assert 'topic: "stockwire/north/shelf-a/bin/7"' in yaml
    assert 'topic: "stockwire/north/shelf-a/status"' in yaml


def test_status_messages_are_keyed_the_way_the_topics_are_built(monkeypatch):
    monkeypatch.setattr(mqtt_client, "_status_cache", {})
    prefix = mqtt_client.settings.mqtt_topic_prefix
    for topic, payload in ((f"{prefix}/ctrl-9/status", b'{"status": "online"}'), (f"{prefix}/north/ctrl-9/status", b'{"status": "up"}')):
        mqtt_client._on_message(None, None, types.SimpleNamespace(topic=topic, payload=payload))
    assert mqtt_client.get_controller_status("ctrl-9") == {"status": "online"}
    assert mqtt_client.get_controller_status("north/ctrl-9") == {"status": "up"}


def test_a_warehouse_id_that_is_not_one_topic_level_is_refused(client):
    for bad in ("a/b", "a b", "#", "+"):
        response = client.post("/api/v1/sites", json={"code": f"S-{_tok()}", "name": "Bad", "mqtt_warehouse_id": bad})
        assert response.status_code == 422, bad
    site = _site(client)
    response = client.put(f"/api/v1/sites/{site['id']}", json={"mqtt_warehouse_id": "a/b"})
    assert response.status_code == 422
