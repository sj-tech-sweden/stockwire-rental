"""Return check-in: missing, damaged, consumed and partner returns, quarantine on
return, and closing a job with gear still out."""
from datetime import date

import pytest
from sqlalchemy import select

from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    Product,
    StockMovement,
    Zone,
)
from app.domain.jobs.models import Job, JobRequirement, ReturnException

SCAN_URL = "/api/v1/inventory/scan/process"
RETURNS = "/api/v1/returns"


@pytest.fixture()
def valkey(valkey_fake):
    return valkey_fake


def _product(db, sku, **extra):
    product = Product(sku=sku, name=f"Item {sku}", product_type=extra.pop("product_type", "equipment"), **extra)
    db.add(product)
    db.commit()
    return product


def _devices(db, product, *tags, case=None):
    devices = [
        Device(product_id=product.id, asset_tag=tag, status="available", case_device_id=case.id if case else None)
        for tag in tags
    ]
    db.add_all(devices)
    db.commit()
    return devices


def _job(db, code="RC-JOB", status="confirmed"):
    job = Job(job_code=code, start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), status=status)
    db.add(job)
    db.commit()
    return job


def _zone(db, code="RC-Z"):
    zone = Zone(name=f"Shelf {code}", code=code)
    db.add(zone)
    db.commit()
    return zone


