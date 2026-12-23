"""Problems found while reviewing the whole app after the 0.48.0 release."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.error import URLError

import pytest
from sqlalchemy import select

from app.domain.audit.models import ActivityLog
from app.domain.crew.models import CrewMember, CrewRole, JobCrewRequirement
from app.domain.customers.models import Person
from app.domain.finance.models import FinancialTransaction
from app.domain.integrations.auto_sync import _notify_vendor_sync_failure
from app.domain.integrations.links import set_product_link
from app.domain.inventory import scan_audit
from app.domain.inventory.models import DefectReport, Product, StockLevel, StockMovement, Zone
from app.domain.jobs import router as jobs_router
from app.domain.jobs.models import PartnerSubrentalRequest
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.domain.reports.models import ReportTemplate
from app.domain.route_planner.models import Vehicle
from test_partner_catalog_sync import _FakeResponse, _seed_partner
from test_release_047_review import SCAN, World
from test_roles import as_role  # noqa: F401 - a fixture


@pytest.fixture()
def world(client, db_session):
    return World(client, db_session)


# --- crew ------------------------------------------------------------------------


def test_the_default_crew_roles_can_be_used_and_deleted_on_a_new_install(client, db_session, world):
    roles = client.get("/api/v1/crew/roles").json()
    assert len(roles) == 8
    assert [role["id"] for role in client.get("/api/v1/crew/roles").json()] == [role["id"] for role in roles]
    db_session.rollback()
    assert db_session.get(CrewRole, roles[0]["id"]) is not None

    job = world.job(world.product(), 1)
    created = client.post(
        f"/api/v1/crew/jobs/{job.id}/crew-requirements",
        json={"job_id": job.id, "crew_role_id": roles[0]["id"], "quantity": 1},
    )
    assert created.status_code == 201, created.text

    deleted = client.delete(f"/api/v1/crew/roles/{roles[1]['id']}")
    assert deleted.status_code == 204
    assert roles[1]["name"] not in [role["name"] for role in client.get("/api/v1/crew/roles").json()]


def test_crew_fields_can_be_emptied(client, db_session, world):
    person = world._add(Person(first_name="Ada", last_name="L"))
    member = world._add(CrewMember(person_id=person.id, hourly_rate=300, notes="Old", is_active=True))
    response = client.put(
        f"/api/v1/crew/members/{member.id}", json={"hourly_rate": None, "notes": None, "is_active": None}
    )
    assert response.status_code == 200, response.text
    db_session.refresh(member)
    assert (member.hourly_rate, member.notes, member.is_active) == (None, None, True)

    job = world.job(world.product(), 1)
    row = world._add(JobCrewRequirement(job_id=job.id, custom_role_name="Rigger", quantity=2, hours=8, hourly_rate=300))
    response = client.put(
        f"/api/v1/crew/jobs/{job.id}/crew-requirements/{row.id}", json={"hours": None, "quantity": None}
    )
    assert response.status_code == 200, response.text
    db_session.refresh(row)
    assert (row.hours, row.quantity, row.hourly_rate) == (None, 2, 300)


# --- finance ---------------------------------------------------------------------


def _transaction(world, status, amount, kind="rental", job_id=None):
    now = datetime.now(UTC)
    return world._add(
        FinancialTransaction(
            job_id=job_id, transaction_type=kind, status=status, amount=Decimal(amount), currency="SEK",
            transaction_date=now - timedelta(days=30), due_date=now - timedelta(days=10),
        )
    )


def test_only_waiting_transactions_are_pending_or_overdue(client, world):
    before = client.get("/api/v1/finance/summary").json()
    waiting = _transaction(world, "pending", "100")
    for status in ("cancelled", "failed", "refunded"):
        _transaction(world, status, "1000")
    _transaction(world, "completed", "500")
    _transaction(world, "completed", "200", kind="refund")

    after = client.get("/api/v1/finance/summary").json()

    def change(key):
        return Decimal(str(after[key])) - Decimal(str(before[key]))

    assert change("pending_amount") == change("overdue_amount") == 100
    assert change("pending_count") == change("overdue_count") == 1
    assert change("completed_amount") == 300
    overdue = client.get("/api/v1/finance/transactions", params={"overdue_only": True}).json()
    assert [row["id"] for row in overdue] == [waiting.id]


def test_a_cancelled_job_has_nothing_left_to_invoice(client, db_session, world):
    before = client.get("/api/v1/finance/job-insights").json()
    job = world.job(world.product(), 1)
    job.status, job.sales_price = "cancelled", 9000
    db_session.commit()
    after = client.get("/api/v1/finance/job-insights").json()
    for key in ("projected_total_value", "sales_total_value", "sales_unpaid_value", "invoice_unpaid_jobs"):
        assert after[key] == before[key], key
    assert after["jobs_cancelled"] == before["jobs_cancelled"] + 1


# --- warehouse -------------------------------------------------------------------


def test_the_contents_follow_a_case_to_another_shelf(client, db_session, world):
    shelf = world._zone(world.a)
    case = world.device(world.product("case"), world.zone_a)
    inner = world.device(world.product("case"), world.zone_a, case_device_id=case.id)
    lamp = world.product()
    packed = world.device(lamp, world.zone_a, case_device_id=inner.id)
    lost = world.device(lamp, world.zone_a, case_device_id=case.id, status="missing")

    moved = client.post(SCAN, json={"action": "move", "scan_code": case.asset_tag, "zone_id": shelf})
    assert moved.status_code == 200, moved.text
    assert set(moved.json()["affected_device_ids"]) == {case.id, inner.id, packed.id}
    db_session.expire_all()
    assert (case.location_zone_id, inner.location_zone_id, packed.location_zone_id) == (shelf, shelf, shelf)
    assert (inner.case_device_id, packed.case_device_id) == (case.id, inner.id)
    assert lost.location_zone_id == world.zone_a
    assert db_session.query(StockMovement).filter_by(device_id=packed.id, reason="move", to_zone_id=shelf).count() == 1

    assert client.put(f"/api/v1/inventory/devices/{case.id}", json={"location_zone_id": world.zone_a}).status_code == 200
    db_session.expire_all()
    assert packed.location_zone_id == world.zone_a


def test_a_case_cannot_be_packed_in_a_case_inside_it(client, db_session, world):
    product = world.product("case")
    outer = world.device(product, world.zone_a)
    inner = world.device(product, world.zone_a, case_device_id=outer.id)
    response = client.post(SCAN, json={"action": "move", "scan_code": outer.asset_tag, "case_device_id": inner.id})
    assert response.status_code == 400, response.text
    for target in (inner.id, outer.id):
        response = client.put(f"/api/v1/inventory/devices/{outer.id}", json={"case_device_id": target})
        assert response.status_code == 400, response.text
    db_session.expire_all()
    assert outer.case_device_id is None

    part = world.device(world.product(), world.zone_a, parent_component_device_id=outer.id)
    response = client.put(f"/api/v1/inventory/devices/{part.id}/component-devices", json=[outer.id])
    assert response.status_code == 400, response.text


def test_checked_out_devices_are_the_ones_out_on_that_job(client, world):
    lamp = world.product()
    first, second = world.job(lamp, 1), world.job(lamp, 1)
    tags = {}
    for job in (first, second):
        device = world.device(lamp, world.zone_a)
        response = client.post(SCAN, json={"action": "job_out", "scan_code": device.asset_tag, "job_code": job.job_code})
        assert response.status_code == 200, response.text
        tags[job.id] = device.id
    for job in (first, second):
        rows = client.get("/api/v1/inventory/checked-out-devices", params={"job_code": job.job_code}).json()
        assert [row["device_id"] for row in rows] == [tags[job.id]]


def test_a_defect_moved_to_the_right_device_frees_the_wrong_one(client, db_session, world):
    lamp = world.product()
    wrong, right = world.device(lamp, world.zone_a), world.device(lamp, world.zone_a)
    report = client.post("/api/v1/inventory/defect-reports", json={"device_id": wrong.id, "title": "Broken"}).json()
    db_session.expire_all()
    assert wrong.status == "maintenance"
    response = client.put(f"/api/v1/inventory/defect-reports/{report['id']}", json={"device_id": right.id})
    assert response.status_code == 200, response.text
    db_session.expire_all()
    assert (wrong.status, right.status) == ("available", "maintenance")
    assert db_session.get(DefectReport, report["id"]).device_id == right.id


@pytest.mark.parametrize(
    ("role", "status"), [("viewer", 403), ("warehouse", 200)]
)
def test_viewers_do_not_light_the_pick_list(as_role, world, role, status):  # noqa: F811
    job = world.job(world.product(), 1)
    response = as_role(role, "POST", f"/warehouse/packing/jobs/{job.id}/pick-list/light", json={"count": 1})
    assert response.status_code == status, response.text


@pytest.mark.parametrize("role", ["viewer", "warehouse", "manager"])
def test_only_admins_get_the_file_with_the_mqtt_password(as_role, world, role):  # noqa: F811
    assert as_role(role, "GET", "/warehouse-leds/esphome/shelf.yaml").status_code == 403


# --- jobs, partners and purchasing -------------------------------------------------


def test_a_requirement_by_sku_takes_that_sku_only(client, world):
    world.product().sku = "LA1P"
    other = world.product()
    other.sku = "LAXP"
    world.db.commit()
    job = world.job(world.product(), 1)
    url = f"/api/v1/jobs/{job.id}/requirements"
    assert client.post(url, json={"sku": "LA_P", "quantity_required": 1}).status_code == 404
    response = client.post(url, json={"sku": "laxp", "quantity_required": 1})
    assert response.json()["product_id"] == other.id


def test_a_subrental_without_an_answer_is_tried_again_with_the_same_key(client, db_session, world, monkeypatch):
    synced = world.product(is_rental_product=True)
    set_product_link(db_session, synced, "stockwire", "p1:R-1")
    job = world.job(synced, 3)
    _seed_partner(db_session)
    sent = []

    def fake_open(req, timeout, **kwargs):
        body = json.loads(req.data)
        sent.append(body["request_key"])
        if len(sent) == 1:
            raise URLError("timed out")
        return _FakeResponse({"request_key": body["request_key"], "status": "accepted", "job_id": 51})

    monkeypatch.setattr(jobs_router, "_validate_stockwire_subrental_url", lambda url, key: url)
    monkeypatch.setattr(jobs_router, "_open_outbound_integration_request", fake_open)
    url = f"/api/v1/jobs/{job.id}/create-stockwire-subrentals"
    assert client.post(url, json={"instance_id": "p1"}).status_code == 502
    assert client.post(url, json={"instance_id": "p1"}).status_code == 200
    assert sent[0] == sent[1]
    assert [row.status for row in db_session.query(PartnerSubrentalRequest).filter_by(job_id=job.id)] == ["accepted"]


def test_partners_see_how_many_there_are_of_a_product_counted_by_quantity(client, world):
    cable = world.product(tracking_mode="bulk")
    world._add(StockLevel(product_id=cable.id, zone_id=world.zone_a, on_hand=12))
    row = next(item for item in client.get("/api/v1/partner/catalog").json() if item["sku"] == cable.sku)
    assert row["total_quantity"] == 12


def test_an_order_is_received_when_the_last_open_line_is_removed(client, db_session, world):
    order = world._add(PurchaseOrder(po_number=f"PO-{world.a}-R", status="partial", report_currency="SEK"))
    world._add(PurchaseOrderLine(po_id=order.id, name="Here", qty=1, received_qty=1))
    open_line = world._add(PurchaseOrderLine(po_id=order.id, name="Never came", qty=1, received_qty=0))
    response = client.delete(f"/api/v1/purchasing/purchase-orders/{order.id}/lines/{open_line.id}")
    assert response.status_code == 204, response.text
    db_session.expire_all()
    assert order.status == "received"
    assert [line.name for line in order.lines] == ["Here"]


# --- routes, reports and custom fields ----------------------------------------------


def test_a_deleted_vehicle_can_be_added_again(client, db_session):
    url = "/api/v1/route-planner/vehicles"
    first = client.post(url, json={"name": "Van again", "vehicle_type": "van"}).json()
    assert client.post(url, json={"name": "Van again", "vehicle_type": "van"}).status_code == 409
    deleted = client.delete(f"{url}/{first['id']}")
    assert deleted.status_code == 204
    again = client.post(url, json={"name": "Van again", "vehicle_type": "truck"})
    assert again.status_code == 201, again.text
    assert (again.json()["vehicle_type"], again.json()["is_active"]) == ("truck", True)


def test_a_loaded_trailer_must_be_within_what_the_van_can_tow(client, world):
    world._add(Vehicle(name="Van T", vehicle_type="van", max_weight_kg=500, can_pull_trailer=True, max_tow_weight_kg=750))
    world._add(Vehicle(name="Trailer T", vehicle_type="trailer", curb_weight_kg=300, max_payload_kg=1000))
    job = world.job(world.product(weight_kg=1200), 1)
    rows = client.post("/api/v1/route-planner/suggest-vehicles", json={"job_ids": [job.id]}).json()
    combo = next(row for row in rows if row["label"] == "Van T + Trailer T")
    assert Decimal(str(combo["total_max_weight_kg"])) == 950
    assert combo["fits"] is False


def test_a_copied_report_keeps_its_translations(client, world):
    template = world._add(
        ReportTemplate(
            name="Kit list", category="job", data_source_type="job", body_json="{}",
            translations_json='{"sv": {}}', use_letterhead=False, is_builtin=True,
        )
    )
    copy = client.post(f"/api/v1/reports/templates/{template.id}/duplicate").json()
    assert (copy["translations_json"], copy["use_letterhead"]) == ('{"sv": {}}', False)


def test_the_cable_connectors_are_separate_choices(client):
    rows = client.post("/api/v1/custom-fields/definitions/prefill-product-cable").json()
    options = next(row for row in rows if row["key"] == "connector_a")["options"]
    assert {"HDMI", "XLR"} <= set(options)
    assert "HDMIXLR" not in options


# --- locations, vendor catalog, import ---------------------------------------------


def test_locations_cannot_be_put_inside_themselves_in_bulk(client, world):
    room = world._add(Zone(code="R048", name="Room", zone_type="room"))
    rack = world._add(Zone(code="K048", name="Rack", zone_type="rack", parent_id=room.id))
    refused = client.put("/api/v1/inventory/zones/bulk", json={"ids": [room.id], "parent_id": rack.id})
    assert refused.status_code == 400, refused.text
    both = client.put("/api/v1/inventory/zones/bulk", json={"ids": [rack.id, room.id], "parent_id": rack.id})
    assert both.status_code == 400, both.text


def test_shelves_can_be_made_when_an_earlier_one_was_moved_away(client, world):
    rack = world._add(Zone(code="G048", name="Rack", zone_type="rack"))
    world._add(Zone(code="G048-SHELF-1", name="Shelf 1", zone_type="shelf"))
    made = client.post("/api/v1/inventory/zones/generate-shelves", json={"rack_ids": [rack.id], "count": 1})
    assert made.status_code == 200, made.text
    assert made.json()[0]["code"] == "G048-SHELF-1-1"


def test_only_managers_see_the_key_of_a_vendor_source(client, as_role):  # noqa: F811
    source = {"name": "Vendor", "plugin_id": "csv_url", "config": {"apikey": "secret-048"}}
    assert client.post("/api/v1/vendor-catalog/sources", json=source).status_code == 201
    assert "secret-048" in as_role("manager", "GET", "/vendor-catalog/sources").text
    for role in ("viewer", "warehouse"):
        answer = as_role(role, "GET", "/vendor-catalog/sources")
        assert answer.status_code == 200
        assert "secret-048" not in answer.text


def test_a_copied_product_is_in_the_activity_log(client, db_session, world):
    copy = client.post(f"/api/v1/inventory/products/{world.product().id}/clone", json={}).json()
    db_session.rollback()
    assert db_session.scalar(select(ActivityLog).where(ActivityLog.entity_id == copy["id"], ActivityLog.action == "create"))


def test_an_import_says_which_products_it_could_not_take(client, world):
    def send(dry_run):
        rows = [{"ID": 1048, "TITLE": "Taken"}, {"ID": 1049, "TITLE": "Free"}]
        file = ("h.json", json.dumps(rows), "application/json")
        return client.post(f"/api/v1/inventory/import?dry_run={dry_run}", files={"file": file}).json()

    world._add(Product(sku=send(True)["sample_products"][0].get("sku") or "HH-1048", name="Older"))
    answer = send(False)
    assert (answer["created_products"], answer["skipped_products"]) == (1, 1)


def test_a_vendor_source_deleted_during_its_sync_stays_deleted(client, db_session):
    before = client.get("/api/v1/vendor-catalog/sources").json()
    _notify_vendor_sync_failure(db_session, {"id": "gone-048", "name": "Gone"}, RuntimeError("timeout"))
    assert client.get("/api/v1/vendor-catalog/sources").json() == before


# --- found by the code review of these fixes -----------------------------------------


def test_a_refund_recorded_twice_is_taken_off_once(client, world):
    before = Decimal(str(client.get("/api/v1/finance/summary").json()["completed_amount"]))
    job = world.job(world.product(), 1)
    for kind, status in (("rental", "refunded"), ("refund", "completed")):
        world._add(FinancialTransaction(job_id=job.id, amount=1000, transaction_type=kind, status=status))
    after = Decimal(str(client.get("/api/v1/finance/summary").json()["completed_amount"]))
    assert after == before


def test_a_trailer_with_nothing_left_to_tow_carries_nothing(client, world):
    world._add(Vehicle(name="Car Z", vehicle_type="car", can_pull_trailer=True, max_tow_weight_kg=750))
    world._add(Vehicle(name="Trailer Z", vehicle_type="trailer", curb_weight_kg=750, max_payload_kg=1000))
    job = world.job(world.product(weight_kg=5000), 1)
    rows = client.post("/api/v1/route-planner/suggest-vehicles", json={"job_ids": [job.id]}).json()
    assert next(row for row in rows if row["label"] == "Car Z + Trailer Z")["fits"] is False


def test_a_crew_member_keeps_a_person_or_a_user(client, world):
    person = world._add(Person(first_name="Bo", last_name="L"))
    member = world._add(CrewMember(person_id=person.id, is_active=True))
    assert client.put(f"/api/v1/crew/members/{member.id}", json={"person_id": None}).status_code == 422


def test_other_screens_hear_about_everything_a_moved_case_holds(client, world, monkeypatch):
    events = []
    monkeypatch.setattr(scan_audit, "emit_realtime_event", lambda topic, payload: events.append(payload))
    case = world.device(world.product("case"), world.zone_a)
    inside = world.device(world.product(), world.zone_a, case_device_id=case.id)
    moved = client.post(SCAN, json={"scan_code": case.asset_tag, "action": "move", "zone_id": world._zone(world.a)})
    assert moved.status_code == 200, moved.text
    assert [case.id, inside.id] in [event.get("device_ids") for event in events]
