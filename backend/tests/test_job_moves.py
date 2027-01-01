"""Gear that goes straight from one job to the next (see jobs/job_moves.py)."""
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.domain.auth.models import User
from app.domain.crew.models import CrewMember
from app.domain.inventory.models import Device, InventoryAuditLog, Product, StockLevel, StockMovement, Zone
from app.domain.jobs.models import Job, JobRequirement, ReturnException
from app.domain.reports.warehouse import device_histories

SCAN = "/api/v1/inventory/scan/process"
PACKING = "/api/v1/warehouse/packing"
RETURNS = "/api/v1/returns"


@pytest.fixture()
def gear(client, db_session, valkey_fake):
    """Two jobs after each other, two cases (CASE-A, CASE-B), microphones, cables and hired lamps."""
    db = db_session
    products = {
        "case": Product(sku="JM-CASE", name="Flight case", product_type="case"),
        "mic": Product(sku="JM-MIC", name="Microphone", product_type="equipment"),
        "cable": Product(sku="JM-CABLE", name="Cable", product_type="equipment", tracking_mode="bulk"),
        "lamp": Product(sku="JM-LAMP", name="Hired lamp", product_type="rental", is_rental_product=True, rental_on_hand=3),
    }
    zone = Zone(name="Shelf", code="JM-Z")
    first = Job(job_code="JM-1", start_date=date(2027, 3, 1), end_date=date(2027, 3, 3), status="confirmed")
    second = Job(job_code="JM-2", start_date=date(2027, 3, 3), end_date=date(2027, 3, 5), status="confirmed")
    db.add_all([*products.values(), zone, first, second])
    db.flush()
    db.add(StockLevel(product_id=products["cable"].id, zone_id=zone.id, on_hand=50))
    db.add(JobRequirement(job_id=second.id, product_id=products["mic"].id, quantity_required=3))
    devices = {}
    for tag, kind in (("CASE-A", "case"), ("CASE-B", "case"), ("MIC-1", "mic"), ("MIC-2", "mic"), ("MIC-3", "mic")):
        devices[tag] = Device(product_id=products[kind].id, asset_tag=tag, status="available", location_zone_id=zone.id)
    db.add_all(devices.values())
    db.commit()
    return {
        "first": first, "second": second, "zone": zone, "products": products, "devices": devices,
        "ids": {tag: device.id for tag, device in devices.items()},
    }


@pytest.fixture()
def scan(client):
    def _scan(code, job, status=200, **extra):
        response = client.post(SCAN, json={"scan_code": code, "action": "job_out", "job_code": job, **extra})
        assert response.status_code == status, response.text
        return response.json()

    return _scan


def _picked(db, job, product):
    db.expire_all()
    row = db.scalar(select(JobRequirement).where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id))
    return row.quantity_picked if row else 0


def _where(client, job):
    view = client.get(f"{PACKING}/jobs/{job.id}/cases").json()
    return {
        (line["asset_tag"] or line["product_name"]): (tag, line["quantity"], line["state"])
        for tag, lines in [(case["asset_tag"], case["lines"]) for case in view["cases"]] + [(None, view["loose"])]
        for line in lines
    }


def _check_in(client, job):
    return client.get(f"{RETURNS}/jobs/{job.id}").json()


