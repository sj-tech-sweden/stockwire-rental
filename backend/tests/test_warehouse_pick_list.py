"""Pick list for a job: zone walk order and which units may be suggested."""
from datetime import date

import pytest

from app.domain.inventory.models import Device, Product, StockLevel, Zone
from app.domain.jobs.models import Job, JobRequirement


@pytest.fixture()
def valkey(valkey_fake):
    return valkey_fake


def _zone(db, code, name, sort_order, parent=None):
    zone = Zone(code=code, name=name, sort_order=sort_order, parent=parent)
    db.add(zone)
    db.flush()
    return zone


def _job(db, code="PL-JOB"):
    job = Job(job_code=code, start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), status="confirmed")
    db.add(job)
    db.flush()
    return job


def _url(job_id):
    return f"/api/v1/warehouse/packing/jobs/{job_id}/pick-list"


def test_serialized_units_follow_zone_order_and_skip_unavailable(client, db_session, valkey):
    rack_a = _zone(db_session, "RA", "Rack A", sort_order=1)
    rack_b = _zone(db_session, "RB", "Rack B", sort_order=2)
    product = Product(sku="PL-CAB", name="Cable", product_type="equipment")
    db_session.add(product)
    db_session.flush()
    job = _job(db_session)
    db_session.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=4, quantity_picked=0))
    db_session.add_all(
        [
            Device(product_id=product.id, asset_tag="B-1", status="available", location_zone_id=rack_b.id),
            Device(product_id=product.id, asset_tag="A-1", status="available", location_zone_id=rack_a.id, usage_hours=50),
            Device(product_id=product.id, asset_tag="A-2", status="available", location_zone_id=rack_a.id, usage_hours=5),
            Device(product_id=product.id, asset_tag="REPAIR", status="maintenance", location_zone_id=rack_a.id),
            Device(product_id=product.id, asset_tag="HELD", status="quarantine", location_zone_id=rack_a.id),
            Device(product_id=product.id, asset_tag="LOST", status="missing", location_zone_id=rack_a.id),
        ]
    )
    db_session.commit()

    response = client.get(_url(job.id))
    assert response.status_code == 200, response.text
    body = response.json()

    walk = [item["asset_tag"] for group in body["groups"] for item in group["items"]]
    assert walk == ["A-2", "A-1", "B-1"]
    assert body["groups"][0]["zone_path"] == "Rack A"
    assert body["next_item"]["asset_tag"] == "A-2"
    assert body["shortages"] == [{"requirement_id": body["groups"][0]["items"][0]["requirement_id"], "product_name": "Cable", "short": 1}]


def test_unit_out_on_another_job_is_not_suggested(client, db_session, valkey):
    zone = _zone(db_session, "RC", "Rack C", sort_order=1)
    product = Product(sku="PL-MIC", name="Mic", product_type="equipment")
    db_session.add(product)
    db_session.flush()
    job = _job(db_session, "PL-NOW")
    other = _job(db_session, "PL-OTHER")
    db_session.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=2, quantity_picked=0))
    out = Device(product_id=product.id, asset_tag="OUT-1", status="available", location_zone_id=zone.id, current_job_id=other.id)
    free = Device(product_id=product.id, asset_tag="FREE-1", status="available", location_zone_id=zone.id)
    db_session.add_all([out, free])
    db_session.commit()

    body = client.get(_url(job.id)).json()
    tags = [item["asset_tag"] for group in body["groups"] for item in group["items"]]
    assert tags == ["FREE-1"]
    assert body["shortages"] == [{"requirement_id": body["groups"][0]["items"][0]["requirement_id"], "product_name": "Mic", "short": 1}]


def test_bulk_product_lists_quantity_per_zone(client, db_session, valkey):
    first = _zone(db_session, "BA", "Bin A", sort_order=1)
    second = _zone(db_session, "BB", "Bin B", sort_order=2)
    product = Product(sku="PL-TAPE", name="Tape", product_type="consumable", tracking_mode="bulk")
    db_session.add(product)
    db_session.flush()
    job = _job(db_session, "PL-BULK")
    db_session.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=7, quantity_picked=0))
    db_session.add_all(
        [
            StockLevel(product_id=product.id, zone_id=second.id, on_hand=10),
            StockLevel(product_id=product.id, zone_id=first.id, on_hand=4),
        ]
    )
    db_session.commit()

    body = client.get(_url(job.id)).json()
    items = [(group["zone_path"], item["quantity"]) for group in body["groups"] for item in group["items"]]
    assert items == [("Bin A", 4), ("Bin B", 3)]
    assert all(item["kind"] == "bulk" for group in body["groups"] for item in group["items"])
    assert body["shortages"] == []


