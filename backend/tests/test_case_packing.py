"""Packing in a case that is open: what is in which case on a job."""
from datetime import date
from uuid import uuid4

import pytest

from app.domain.inventory.models import Device, Product, StockLevel, Zone
from app.domain.jobs.models import Job, JobCaseItem

SCAN = "/api/v1/inventory/scan/process"
PACKING = "/api/v1/warehouse/packing"


@pytest.fixture()
def gear(db_session, valkey_fake):
    """A job, two empty cases (CASE-A, CASE-B), a prepacked one (CASE-P with IN-P) and loose gear."""
    db = db_session
    case_product = Product(sku="CP-CASE", name="Flight case", product_type="case")
    mic = Product(sku="CP-MIC", name="Microphone", product_type="equipment")
    cable = Product(sku="CP-CABLE", name="Cable", product_type="equipment", tracking_mode="bulk")
    rental = Product(
        sku="CP-RENT", name="Hired lamp", product_type="rental", is_rental_product=True, rental_on_hand=3
    )
    zone = Zone(name="Shelf", code="CP-Z")
    job = Job(job_code="CP-JOB", start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), status="confirmed")
    db.add_all([case_product, mic, cable, rental, zone, job])
    db.flush()
    db.add(StockLevel(product_id=cable.id, zone_id=zone.id, on_hand=50))
    cases = {tag: Device(product_id=case_product.id, asset_tag=tag, status="available") for tag in ("CASE-A", "CASE-B", "CASE-P")}
    db.add_all(cases.values())
    db.flush()
    devices = {tag: Device(product_id=mic.id, asset_tag=tag, status="available") for tag in ("MIC-1", "MIC-2")}
    devices["IN-P"] = Device(product_id=mic.id, asset_tag="IN-P", status="available", case_device_id=cases["CASE-P"].id)
    db.add_all(devices.values())
    db.commit()
    return {"job": job, "cable": cable, "rental": rental, "ids": {tag: d.id for tag, d in (cases | devices).items()}}


@pytest.fixture()
def pack(client, gear):
    """Scan through a packing session."""
    session_id = client.post(f"{PACKING}/jobs/{gear['job'].id}/session").json()["session"]["id"]

    def _pack(code, **extra):
        response = client.post(
            f"{PACKING}/sessions/{session_id}/scans", json={"scan_id": uuid4().hex, "scan_code": code, **extra}
        )
        assert response.status_code == 200, response.text
        return response.json()

    return _pack


def _where(client, gear):
    """{asset tag or product name: the case it is in}, with the quantity for units."""
    response = client.get(f"{PACKING}/jobs/{gear['job'].id}/cases")
    assert response.status_code == 200, response.text
    view = response.json()
    where = {}
    for case_tag, lines in [(case["asset_tag"], case["lines"]) for case in view["cases"]] + [(None, view["loose"])]:
        for line in lines:
            if line["device_id"]:
                assert line["asset_tag"] not in where, "in two places"
                where[line["asset_tag"]] = case_tag
            else:
                where.setdefault(line["product_name"], {})[case_tag] = line["quantity"]
    return where


def _move(client, gear, **payload):
    return client.post(f"{PACKING}/jobs/{gear['job'].id}/cases/move", json=payload)


def test_scans_go_in_the_open_case_until_another_is_open(client, gear, pack):
    opened = pack("CASE-A", open_case=True)
    assert opened["result"] == "packed"
    assert opened["scanned_case"]["asset_tag"] == "CASE-A"
    assert opened["warnings"] == []
    packed = pack("MIC-1", into_case="CASE-A")
    assert packed["message_params"]["into_case"] == "CASE-A"
    assert packed["scanned_case"] is None
    pack("MIC-2")
    assert _where(client, gear) == {"CASE-A": None, "MIC-1": "CASE-A", "MIC-2": None}


def test_cases_go_in_cases_with_what_they_hold(client, gear, pack):
    pack("CASE-A", open_case=True)
    pack("CASE-B", into_case="CASE-A", open_case=True)
    pack("MIC-1", into_case="CASE-B")
    pack("CASE-P", into_case="CASE-B")
    assert _where(client, gear) == {
        "CASE-A": None, "CASE-B": "CASE-A", "MIC-1": "CASE-B", "CASE-P": "CASE-B", "IN-P": "CASE-P",
    }  # fmt: skip