def test_a_device_moves_only_when_the_scan_names_the_job_it_is_out_on(client, db_session, gear, scan, realtime_events):
    db, first, second, mic = db_session, gear["first"], gear["second"], gear["products"]["mic"]
    scan("MIC-1", "JM-1")
    refused = scan("MIC-1", "JM-2", status=409)
    assert refused["message_code"] == "device_out_on_job"
    assert refused["message_params"] == {"device": "MIC-1", "job": "JM-1"}
    scan("MIC-1", "JM-2", status=409, from_job="JM-2")
    assert scan("MIC-1", "JM-2", status=404, from_job="NOPE")["message_code"] == "job_not_found"

    realtime_events.clear()
    moved = scan("MIC-1", "JM-2", from_job="JM-1")
    assert moved["message_code"] == "moved_from_job"
    assert moved["message_params"] == {"from_job": "JM-1", "job": "JM-2"}
    assert moved["affected_job_ids"] == [second.id, first.id]
    assert (_picked(db, first, mic), _picked(db, second, mic)) == (0, 1)
    device = db.get(Device, gear["ids"]["MIC-1"])
    assert (device.current_job_id, device.status) == (second.id, "in_use")
    assert db.get(Job, second.id).status == "in_progress"

    movements = db.scalars(select(StockMovement).where(StockMovement.device_id == device.id).order_by(StockMovement.id)).all()
    assert [(m.reason, m.from_job_id, m.to_job_id) for m in movements] == [
        ("scan_out", None, first.id), ("job_move", first.id, second.id),
    ]
    assert movements[-1].scan.job_id == second.id
    trips = device_histories(db, [device.id])[device.id].trips
    assert [job_id for _start, _end, job_id in trips] == [first.id, second.id]
    assert trips[0][1] == trips[1][0] and trips[1][1] is None

    # It is not out on the first job any more, so that one can be finished.
    line = _check_in(client, first)["groups"][0]["lines"][0]
    assert (line["state"], line["moved_to_job_code"]) == ("returned", "JM-2")
    assert client.post(f"{RETURNS}/jobs/{first.id}/close", json={"status": "completed"}).status_code == 200
    assert scan("MIC-1", "JM-2", status=409)["message_code"] == "already_scanned_out"
    assert scan("MIC-1", None, action="job_in")["affected_job_ids"] == [second.id]


def test_a_named_job_changes_nothing_for_gear_that_is_at_home_or_out_on_a_third_job(db_session, gear, scan):
    db = db_session
    db.add(Job(job_code="JM-3", start_date=date(2027, 3, 4), end_date=date(2027, 3, 4), status="confirmed"))
    db.commit()
    assert scan("MIC-1", "JM-2", from_job="JM-1")["message_code"] == "scanned_out"
    scan("MIC-2", "JM-3")
    refused = scan("MIC-2", "JM-2", status=409, from_job="JM-1")
    # The third job lies in the middle of the second.
    assert refused["message_params"] == {"device": "MIC-2", "job": "JM-3", "jobs_overlap": True}


def test_overlapping_jobs_give_a_warning_but_move(db_session, gear, scan):
    gear["first"].end_date = date(2027, 3, 4)
    db_session.commit()
    scan("MIC-1", "JM-1")
    assert scan("MIC-1", "JM-2", status=409)["message_params"]["jobs_overlap"] is True
    assert scan("MIC-1", "JM-2", from_job="JM-1")["message_params"]["jobs_overlap"] is True