def _scan(client, code, action, job_code="RC-JOB", **extra):
    response = client.post(SCAN_URL, json={"scan_code": code, "action": action, "job_code": job_code, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def _out(client, *codes, job_code="RC-JOB"):
    for code in codes:
        assert _scan(client, code, "job_out", job_code=job_code)["success"]


def _check_in(client, job_id):
    response = client.get(f"{RETURNS}/jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _exception(client, job_id, **payload):
    return client.post(f"{RETURNS}/jobs/{job_id}/exceptions", json=payload)


def _lines(view):
    return {line["label"]: line for group in view["groups"] for line in group["lines"]}


def _picked(db, job_id, product_id):
    db.expire_all()
    return db.scalar(
        select(JobRequirement.quantity_picked).where(
            JobRequirement.job_id == job_id, JobRequirement.product_id == product_id
        )
    )


def test_check_in_shows_expected_against_returned_grouped_by_case(client, db_session):
    case_product = _product(db_session, "RC-CASE", product_type="case")
    [case] = _devices(db_session, case_product, "RC-CASE-1")
    mic = _product(db_session, "RC-MIC")
    _devices(db_session, mic, "RC-MIC-1", "RC-MIC-2", case=case)
    cable = _product(db_session, "RC-CAB")
    _devices(db_session, cable, "RC-CAB-1")
    job = _job(db_session)
    _out(client, "RC-CASE-1", "RC-CAB-1")  # the case takes both mics with it

    view = _check_in(client, job.id)
    assert (view["expected_units"], view["returned_units"], view["outstanding_units"]) == (4, 0, 4)
    labels = [(group["label"], [line["label"] for line in group["lines"]]) for group in view["groups"]]
    assert labels == [
        ("Item RC-CASE RC-CASE-1", ["RC-CASE-1", "RC-MIC-1", "RC-MIC-2"]),
        (None, ["RC-CAB-1"]),
    ]

    _scan(client, "RC-CAB-1", "job_in")
    view = _check_in(client, job.id)
    assert (view["returned_units"], view["outstanding_units"]) == (1, 3)
    assert _lines(view)["RC-CAB-1"]["state"] == "returned"


def test_marking_a_device_missing_takes_it_off_the_job_and_out_of_stock(client, db_session):
    product = _product(db_session, "RC-DI")
    [device] = _devices(db_session, product, "RC-DI-1")
    job = _job(db_session)
    _out(client, "RC-DI-1")

    response = _exception(client, job.id, kind="missing", device_id=device.id, notes="Not in the truck")
    assert response.status_code == 200, response.text
    assert _lines(response.json())["RC-DI-1"]["state"] == "missing"

    db_session.expire_all()
    device = db_session.get(Device, device.id)
    assert (device.status, device.current_job_id) == ("missing", None)
    assert _picked(db_session, job.id, product.id) == 0
    last = db_session.scalars(select(StockMovement).where(StockMovement.device_id == device.id).order_by(StockMovement.id.desc())).first()
    assert (last.reason, last.from_job_id, last.to_status) == ("write_off", job.id, "missing")

    [follow_up] = client.get(f"{RETURNS}/follow-ups").json()
    assert (follow_up["kind"], follow_up["device_label"], follow_up["job_code"]) == ("missing", "RC-DI-1", "RC-JOB")


def test_a_missing_device_that_turns_up_is_found_by_scanning_it_in(client, db_session):
    product = _product(db_session, "RC-AMP")
    [device] = _devices(db_session, product, "RC-AMP-1")
    job = _job(db_session)
    _out(client, "RC-AMP-1")
    assert _exception(client, job.id, kind="missing", device_id=device.id).status_code == 200

    found = _scan(client, "RC-AMP-1", "job_in", job_code="")
    assert found["success"]
    assert found["message_code"] == "missing_found"

    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "available"
    assert client.get(f"{RETURNS}/follow-ups").json() == []
    row = db_session.scalar(select(ReturnException).where(ReturnException.device_id == device.id))
    assert row.resolution == "found"


def test_damaged_on_return_checks_the_device_in_and_opens_a_defect(client, db_session):
    product = _product(db_session, "RC-SPK")
    [device] = _devices(db_session, product, "RC-SPK-1")
    job = _job(db_session)
    _out(client, "RC-SPK-1")

    missing_title = _exception(client, job.id, kind="damaged", device_id=device.id)
    assert missing_title.status_code == 400

    response = _exception(
        client, job.id, kind="damaged", device_id=device.id, defect_title="Cone torn", defect_severity="high"
    )
    assert response.status_code == 200, response.text
    line = _lines(response.json())["RC-SPK-1"]
    assert (line["state"], line["damaged"]) == ("returned", True)

    db_session.expire_all()
    device = db_session.get(Device, device.id)
    assert (device.status, device.condition, device.current_job_id) == ("maintenance", "damaged", None)
    report = db_session.scalar(select(DefectReport).where(DefectReport.device_id == device.id))
    assert (report.title, report.severity) == ("Cone torn", "high")
    assert _picked(db_session, job.id, product.id) == 0


def test_a_device_must_have_gone_out_on_the_job(client, db_session):
    product = _product(db_session, "RC-X")
    [device] = _devices(db_session, product, "RC-X-1")
    job = _job(db_session)

    response = _exception(client, job.id, kind="missing", device_id=device.id)
    assert response.status_code == 409
    assert response.json()["message_code"] == "return_device_not_on_job"


def test_inspect_on_return_sends_devices_to_quarantine_until_checked(client, db_session):
    product = _product(db_session, "RC-PAT", inspect_on_return=True)
    [device] = _devices(db_session, product, "RC-PAT-1")
    _job(db_session)
    _out(client, "RC-PAT-1")
    _scan(client, "RC-PAT-1", "job_in")

    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "quarantine"
    # Quarantine is not rentable: it can't go out again before the check.
    other = _job(db_session, "RC-JOB-2")
    response = client.post(SCAN_URL, json={"scan_code": "RC-PAT-1", "action": "job_out", "job_code": other.job_code})
    assert response.status_code == 409

    released = client.post(f"{RETURNS}/devices/{device.id}/release-quarantine", json={"check_type": "pat_test"})
    assert released.status_code == 204, released.text
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "available"
    check = db_session.scalar(select(DeviceMaintenance).where(DeviceMaintenance.device_id == device.id))
    assert (check.maintenance_type, check.status) == ("pat_test", "completed")

    again = client.post(f"{RETURNS}/devices/{device.id}/release-quarantine", json={})
    assert again.status_code == 409


def test_quarantined_and_closed_job_devices_are_not_available(client, db_session):
    product = _product(db_session, "RC-Q")
    _devices(db_session, product, "RC-Q-1", "RC-Q-2", "RC-Q-3")
    _job(db_session)
    db_session.scalar(select(Device).where(Device.asset_tag == "RC-Q-2")).status = "quarantine"
    db_session.commit()
    _out(client, "RC-Q-3")
    job = db_session.scalar(select(Job).where(Job.job_code == "RC-JOB"))
    assert client.post(f"{RETURNS}/jobs/{job.id}/close", json={"outstanding": "return_later"}).status_code == 200

    db_session.expire_all()
    [row] = calculate_product_availability(db_session, [product.id], date(2027, 1, 10), date(2027, 1, 12))
    # Only RC-Q-1: RC-Q-2 is in quarantine and RC-Q-3 is still out on a closed job.
    assert row["available_quantity"] == 1


def test_bulk_lines_can_be_marked_consumed_or_missing(client, db_session):
    shelf = _zone(db_session)
    tape = _product(db_session, "RC-TAPE", product_type="consumable", tracking_mode="bulk")
    cable = _product(db_session, "RC-XLR", tracking_mode="bulk")
    job = _job(db_session)
    for product, quantity in ((tape, 10), (cable, 20)):
        received = client.post(
            f"/api/v1/inventory/products/{product.id}/stock/receive", json={"zone_id": shelf.id, "quantity": 50}
        )
        assert received.status_code == 200, received.text
        assert _scan(client, product.sku, "job_out", quantity=quantity)["success"]

    assert _exception(client, job.id, kind="consumed", product_id=cable.id, quantity=1).json()["message_code"] == (
        "product_not_consumable"
    )
    assert _exception(client, job.id, kind="consumed", product_id=tape.id, quantity=11).status_code == 409

    assert _exception(client, job.id, kind="consumed", product_id=tape.id, quantity=4).status_code == 200
    assert _scan(client, "RC-XLR", "job_in", quantity=18)["success"]
    view = _exception(client, job.id, kind="missing", product_id=cable.id, quantity=2).json()

    lines = {line["product_id"]: line for line in view["product_lines"]}
    assert (lines[tape.id]["kind"], lines[tape.id]["consumed_quantity"], lines[tape.id]["outstanding_quantity"]) == (
        "consumable",
        4,
        6,
    )
    assert (lines[cable.id]["returned_quantity"], lines[cable.id]["missing_quantity"], lines[cable.id]["outstanding_quantity"]) == (
        18,
        2,
        0,
    )
    stock = client.get(f"/api/v1/inventory/products/{cable.id}/stock").json()
    assert (stock["on_hand"], stock["out"]) == (48, 0)
    assert _picked(db_session, job.id, cable.id) == 0


def test_sub_rented_units_can_go_back_to_the_partner_from_the_job(client, db_session):
    rental = _product(db_session, "RC-RENT", is_rental_product=True)
    job = _job(db_session)
    for _ in range(3):
        assert _scan(client, "RC-RENT", "rental_receive")["success"]
    for _ in range(3):
        assert _scan(client, "RC-RENT", "rental_job_out")["success"]

    response = _exception(client, job.id, kind="partner_return", product_id=rental.id, quantity=2)
    assert response.status_code == 200, response.text
    [line] = response.json()["product_lines"]
    assert (line["kind"], line["partner_returned_quantity"], line["outstanding_quantity"]) == ("subrental", 2, 1)
    db_session.expire_all()
    # They never came back to the warehouse, so units on hand do not change.
    assert db_session.get(Product, rental.id).rental_on_hand == 0
    assert _picked(db_session, job.id, rental.id) == 1

    not_rental = _product(db_session, "RC-OWN", tracking_mode="bulk")
    assert _exception(client, job.id, kind="partner_return", product_id=not_rental.id, quantity=1).status_code in (400, 409)


def test_a_job_with_gear_out_cannot_be_completed_without_a_choice(client, db_session):
    product = _product(db_session, "RC-LED")
    _devices(db_session, product, "RC-LED-1", "RC-LED-2")
    job = _job(db_session)
    _out(client, "RC-LED-1", "RC-LED-2")
    _scan(client, "RC-LED-1", "job_in")

    response = client.put(f"/api/v1/jobs/{job.id}", json={"status": "completed"})
    assert response.status_code == 409
    assert response.json()["message_code"] == "job_items_outstanding"
    assert response.json()["message_params"]["count"] == 1
    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "in_progress"

    no_choice = client.post(f"{RETURNS}/jobs/{job.id}/close", json={"status": "completed"})
    assert no_choice.status_code == 409


def test_closing_with_mark_missing_writes_off_what_is_out(client, db_session):
    shelf = _zone(db_session)
    product = _product(db_session, "RC-MM")
    [device] = _devices(db_session, product, "RC-MM-1")
    tape = _product(db_session, "RC-MM-TAPE", product_type="consumable", tracking_mode="bulk")
    job = _job(db_session)
    client.post(f"/api/v1/inventory/products/{tape.id}/stock/receive", json={"zone_id": shelf.id, "quantity": 5})
    _out(client, "RC-MM-1")
    assert _scan(client, "RC-MM-TAPE", "job_out", quantity=5)["success"]

    response = client.post(f"{RETURNS}/jobs/{job.id}/close", json={"status": "completed", "outstanding": "mark_missing"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "completed"

    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "missing"
    view = _check_in(client, job.id)
    assert view["outstanding_units"] == 0
    [tape_line] = view["product_lines"]
    # A consumable that did not come back was used up, not lost.
    assert tape_line["consumed_quantity"] == 5
    assert [row["kind"] for row in client.get(f"{RETURNS}/follow-ups").json()] == ["missing"]


def test_closing_with_return_later_keeps_gear_out_on_the_follow_up_list(client, db_session):
    product = _product(db_session, "RC-RL")
    [device] = _devices(db_session, product, "RC-RL-1")
    job = _job(db_session)
    _out(client, "RC-RL-1")

    response = client.post(f"{RETURNS}/jobs/{job.id}/close", json={"status": "completed", "outstanding": "return_later"})
    assert response.status_code == 200, response.text

    db_session.expire_all()
    assert (db_session.get(Device, device.id).status, db_session.get(Device, device.id).current_job_id) == ("in_use", job.id)
    [follow_up] = client.get(f"{RETURNS}/follow-ups").json()
    assert follow_up["kind"] == "return_later"
    assert _lines(_check_in(client, job.id))["RC-RL-1"]["expected_later"] is True

    # It comes back later: the follow-up closes on the return scan.
    _scan(client, "RC-RL-1", "job_in")
    assert client.get(f"{RETURNS}/follow-ups").json() == []


def test_writing_off_a_follow_up_retires_a_missing_device(client, db_session):
    product = _product(db_session, "RC-WO")
    [device] = _devices(db_session, product, "RC-WO-1")
    job = _job(db_session)
    _out(client, "RC-WO-1")
    _exception(client, job.id, kind="missing", device_id=device.id)
    [follow_up] = client.get(f"{RETURNS}/follow-ups").json()

    response = client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/write-off")
    assert response.status_code == 200, response.text
    assert response.json()["resolution"] == "written_off"
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "retired"
    assert client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/write-off").status_code == 409


def test_a_job_with_nothing_out_completes_as_before(client, db_session):
    job = _job(db_session)
    response = client.put(f"/api/v1/jobs/{job.id}", json={"status": "completed"})
    assert response.status_code == 200, response.text


def test_a_return_session_scans_gear_back_in(client, db_session, valkey):
    product = _product(db_session, "RC-RS")
    _devices(db_session, product, "RC-RS-1", "RC-RS-2")
    job = _job(db_session)
    _out(client, "RC-RS-1", "RC-RS-2")

    opened = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session", params={"mode": "return"})
    assert opened.status_code == 200, opened.text
    snapshot = opened.json()
    assert snapshot["session"]["mode"] == "return"
    assert (snapshot["units_needed"], snapshot["units_packed"]) == (2, 0)
    # A packing session for the same job is a separate session.
    pack = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session").json()
    assert pack["session"]["id"] != snapshot["session"]["id"]

    response = client.post(
        f"/api/v1/warehouse/packing/sessions/{snapshot['session']['id']}/scans",
        json={"scan_id": "return-scan-0001", "scan_code": "RC-RS-1", "client_id": "phone-a"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"] == "packed"
    assert (body["snapshot"]["units_needed"], body["snapshot"]["units_packed"]) == (2, 1)
    db_session.expire_all()
    assert db_session.scalar(select(Device).where(Device.asset_tag == "RC-RS-1")).current_job_id is None


def test_product_setting_inspect_on_return_round_trips(client, db_session):
    product = _product(db_session, "RC-SET")
    response = client.put(f"/api/v1/inventory/products/{product.id}", json={"inspect_on_return": True})
    assert response.status_code == 200, response.text
    assert response.json()["inspect_on_return"] is True


def test_a_written_off_device_still_counts_as_missing_on_the_job(client, db_session):
    product = _product(db_session, "RC-WO2")
    [device] = _devices(db_session, product, "RC-WO2-1")
    job = _job(db_session)
    _out(client, "RC-WO2-1")
    _exception(client, job.id, kind="missing", device_id=device.id)
    [follow_up] = client.get(f"{RETURNS}/follow-ups").json()
    client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/write-off")

    view = _check_in(client, job.id)
    assert _lines(view)["RC-WO2-1"]["state"] == "missing"
    assert view["returned_units"] == 0


def test_a_device_set_missing_by_hand_is_not_brought_back_by_a_failed_scan(client, db_session):
    product = _product(db_session, "RC-HAND")
    [device] = _devices(db_session, product, "RC-HAND-1")
    device.status = "missing"
    db_session.commit()

    response = client.post(SCAN_URL, json={"scan_code": "RC-HAND-1", "action": "job_in", "job_code": ""})
    assert response.status_code == 409
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "missing"
    assert db_session.scalar(select(StockMovement).where(StockMovement.device_id == device.id)) is None


def test_missing_units_stay_on_the_follow_up_list_and_can_be_found(client, db_session):
    shelf = _zone(db_session)
    tape = _product(db_session, "RC-FT", product_type="consumable", tracking_mode="bulk")
    job = _job(db_session)
    client.post(f"/api/v1/inventory/products/{tape.id}/stock/receive", json={"zone_id": shelf.id, "quantity": 10})
    assert _scan(client, "RC-FT", "job_out", quantity=10)["success"]
    assert _exception(client, job.id, kind="missing", product_id=tape.id, quantity=2).status_code == 200
    # Using up the rest must not close the missing follow-up.
    assert _exception(client, job.id, kind="consumed", product_id=tape.id, quantity=8).status_code == 200
    [follow_up] = client.get(f"{RETURNS}/follow-ups").json()
    assert (follow_up["kind"], follow_up["quantity"]) == ("missing", 2)

    assert client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/found", json={"quantity": 3}).status_code == 400
    found = client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/found", json={"quantity": 1})
    assert found.status_code == 200, found.text
    assert found.json()["quantity"] == 1
    found = client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/found", json={"quantity": 1})
    assert found.json()["resolution"] == "found"
    stock = client.get(f"/api/v1/inventory/products/{tape.id}/stock").json()
    assert (stock["on_hand"], stock["out"]) == (2, 0)
    assert client.get(f"{RETURNS}/follow-ups").json() == []


def test_a_job_with_open_follow_ups_cannot_be_deleted(client, db_session):
    product = _product(db_session, "RC-DEL")
    [device] = _devices(db_session, product, "RC-DEL-1")
    job = _job(db_session)
    _out(client, "RC-DEL-1")
    _exception(client, job.id, kind="missing", device_id=device.id)

    response = client.delete(f"/api/v1/jobs/{job.id}")
    assert response.status_code == 409


def test_undoing_a_close_warns_that_the_gear_stays_missing(client, db_session):
    from app.domain.history.models import EntityEditHistory

    product = _product(db_session, "RC-UNDO")
    _devices(db_session, product, "RC-UNDO-1")
    job = _job(db_session)
    _out(client, "RC-UNDO-1")
    client.post(f"{RETURNS}/jobs/{job.id}/close", json={"outstanding": "mark_missing"})

    db_session.expire_all()
    entry = db_session.scalars(
        select(EntityEditHistory)
        .where(EntityEditHistory.entity_type == "job", EntityEditHistory.entity_id == job.id)
        .order_by(EntityEditHistory.id)
    ).all()[-1]
    assert entry.reversible is False
    assert "gear marked missing (not undone)" in entry.side_effects_json


def test_a_packing_display_ignores_a_check_in_session(client, db_session, valkey):
    from app.domain.warehouse.displays import active_packing_session
    from app.domain.warehouse.models import Display

    job = _job(db_session)
    pack = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session").json()
    client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session", params={"mode": "return"})
    display = Display(name="TV", token_hash="x" * 64, mode="packing", job_id=job.id, layout=[], options={})
    db_session.add(display)
    db_session.commit()

    assert active_packing_session(db_session, display).id == pack["session"]["id"]


def test_a_missing_item_can_be_charged_to_the_customer_at_replace_cost(client, db_session):
    from decimal import Decimal

    from app.domain.finance.models import FinancialTransaction

    product = _product(db_session, "RC-CB", replace_cost=Decimal("1250.00"))
    [device] = _devices(db_session, product, "RC-CB-1")
    job = _job(db_session)
    _out(client, "RC-CB-1")
    view = _exception(client, job.id, kind="missing", device_id=device.id).json()
    [row] = view["exceptions"]
    assert (row["chargeable"], row["suggested_charge"]) == (True, "1250.00")

    charged = client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={})
    assert charged.status_code == 200, charged.text
    body = charged.json()
    assert (body["charge_amount"], body["charge_status"]) == ("1250.00", "pending")
    tx = db_session.get(FinancialTransaction, body["charge_transaction_id"])
    assert (tx.job_id, tx.transaction_type) == (job.id, "charge_back")

    assert client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={}).status_code == 409

    # Found again before it was billed: the charge no longer applies.
    _scan(client, "RC-CB-1", "job_in", job_code="")
    db_session.expire_all()
    assert db_session.get(FinancialTransaction, tx.id).status == "cancelled"


def test_a_charge_back_needs_an_amount_without_replace_cost(client, db_session):
    product = _product(db_session, "RC-CB2")
    [device] = _devices(db_session, product, "RC-CB2-1")
    job = _job(db_session)
    _out(client, "RC-CB2-1")
    [row] = _exception(
        client, job.id, kind="damaged", device_id=device.id, defect_title="Dented"
    ).json()["exceptions"]

    refused = client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={})
    assert refused.status_code == 400
    assert refused.json()["message_code"] == "charge_back_amount_required"
    charged = client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={"amount": "300"})
    assert charged.json()["charge_amount"] == "300.00"


def test_overdue_follow_ups_remind_the_job_owner_once(client, one_admin, db_session, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.domain.jobs import returns as job_returns

    sent = []
    monkeypatch.setattr(
        "app.domain.notifications.service.send_notification", lambda db, payload: sent.append(payload) or []
    )
    product = _product(db_session, "RC-REM")
    [device] = _devices(db_session, product, "RC-REM-1")
    job = _job(db_session)
    _out(client, "RC-REM-1")
    _exception(client, job.id, kind="missing", device_id=device.id)

    assert client.put(f"{RETURNS}/settings", json={"follow_up_days": 3}).json() == {"follow_up_days": 3}
    db_session.expire_all()
    now = datetime.now(UTC)
    assert job_returns.send_overdue_reminders(db_session, now + timedelta(days=2)) == 0
    assert job_returns.send_overdue_reminders(db_session, now + timedelta(days=4)) == 1
    db_session.commit()
    assert job_returns.send_overdue_reminders(db_session, now + timedelta(days=5)) == 0

    [payload] = sent  # no owner on the job: goes to the admins (one in the test DB)
    assert payload["template_key"] == "returns.follow_up_overdue"
    assert payload["context"]["missing_items"] == "Item RC-REM RC-REM-1"

    assert client.put(f"{RETURNS}/settings", json={"follow_up_days": 0}).status_code == 200
    db_session.expire_all()
    assert job_returns.get_settings(db_session) == {"follow_up_days": 0}


def test_finding_some_missing_units_lowers_the_pending_charge(client, db_session):
    from decimal import Decimal

    from app.domain.finance.models import FinancialTransaction

    shelf = _zone(db_session)
    cable = _product(db_session, "RC-PF", tracking_mode="bulk", replace_cost=Decimal("50"))
    job = _job(db_session)
    client.post(f"/api/v1/inventory/products/{cable.id}/stock/receive", json={"zone_id": shelf.id, "quantity": 10})
    assert _scan(client, "RC-PF", "job_out", quantity=10)["success"]
    [row] = _exception(client, job.id, kind="missing", product_id=cable.id, quantity=10).json()["exceptions"]
    charged = client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={}).json()
    assert charged["charge_amount"] == "500.00"

    client.post(f"{RETURNS}/follow-ups/{row['id']}/found", json={"quantity": 8})
    db_session.expire_all()
    tx = db_session.get(FinancialTransaction, charged["charge_transaction_id"])
    assert (tx.amount, tx.status) == (Decimal("100.00"), "pending")


def test_a_found_item_cannot_be_charged(client, db_session):
    from decimal import Decimal

    product = _product(db_session, "RC-FC", replace_cost=Decimal("10"))
    [device] = _devices(db_session, product, "RC-FC-1")
    job = _job(db_session)
    _out(client, "RC-FC-1")
    [row] = _exception(client, job.id, kind="missing", device_id=device.id).json()["exceptions"]
    _scan(client, "RC-FC-1", "job_in", job_code="")

    refused = client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={})
    assert refused.status_code == 409
    assert _check_in(client, job.id)["exceptions"][0]["chargeable"] is False


def test_writing_off_an_expected_later_device_closes_it_for_good(client, db_session):
    product = _product(db_session, "RC-WL")
    [device] = _devices(db_session, product, "RC-WL-1")
    job = _job(db_session)
    _out(client, "RC-WL-1")
    client.post(f"{RETURNS}/jobs/{job.id}/close", json={"outstanding": "return_later"})
    [follow_up] = client.get(f"{RETURNS}/follow-ups").json()

    response = client.post(f"{RETURNS}/follow-ups/{follow_up['id']}/write-off")
    assert response.json()["resolution"] == "written_off"
    assert client.get(f"{RETURNS}/follow-ups").json() == []
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "retired"
    assert _lines(_check_in(client, job.id))["RC-WL-1"]["state"] == "missing"


def test_setting_a_missing_device_back_by_hand_closes_its_follow_up_and_charge(client, db_session):
    from decimal import Decimal

    from app.domain.finance.models import FinancialTransaction

    product = _product(db_session, "RC-MAN", replace_cost=Decimal("80"))
    [device] = _devices(db_session, product, "RC-MAN-1")
    job = _job(db_session)
    _out(client, "RC-MAN-1")
    [row] = _exception(client, job.id, kind="missing", device_id=device.id).json()["exceptions"]
    charged = client.post(f"{RETURNS}/exceptions/{row['id']}/charge-back", json={}).json()

    response = client.put(f"/api/v1/inventory/devices/{device.id}", json={"status": "available"})
    assert response.status_code == 200, response.text
    assert client.get(f"{RETURNS}/follow-ups").json() == []
    db_session.expire_all()
    assert db_session.get(FinancialTransaction, charged["charge_transaction_id"]).status == "cancelled"


def test_a_reminder_is_not_sent_again_when_sending_fails(client, one_admin, db_session, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.domain.jobs import returns as job_returns

    calls = []

    def failing_send(db, payload):
        calls.append(payload)
        raise RuntimeError("smtp down")

    monkeypatch.setattr("app.domain.notifications.service.send_notification", failing_send)
    product = _product(db_session, "RC-FAIL")
    [device] = _devices(db_session, product, "RC-FAIL-1")
    job = _job(db_session)
    _out(client, "RC-FAIL-1")
    _exception(client, job.id, kind="missing", device_id=device.id)

    later = datetime.now(UTC) + timedelta(days=30)
    assert job_returns.send_overdue_reminders(db_session, later) == 1
    assert job_returns.send_overdue_reminders(db_session, later) == 0
    assert len(calls) == 1