def test_what_a_case_normally_holds_stays_the_same(client, db_session, gear, pack):
    pack("CASE-A", open_case=True)
    pack("MIC-1", into_case="CASE-A")
    pack("IN-P", into_case="CASE-A")
    db_session.expire_all()
    assert db_session.get(Device, gear["ids"]["MIC-1"]).case_device_id is None
    assert db_session.get(Device, gear["ids"]["IN-P"]).case_device_id == gear["ids"]["CASE-P"]


def test_opening_a_case_that_is_already_out_is_fine(client, gear, pack):
    pack("CASE-A")
    again = pack("CASE-A", open_case=True)
    assert (again["result"], again["message_code"]) == ("packed", "case_opened")
    assert again["scanned_case"]["device_id"] == gear["ids"]["CASE-A"]
    assert pack("CASE-A")["result"] == "already_packed"


@pytest.mark.parametrize("code", ["MIC-1", "CP-CABLE"])
def test_only_a_case_can_be_opened(client, gear, pack, code):
    refused = pack(code, open_case=True)
    assert (refused["result"], refused["message_code"]) == ("rejected", "target_not_a_case")
    assert _where(client, gear) == {}


def test_scanning_something_again_moves_it_to_the_open_case(client, gear, pack):
    pack("CASE-A", open_case=True)
    pack("CASE-B", open_case=True)
    pack("MIC-1")
    moved = pack("MIC-1", into_case="CASE-A")
    assert (moved["result"], moved["message_code"], moved["warnings"]) == ("packed", "packed_in_case", [])
    pack("MIC-1", into_case="CASE-B")
    assert _where(client, gear)["MIC-1"] == "CASE-B"
    assert pack("MIC-1", into_case="CASE-B")["result"] == "already_packed"
    # The cases go along without being on the job's list, and aren't spare units.
    assert "Flight case" not in [item["product_name"] for item in moved["snapshot"]["reclaimable"]]
    line = next(line for line in moved["snapshot"]["lines"] if line["product_name"] == "Microphone") if moved["snapshot"]["lines"] else None
    assert line is None or line["packed"] == 1


def test_a_case_cannot_end_up_in_itself(client, gear, pack):
    pack("CASE-A", open_case=True)
    pack("CASE-B", into_case="CASE-A")
    refused = pack("CASE-A", into_case="CASE-B")
    assert (refused["result"], refused["message_code"]) == ("rejected", "move_into_itself")
    assert _move(client, gear, device_id=gear["ids"]["CASE-A"], to_case_id=gear["ids"]["CASE-B"]).status_code == 400
    # A scan of the open case itself changes nothing.
    assert pack("CASE-A", into_case="CASE-A")["result"] == "already_packed"


def test_an_unknown_open_case_does_not_lose_the_scan(client, gear, pack):
    # Taken offline, nothing could check the case.
    result = pack("MIC-1", into_case="NO-SUCH")
    assert result["result"] == "packed"
    assert result["message_params"]["case_not_used"] == "NO-SUCH"
    assert _where(client, gear) == {"MIC-1": None}


def test_a_device_scanned_before_its_prepacked_case_is_in_it(client, gear, pack):
    pack("IN-P")
    assert _where(client, gear) == {"IN-P": None}
    pack("CASE-P")
    assert _where(client, gear) == {"CASE-P": None, "IN-P": "CASE-P"}


def test_the_open_case_can_normally_be_inside_the_scanned_one(client, db_session, gear, pack):
    db_session.get(Device, gear["ids"]["CASE-A"]).case_device_id = gear["ids"]["CASE-B"]
    db_session.commit()
    pack("CASE-A", open_case=True)
    pack("CASE-B", into_case="CASE-A")
    assert _where(client, gear) == {"CASE-A": None, "CASE-B": "CASE-A"}


def test_units_without_devices_go_in_cases(client, gear, pack):
    pack("CASE-A", open_case=True)
    pack("CASE-B", open_case=True)
    pack("CP-CABLE", into_case="CASE-A", quantity=10)
    pack("CP-CABLE", into_case="CASE-A", quantity=5)
    pack("CP-CABLE", into_case="CASE-B", quantity=2)
    pack("CP-CABLE", quantity=3)
    assert _where(client, gear)["Cable"] == {"CASE-A": 15, "CASE-B": 2, None: 3}

    cable, ids = gear["cable"].id, gear["ids"]
    assert _move(client, gear, product_id=cable, quantity=4, from_case_id=ids["CASE-A"]).status_code == 200
    assert _move(client, gear, product_id=cable, from_case_id=ids["CASE-B"], to_case_id=ids["CASE-A"]).status_code == 200
    assert _where(client, gear)["Cable"] == {"CASE-A": 13, None: 7}
    too_many = _move(client, gear, product_id=cable, quantity=8, to_case_id=ids["CASE-A"])
    assert (too_many.status_code, too_many.json()["message_code"]) == (409, "case_units_too_many")