def test_a_case_takes_along_what_was_packed_in_it(client, db_session, gear, scan):
    db, first, second = db_session, gear["first"], gear["second"]
    mic, cable, lamp = (gear["products"][name] for name in ("mic", "cable", "lamp"))
    scan("CASE-A", "JM-1", open_case=True)
    scan("CASE-B", "JM-1", into_case="CASE-A", open_case=True)
    scan("MIC-1", "JM-1", into_case="CASE-B")
    scan("MIC-2", "JM-1")
    scan("JM-CABLE", "JM-1", quantity=15, into_case="CASE-B")
    scan("JM-CABLE", "JM-1", quantity=5)
    scan("JM-LAMP", "JM-1", action="rental_job_out", into_case="CASE-A")

    moved = scan("CASE-A", "JM-2", from_job="JM-1")
    assert moved["message_code"] == "case_moved_from_job"
    assert moved["message_params"]["hired"] is True
    assert set(moved["affected_device_ids"]) == {gear["ids"][tag] for tag in ("CASE-A", "CASE-B", "MIC-1")}
    assert _where(client, second) == {
        "CASE-A": (None, 1, "out"), "CASE-B": ("CASE-A", 1, "out"), "MIC-1": ("CASE-B", 1, "out"),
        "Cable": ("CASE-B", 15, "out"), "Hired lamp": ("CASE-A", 1, "out"),
    }
    left = _where(client, first)
    assert left["MIC-2"] == (None, 1, "out")
    assert left["Cable"] == (None, 5, "out")
    assert left["MIC-1"][2] == "returned"
    assert [_picked(db, first, p) for p in (mic, cable, lamp)] == [1, 5, 0]
    assert [_picked(db, second, p) for p in (mic, cable, lamp)] == [1, 15, 1]
    # No shelf and no supplier saw any of it.
    assert db.scalar(select(StockLevel.on_hand).where(StockLevel.product_id == cable.id)) == 30
    assert db.get(Product, lamp.id).rental_on_hand == 2

    lines = {line["product_name"]: line for line in _check_in(client, first)["product_lines"]}
    assert (lines["Cable"]["returned_quantity"], lines["Cable"]["outstanding_quantity"]) == (15, 5)
    assert lines["Cable"]["moved_on"] == [{"job_code": "JM-2", "quantity": 15}]

    # And back again: nothing is counted twice.
    scan("CASE-A", "JM-1", from_job="JM-2")
    assert _where(client, first)["Cable"][0] in ("CASE-B", None)
    cases = {c["asset_tag"]: c for c in client.get(f"{PACKING}/jobs/{first.id}/cases").json()["cases"]}
    assert [line["quantity"] for line in cases["CASE-B"]["lines"] if line["product_name"] == "Cable"] == [15]
    assert (_picked(db, first, cable), _picked(db, second, cable)) == (20, 0)


def test_units_already_checked_in_do_not_move_with_their_case(client, db_session, gear, scan):
    scan("CASE-A", "JM-1")
    scan("JM-CABLE", "JM-1", quantity=15, into_case="CASE-A")
    scan("JM-CABLE", "JM-1", action="job_in", quantity=10)
    scan("CASE-A", "JM-2", from_job="JM-1")
    assert _where(client, gear["second"])["Cable"] == ("CASE-A", 5, "out")
    assert _picked(db_session, gear["first"], gear["products"]["cable"]) == 0


def test_something_moved_before_its_case_ends_up_in_it(client, gear, scan):
    scan("CASE-A", "JM-1")
    scan("MIC-1", "JM-1", into_case="CASE-A")
    scan("MIC-2", "JM-1", into_case="CASE-A")
    scan("MIC-1", "JM-2", from_job="JM-1")
    assert _where(client, gear["second"])["MIC-1"][0] is None
    scan("CASE-A", "JM-2", from_job="JM-1")
    where = _where(client, gear["second"])
    assert (where["MIC-1"][0], where["MIC-2"][0]) == ("CASE-A", "CASE-A")


def test_gear_can_go_in_the_case_that_is_open_on_the_next_job(client, gear, scan):
    scan("MIC-1", "JM-1")
    scan("CASE-B", "JM-2")
    moved = scan("MIC-1", "JM-2", from_job="JM-1", into_case="CASE-B")
    assert moved["message_params"]["into_case"] == "CASE-B"
    assert _where(client, gear["second"])["MIC-1"][0] == "CASE-B"
    # The open case can't go in itself.
    scan("CASE-A", "JM-1")
    scan("CASE-A", "JM-2", from_job="JM-1", into_case="CASE-A", open_case=True)
    assert _where(client, gear["second"])["CASE-A"][0] is None