def test_unknown_job_is_404(client, db_session, valkey):
    assert client.get(_url(999999)).status_code == 404




def _lit_fixture(db_session, monkeypatch):
    from app.domain.warehouse_leds import mqtt_client
    from app.domain.warehouse_leds.models import LEDBinMapping, LEDController

    calls: list[tuple] = []
    monkeypatch.setattr(mqtt_client, "publish_clear", lambda controller_id: calls.append(("clear", controller_id)) or True)
    monkeypatch.setattr(
        mqtt_client,
        "publish_bin_state",
        lambda controller_id, mapping_id, state: calls.append(("bin", controller_id, mapping_id, state)) or True,
    )
    first = _zone(db_session, "L1", "Lit One", sort_order=1)
    second = _zone(db_session, "L2", "Lit Two", sort_order=2)
    third = _zone(db_session, "L3", "Empty Shelf", sort_order=3)
    controller = LEDController(controller_id="ctrl-1", topic_suffix="ctrl-1", is_active=True)
    db_session.add(controller)
    db_session.flush()
    bin_a = LEDBinMapping(controller_id=controller.id, zone_id=first.id, bin_label="A1", pixel_start=0, pixel_end=9)
    bin_b = LEDBinMapping(controller_id=controller.id, zone_id=second.id, bin_label="B1", pixel_start=10, pixel_end=19)
    db_session.add_all([bin_a, bin_b])
    product = Product(sku="PL-LED", name="Light Cable", product_type="equipment")
    db_session.add(product)
    db_session.flush()
    job = _job(db_session, "PL-LIGHT")
    db_session.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=3, quantity_picked=0))
    db_session.add_all(
        [
            Device(product_id=product.id, asset_tag="LT-1", status="available", location_zone_id=first.id),
            Device(product_id=product.id, asset_tag="LT-2", status="available", location_zone_id=second.id),
            Device(product_id=product.id, asset_tag="LT-3", status="available", location_zone_id=third.id),
        ]
    )
    db_session.commit()
    return calls, job, bin_a, bin_b


def test_light_next_lights_the_walk_and_never_clears_controllers(client, db_session, valkey, monkeypatch):
    calls, job, bin_a, bin_b = _lit_fixture(db_session, monkeypatch)

    response = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/pick-list/light", json={"count": 3})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lit_bins"] == 2
    assert body["unlit_zones"] == ["Empty Shelf"]
    assert sorted(body["lit_mapping_ids"]) == sorted([bin_a.id, bin_b.id])
    assert calls == [
        ("bin", "ctrl-1", bin_a.id, "next"),
        ("bin", "ctrl-1", bin_b.id, "later"),
    ]


def test_light_switches_off_only_this_users_previous_bins(client, db_session, valkey, monkeypatch):
    calls, job, bin_a, bin_b = _lit_fixture(db_session, monkeypatch)

    response = client.post(
        f"/api/v1/warehouse/packing/jobs/{job.id}/pick-list/light",
        json={"count": 1, "previous_mapping_ids": [bin_a.id, bin_b.id]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["lit_mapping_ids"] == [bin_a.id]
    assert ("bin", "ctrl-1", bin_b.id, "off") in calls
    assert ("bin", "ctrl-1", bin_a.id, "next") in calls
    assert not any(call[0] == "clear" for call in calls)


def test_light_count_zero_switches_off_own_bins_only(client, db_session, valkey, monkeypatch):
    calls, job, bin_a, _ = _lit_fixture(db_session, monkeypatch)

    response = client.post(
        f"/api/v1/warehouse/packing/jobs/{job.id}/pick-list/light",
        json={"count": 0, "previous_mapping_ids": [bin_a.id]},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"lit_bins": 0, "controllers_notified": 1, "unlit_zones": [], "lit_mapping_ids": []}
    assert calls == [("bin", "ctrl-1", bin_a.id, "off")]