def test_a_quantity_given_later_goes_in_the_case_that_was_open_then(client, gear, pack):
    pack("CASE-A", open_case=True)
    scan_id = uuid4().hex
    assert pack("CP-CABLE", into_case="CASE-A", scan_id=scan_id)["result"] == "needs_quantity"
    assert pack("CP-CABLE", scan_id=scan_id, quantity=6)["result"] == "packed"
    assert _where(client, gear)["Cable"] == {"CASE-A": 6}


def test_scan_page_packs_devices_and_hired_gear_in_a_case(client, gear):
    def scan(code, action="job_out", **extra):
        response = client.post(SCAN, json={"scan_code": code, "action": action, "job_code": "CP-JOB", **extra})
        assert response.status_code == 200, response.text
        return response.json()

    assert scan("CASE-A", open_case=True)["scanned_case"]["asset_tag"] == "CASE-A"
    scan("MIC-1", into_case="CASE-A")
    scan("CP-RENT", "rental_job_out", into_case="CASE-A")
    scan("CP-RENT", "rental_job_out", into_case="CASE-A")
    assert _where(client, gear) == {"CASE-A": None, "MIC-1": "CASE-A", "Hired lamp": {"CASE-A": 2}}


def test_take_out_and_put_in_by_hand(client, gear, pack, realtime_events):
    pack("CASE-A", open_case=True)
    pack("MIC-1", into_case="CASE-A")
    mic, case = gear["ids"]["MIC-1"], gear["ids"]["CASE-A"]
    realtime_events.clear()
    assert _move(client, gear, device_id=mic).status_code == 200
    assert ("jobs.updated", {"entity": "job_case", "action": "move", "id": gear["job"].id}) in realtime_events
    assert _where(client, gear)["MIC-1"] is None
    assert _move(client, gear, device_id=mic, to_case_id=case).status_code == 200
    assert _where(client, gear)["MIC-1"] == "CASE-A"

    assert _move(client, gear, device_id=gear["ids"]["MIC-2"], to_case_id=case).json()["message_code"] == "device_not_on_job"
    assert _move(client, gear, device_id=mic, to_case_id=gear["ids"]["MIC-1"]).json()["message_code"] == "target_not_a_case"
    assert _move(client, gear, device_id=mic, to_case_id=gear["ids"]["CASE-B"]).json()["message_code"] == "case_not_on_job"
    assert _move(client, gear).status_code == 400


def _scan_in(client, code):
    response = client.post(SCAN, json={"scan_code": code, "action": "job_in"})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_case_back_in_brings_what_it_normally_holds_only(client, db_session, gear, pack):
    pack("CASE-P", open_case=True)
    pack("MIC-1", into_case="CASE-P")
    assert sorted(_scan_in(client, "CASE-P")["affected_device_ids"]) == sorted([gear["ids"]["CASE-P"], gear["ids"]["IN-P"]])
    db_session.expire_all()
    assert db_session.get(Device, gear["ids"]["MIC-1"]).current_job_id == gear["job"].id
    # What was in which case can still be seen after the job.
    _scan_in(client, "MIC-1")
    assert _where(client, gear)["MIC-1"] == "CASE-P"


def test_a_case_back_in_leaves_out_what_was_packed_in_another_case(client, gear, pack):
    pack("CASE-A", open_case=True)
    pack("CASE-P")
    pack("IN-P", into_case="CASE-A")
    assert _scan_in(client, "CASE-P")["affected_device_ids"] == [gear["ids"]["CASE-P"]]
    check_in = client.get(f"/api/v1/returns/jobs/{gear['job'].id}").json()
    group = next(group for group in check_in["groups"] if group["case_device_id"] == gear["ids"]["CASE-A"])
    assert {line["label"]: line["state"] for line in group["lines"]} == {"CASE-A": "out", "IN-P": "out"}


def test_gear_scanned_out_before_cases_were_stored_is_in_its_usual_case(client, db_session, gear, pack):
    pack("CASE-P")
    db_session.query(JobCaseItem).delete()
    db_session.commit()
    assert _where(client, gear) == {"CASE-P": None, "IN-P": "CASE-P"}