def test_broken_gear_follows_its_case_and_goes_to_repair_when_it_comes_home(client, db_session, gear, scan):
    db, first = db_session, gear["first"]
    scan("CASE-A", "JM-1")
    scan("MIC-1", "JM-1", into_case="CASE-A")
    scan("MIC-2", "JM-1", into_case="CASE-A")
    reported = client.post(
        f"{RETURNS}/jobs/{first.id}/exceptions",
        json={"kind": "damaged", "device_id": gear["ids"]["MIC-1"], "defect_title": "Dent", "still_out": True},
    )
    assert reported.status_code == 200, reported.text
    states = {line["label"]: line for group in reported.json()["groups"] for line in group["lines"]}
    assert (states["MIC-1"]["state"], states["MIC-1"]["damaged"]) == ("out", True)

    assert scan("MIC-1", "JM-2", status=409, from_job="JM-1")["message_code"] == "device_broken_on_job"
    moved = scan("CASE-A", "JM-2", from_job="JM-1")
    assert moved["message_params"]["broken"] == "MIC-1"
    db.expire_all()
    assert db.get(Device, gear["ids"]["MIC-1"]).current_job_id == gear["second"].id
    assert db.get(Device, gear["ids"]["MIC-2"]).current_job_id == gear["second"].id

    scan("MIC-1", None, action="job_in")
    db.expire_all()
    assert db.get(Device, gear["ids"]["MIC-1"]).status == "maintenance"

    # A broken case still takes its contents along.
    client.post(
        f"{RETURNS}/jobs/{gear['second'].id}/exceptions",
        json={"kind": "damaged", "device_id": gear["ids"]["CASE-A"], "defect_title": "Lock", "still_out": True},
    )
    assert scan("CASE-A", "JM-1", from_job="JM-2")["message_params"]["broken"] == "CASE-A"
    db.expire_all()
    assert db.get(Device, gear["ids"]["MIC-2"]).current_job_id == first.id


def test_counted_items_move_with_their_owner_and_come_home_to_their_shelf(client, db_session, gear, scan):
    db, first, second, cable = db_session, gear["first"], gear["second"], gear["products"]["cable"]
    user = User(email="ann@example.com", full_name="Ann", password_hash="x")
    other = Zone(name="Ann's shelf", code="JM-ANN")
    db.add_all([user, other])
    db.flush()
    ann = CrewMember(user_id=user.id)
    db.add(ann)
    db.flush()
    db.add(StockLevel(product_id=cable.id, zone_id=other.id, on_hand=10, owner_crew_id=ann.id))
    db.commit()
    scan("JM-CABLE", "JM-1", quantity=20, owner_crew_id=0)
    scan("JM-CABLE", "JM-1", quantity=10, owner_crew_id=ann.id)

    asked = scan("JM-CABLE", "JM-2")
    assert [(row["job_code"], row["quantity"]) for row in asked["out_on_jobs"]] == [("JM-1", 30)]
    asked = scan("JM-CABLE", "JM-2", from_job="JM-1")
    assert (asked["message_code"], asked["suggested_quantity"]) == ("bulk_quantity_required", 30)
    assert {row["owner_name"]: row["quantity"] for row in asked["owners"]} == {None: 20, "Ann": 10}

    moved = scan("JM-CABLE", "JM-2", from_job="JM-1", quantity=10, owner_crew_id=ann.id)
    assert moved["message_code"] == "bulk_moved_from_job"
    assert moved["affected_job_ids"] == [second.id, first.id]
    too_many = scan("JM-CABLE", "JM-2", status=409, from_job="JM-1", quantity=21)
    assert too_many["message_code"] == "bulk_more_than_out"
    assert (_picked(db, first, cable), _picked(db, second, cable)) == (20, 10)
    owners = client.get(f"/api/v1/inventory/jobs/{first.id}/owners").json()
    ann_row = next(row for row in owners if row["owner_name"] == "Ann")
    assert (ann_row["came_back"], ann_row["still_out"]) == (10, 0)

    # Checked in without a place, they go where Ann's units left from, on the first job.
    scan("JM-CABLE", "JM-2", action="job_in", quantity=10)
    levels = dict(db.execute(select(StockLevel.zone_id, StockLevel.on_hand).where(StockLevel.product_id == cable.id)).all())
    assert levels == {other.id: 10, gear["zone"].id: 30}


def test_an_expected_later_follow_up_closes_when_the_gear_moves_on(client, db_session, gear, scan):
    db, first = db_session, gear["first"]
    scan("MIC-1", "JM-1")
    scan("JM-CABLE", "JM-1", quantity=4)
    closed = client.post(f"{RETURNS}/jobs/{first.id}/close", json={"status": "completed", "outstanding": "return_later"})
    assert closed.status_code == 200, closed.text
    scan("MIC-1", "JM-2", from_job="JM-1")
    scan("JM-CABLE", "JM-2", from_job="JM-1", quantity=4)
    db.expire_all()
    rows = db.scalars(select(ReturnException).where(ReturnException.job_id == first.id)).all()
    assert [row.resolution for row in rows] == ["returned", "returned"]


def test_a_hired_unit_comes_from_the_named_job_only_while_it_is_out_there(db_session, gear, scan):
    lamp = gear["products"]["lamp"]
    usual = scan("JM-LAMP", "JM-2", action="rental_job_out", from_job="JM-1")
    assert usual["message_code"] == "rental_scanned_out"
    for _ in range(2):
        scan("JM-LAMP", "JM-1", action="rental_job_out")
    moved = scan("JM-LAMP", "JM-2", action="rental_job_out", from_job="JM-1")
    assert moved["message_code"] == "moved_from_job"
    assert moved["message_params"]["hired"] is True
    assert (_picked(db_session, gear["first"], lamp), _picked(db_session, gear["second"], lamp)) == (1, 2)
    assert db_session.get(Product, lamp.id).rental_on_hand == 0


def test_packing_shows_what_came_from_the_other_job(client, db_session, gear, scan):
    scan("MIC-1", "JM-1")
    scan("JM-CABLE", "JM-1", quantity=6)
    session_id = client.post(f"{PACKING}/jobs/{gear['second'].id}/session").json()["session"]["id"]

    def pack(code, scan_id=None, **extra):
        response = client.post(
            f"{PACKING}/sessions/{session_id}/scans",
            json={"scan_id": scan_id or uuid4().hex, "scan_code": code, **extra},
        )
        assert response.status_code == 200, response.text
        return response.json()

    refused = pack("MIC-1")
    assert (refused["result"], refused["message_code"]) == ("rejected", "device_out_on_job")
    assert pack("MIC-1", from_job="JM-1")["result"] == "packed"
    line = next(row for row in pack("MIC-2")["snapshot"]["lines"] if row["product_name"] == "Microphone")
    assert (line["packed"], line["remaining"], line["from_jobs"]) == (2, 1, [{"job_code": "JM-1", "quantity": 1}])

    # A scan that waits for its quantity remembers the job, unless the answer says otherwise.
    waiting = pack("JM-CABLE", scan_id="waiting-1", from_job="JM-1")
    assert (waiting["result"], waiting["suggested_quantity"], waiting["on_hand"] is None) == ("needs_quantity", 6, False)
    assert pack("JM-CABLE", scan_id="waiting-1", quantity=2)["message_code"] == "bulk_moved_from_job"
    pack("JM-CABLE", scan_id="waiting-2", from_job="JM-1")
    assert pack("JM-CABLE", scan_id="waiting-2", quantity=3, from_job=None)["message_code"] == "bulk_scanned_out"
    assert _picked(db_session, gear["first"], gear["products"]["cable"]) == 4


def test_a_refused_move_changes_nothing(db_session, gear, scan):
    scan("JM-CABLE", "JM-1", quantity=3)
    scan("JM-CABLE", "JM-2", status=409, from_job="JM-1", quantity=4)
    db = db_session
    db.expire_all()
    assert db.scalar(select(StockMovement.id).where(StockMovement.reason == "job_move")) is None
    assert db.scalar(select(InventoryAuditLog.success).order_by(InventoryAuditLog.id.desc()).limit(1)) is False
