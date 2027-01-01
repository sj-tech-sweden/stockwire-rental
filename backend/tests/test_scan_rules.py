"""Job scan-out / scan-in rules: device status, double scans, cases and events."""
from datetime import date

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.domain.cases.engine import case_devices_for
from app.domain.inventory import scan_audit
from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import Job, JobRequirement

SCAN_URL = "/api/v1/inventory/scan/process"


def _seed(db):
    product = Product(sku="SR-CAB", name="Cable", product_type="equipment")
    case = Product(sku="SR-CASE", name="Cable case", product_type="case")
    db.add_all([product, case])
    db.flush()
    jobs = []
    for code in ("SR-A", "SR-B"):
        job = Job(job_code=code, start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), status="confirmed")
        db.add(job)
        db.flush()
        db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=3, quantity_picked=0, source="manual"))
        jobs.append(job)
    db.commit()
    return product, case, jobs


def _device(db, product, tag, **extra):
    device = Device(product_id=product.id, asset_tag=tag, status=extra.pop("status", "available"), **extra)
    db.add(device)
    db.commit()
    return device


def _scan(client, code, action, job_code=None):
    return client.post(SCAN_URL, json={"scan_code": code, "action": action, "job_code": job_code})


def _picked(db, job, product):
    db.expire_all()
    return db.query(JobRequirement).filter_by(job_id=job.id, product_id=product.id).one().quantity_picked


def test_device_out_on_another_job_cannot_be_scanned_out(client, db_session):
    product, _case, (job_a, job_b) = _seed(db_session)
    _device(db_session, product, "SR-1")
    assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]

    response = _scan(client, "SR-1", "job_out", "SR-B")

    assert response.status_code == 409
    assert response.json()["detail"] == "SR-1 is out on job SR-A"
    # Clients translate the error from its code and params; detail stays English.
    assert response.json()["message_code"] == "device_out_on_job"
    assert response.json()["message_params"] == {"device": "SR-1", "job": "SR-A", "jobs_overlap": True}
    assert _picked(db_session, job_a, product) == 1
    assert _picked(db_session, job_b, product) == 0


def test_device_in_maintenance_cannot_be_scanned_out(client, db_session):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-M", status="maintenance")

    response = _scan(client, "SR-M", "job_out", "SR-A")

    assert response.status_code == 409
    assert response.json()["detail"] == "SR-M is in maintenance"
    assert response.json()["message_code"] == "device_in_maintenance"
    assert response.json()["message_params"] == {"device": "SR-M"}


def test_scan_history_keeps_the_message_code(client, db_session):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-H")
    assert _scan(client, "SR-H", "job_out", "SR-A").json()["success"]
    assert _scan(client, "SR-H", "job_out", "SR-B").status_code == 409

    rows = client.get("/api/v1/inventory/audit").json()

    by_success = {row["success"]: row for row in rows if row["scan_code"] == "SR-H"}
    assert by_success[True]["message_code"] == "scanned_out"
    assert by_success[True]["message_params"] == {"job": "SR-A"}
    assert by_success[False]["message_code"] == "device_out_on_job"
    assert by_success[False]["message_params"] == {"device": "SR-H", "job": "SR-A", "jobs_overlap": True}


def test_reserved_device_can_be_scanned_out(client, db_session):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-R", status="reserved")
    assert _scan(client, "SR-R", "job_out", "SR-A").json()["success"]


def test_second_scan_in_does_not_lower_the_picked_count_again(client, db_session):
    product, _case, (job_a, _job_b) = _seed(db_session)
    _device(db_session, product, "SR-1")
    _device(db_session, product, "SR-2")
    assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]
    assert _scan(client, "SR-2", "job_out", "SR-A").json()["success"]
    assert _scan(client, "SR-1", "job_in", "SR-A").json()["success"]

    again = _scan(client, "SR-1", "job_in", "SR-A")

    assert again.status_code == 409
    assert again.json()["detail"] == "SR-1 is not scanned out"
    assert _picked(db_session, job_a, product) == 1


def test_scan_in_counts_against_the_job_the_device_went_out_on(client, db_session):
    product, _case, (job_a, job_b) = _seed(db_session)
    _device(db_session, product, "SR-1")
    assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]

    # Global check-in (no job) and a scan-in under the wrong job both reach job A.
    response = _scan(client, "SR-1", "job_in")
    assert response.status_code == 200 and response.json()["success"], response.text
    assert _picked(db_session, job_a, product) == 0
    assert _picked(db_session, job_b, product) == 0

    assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]
    assert _scan(client, "SR-1", "job_in", "SR-B").json()["success"]
    assert _picked(db_session, job_a, product) == 0


@pytest.mark.parametrize(
    ("status", "code"),
    [
        ("quarantine", "device_in_quarantine"),
        ("in_transit", "device_in_transit"),
        ("missing", "device_missing"),
        ("retired", "device_retired"),
        ("sold", "device_sold"),
    ],
)
def test_a_refused_scan_out_says_what_state_the_device_is_in(client, db_session, status, code):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-S", status=status)

    response = _scan(client, "SR-S", "job_out", "SR-A")

    assert response.status_code == 409
    assert response.json()["message_code"] == code
    assert response.json()["message_params"] == {"device": "SR-S"}


def test_scan_in_leaves_a_device_in_maintenance_alone(client, db_session):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-M", status="maintenance")

    response = _scan(client, "SR-M", "job_in", "SR-A")

    assert response.status_code == 409
    db_session.expire_all()
    assert db_session.query(Device).filter_by(asset_tag="SR-M").one().status == "maintenance"


def test_case_scan_out_skips_contents_that_are_already_out(client, db_session):
    product, case, (job_a, _job_b) = _seed(db_session)
    case_device = _device(db_session, case, "SR-CASE-1")
    _device(db_session, product, "SR-IN-1", case_device_id=case_device.id)
    _device(db_session, product, "SR-IN-2", case_device_id=case_device.id)
    _device(db_session, product, "SR-IN-3", case_device_id=case_device.id, status="maintenance")
    assert _scan(client, "SR-IN-1", "job_out", "SR-A").json()["success"]

    response = _scan(client, "SR-CASE-1", "job_out", "SR-A")

    assert response.status_code == 200 and response.json()["success"], response.text
    assert "2 inside skipped" in response.json()["message"]
    # Clients translate the message from its code and params.
    assert response.json()["message_code"] == "case_scanned_out"
    assert response.json()["message_params"] == {"job": "SR-A", "skipped": 2}
    assert _picked(db_session, job_a, product) == 2
    db_session.expire_all()
    assert db_session.query(Device).filter_by(asset_tag="SR-IN-3").one().status == "maintenance"


def test_case_scan_out_includes_cases_inside_the_case(client, db_session):
    product, case, (job_a, _job_b) = _seed(db_session)
    outer = _device(db_session, case, "SR-OUTER")
    inner = _device(db_session, case, "SR-INNER", case_device_id=outer.id)
    _device(db_session, product, "SR-DEEP", case_device_id=inner.id)

    response = _scan(client, "SR-OUTER", "job_out", "SR-A")

    assert response.status_code == 200 and response.json()["success"], response.text
    assert _picked(db_session, job_a, product) == 1
    db_session.expire_all()
    assert db_session.query(Device).filter_by(asset_tag="SR-DEEP").one().status == "in_use"


def test_case_suggestions_skip_cases_in_maintenance_and_prefer_cases_in_store(client, db_session):
    _product, case, _jobs = _seed(db_session)
    _device(db_session, case, "SR-C1", status="maintenance")
    _device(db_session, case, "SR-C2", status="in_use")
    assert [d.asset_tag for d in case_devices_for(db_session, case.id)] == ["SR-C2"]
    _device(db_session, case, "SR-C3")
    assert [d.asset_tag for d in case_devices_for(db_session, case.id)] == ["SR-C3"]


def test_scan_event_is_sent_after_the_scan_is_committed(client, db_session, monkeypatch):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-1")
    order = []

    def on_commit(session):
        order.append("commit")

    monkeypatch.setattr(
        scan_audit,
        "emit_realtime_event",
        lambda topic, payload=None, rooms=None: order.append(topic) if topic == "inventory.scan" else None,
    )
    event.listen(Session, "after_commit", on_commit, insert=True)
    try:
        assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]
    finally:
        event.remove(Session, "after_commit", on_commit)

    # A client refetching on this event must not read the state from before the scan.
    assert "inventory.scan" in order
    assert "commit" in order[: order.index("inventory.scan")]


def test_packing_a_device_out_on_another_job_is_rejected_not_already_packed(client, db_session, valkey_fake):
    product, _case, (_job_a, job_b) = _seed(db_session)
    _device(db_session, product, "SR-1")
    assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]
    session = client.post(f"/api/v1/warehouse/packing/jobs/{job_b.id}/session").json()["session"]

    response = client.post(
        f"/api/v1/warehouse/packing/sessions/{session['id']}/scans",
        json={"scan_id": "scan-rules-0001", "scan_code": "SR-1", "client_id": "phone-a"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["result"] == "rejected"
    assert response.json()["message"] == "SR-1 is out on job SR-A"


def test_job_scans_report_every_device_they_changed(client, db_session, valkey_fake):
    product, case, (job_a, _job_b) = _seed(db_session)
    case_device = _device(db_session, case, "SR-CASE-1")
    inside = _device(db_session, product, "SR-IN-1", case_device_id=case_device.id)

    out = _scan(client, "SR-CASE-1", "job_out", "SR-A").json()
    assert sorted(out["affected_device_ids"]) == sorted([case_device.id, inside.id])

    back = _scan(client, "SR-CASE-1", "job_in", "SR-A").json()
    assert sorted(back["affected_device_ids"]) == sorted([case_device.id, inside.id])

    session = client.post(f"/api/v1/warehouse/packing/jobs/{job_a.id}/session").json()["session"]
    packed = client.post(
        f"/api/v1/warehouse/packing/sessions/{session['id']}/scans",
        json={"scan_id": "scan-rules-ids-01", "scan_code": "SR-CASE-1", "client_id": "phone-a"},
    ).json()
    assert sorted(packed["device_ids"]) == sorted([case_device.id, inside.id])


def test_scan_event_lists_the_case_contents(client, db_session, realtime_events):
    product, case, _jobs = _seed(db_session)
    case_device = _device(db_session, case, "SR-CASE-1")
    inside = _device(db_session, product, "SR-IN-1", case_device_id=case_device.id)
    events = realtime_events

    assert _scan(client, "SR-CASE-1", "job_out", "SR-A").json()["success"]

    scan_events = [payload for topic, payload in events if topic == "inventory.scan"]
    assert len(scan_events) == 1
    assert sorted(scan_events[0]["device_ids"]) == sorted([case_device.id, inside.id])


def test_devices_and_requirements_can_be_fetched_for_just_what_changed(client, db_session):
    product, _case, (_job_a, job_b) = _seed(db_session)
    first = _device(db_session, product, "SR-1")
    _device(db_session, product, "SR-2")
    third = _device(db_session, product, "SR-3")

    devices = client.get("/api/v1/inventory/devices", params={"ids": f"{first.id},{third.id}"}).json()["items"]
    assert sorted(d["id"] for d in devices) == sorted([first.id, third.id])

    rows = client.get("/api/v1/jobs/requirements", params={"job_id": job_b.id}).json()
    assert {row["job_id"] for row in rows} == {job_b.id}


def test_audit_log_returns_only_newer_rows(client, db_session):
    product, _case, _jobs = _seed(db_session)
    for index in range(5):
        _device(db_session, product, f"SR-{index}")
        assert _scan(client, f"SR-{index}", "job_out", "SR-A").json()["success"]
    latest = client.get("/api/v1/inventory/audit", params={"limit": 100}).json()
    assert [row["job_code"] for row in latest[:5]] == ["SR-A"] * 5
    newest_id = latest[1]["id"]

    newer = client.get("/api/v1/inventory/audit", params={"limit": 100, "after_id": newest_id}).json()
    assert [row["id"] for row in newer] == [latest[0]["id"]]



def test_audit_log_loads_referenced_rows_in_batches(client, db_session):
    _seed(db_session)
    for index in range(8):
        product = Product(sku=f"SR-P{index}", name=f"Product {index}", product_type="equipment")
        db_session.add(product)
        db_session.commit()
        _device(db_session, product, f"SR-B{index}")
        assert _scan(client, f"SR-B{index}", "job_out", "SR-A").json()["success"]
    statements = []

    def count(conn, cursor, statement, *args):
        statements.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        rows = client.get("/api/v1/inventory/audit", params={"limit": 100}).json()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert {row["product_name"] for row in rows[:8]} == {f"Product {i}" for i in range(8)}
    # Auth, the log rows and one query per referenced table, not one per row.
    assert len(statements) <= 6, statements


def test_case_scan_in_announces_every_job_whose_count_changed(client, db_session, realtime_events):
    product, case, (job_a, job_b) = _seed(db_session)
    case_device = _device(db_session, case, "SR-CASE-1")
    in_a = _device(db_session, product, "SR-IN-A")
    in_b = _device(db_session, product, "SR-IN-B")
    assert _scan(client, "SR-CASE-1", "job_out", "SR-A").json()["success"]
    assert _scan(client, "SR-IN-A", "job_out", "SR-A").json()["success"]
    assert _scan(client, "SR-IN-B", "job_out", "SR-B").json()["success"]
    # Both devices end up packed in the case while out on different jobs.
    db_session.expire_all()
    for device in (in_a, in_b):
        db_session.get(Device, device.id).case_device_id = case_device.id
    db_session.commit()
    realtime_events.clear()
    events = realtime_events

    response = _scan(client, "SR-CASE-1", "job_in", "SR-A").json()

    assert response["success"], response
    assert response["affected_job_ids"] == sorted([job_a.id, job_b.id])
    job_events = sorted(payload["id"] for topic, payload in events if topic == "jobs.updated")
    assert job_events == sorted([job_a.id, job_b.id])
    assert _picked(db_session, job_b, product) == 0


def test_products_can_be_fetched_by_id(client, db_session):
    product, _case, _jobs = _seed(db_session)
    items = client.get("/api/v1/inventory/products", params={"ids": str(product.id)}).json()["items"]
    assert [item["id"] for item in items] == [product.id]


def test_a_code_shared_by_several_devices_is_refused_not_guessed(client, db_session):
    product, case, (job_a, _job_b) = _seed(db_session)
    first = _device(db_session, product, "SR-1", serial_number="0001")
    second = _device(db_session, case, "SR-2", serial_number="0001")

    response = _scan(client, "0001", "job_out", "SR-A").json()

    assert response["success"] is False
    assert "SR-1" in response["message"] and "SR-2" in response["message"]
    assert [(c["device_id"], c["asset_tag"], c["product_name"], c["status"]) for c in response["candidates"]] == [
        (first.id, "SR-1", "Cable", "available"),
        (second.id, "SR-2", "Cable case", "available"),
    ]
    db_session.expire_all()
    assert {db_session.get(Device, d.id).status for d in (first, second)} == {"available"}
    assert _picked(db_session, job_a, product) == 0
    # The asset tag still identifies the device.
    assert _scan(client, "SR-1", "job_out", "SR-A").json()["success"]


def test_an_asset_tag_wins_over_another_devices_serial(client, db_session):
    product, _case, _jobs = _seed(db_session)
    tagged = _device(db_session, product, "SR-7")
    _device(db_session, product, "SR-8", serial_number="SR-7")

    response = _scan(client, "SR-7", "lookup").json()

    assert response["success"] and response["device_id"] == tagged.id


def test_packing_offers_the_devices_a_shared_code_matches(client, db_session):
    product, case, (job_a, _job_b) = _seed(db_session)
    _device(db_session, product, "SR-1", serial_number="0001")
    _device(db_session, case, "SR-2", serial_number="0001")
    session = client.post(f"/api/v1/warehouse/packing/jobs/{job_a.id}/session").json()["session"]

    result = client.post(
        f"/api/v1/warehouse/packing/sessions/{session['id']}/scans",
        json={"scan_id": "scan-rules-ambiguous-01", "scan_code": "0001", "client_id": "phone-a"},
    ).json()

    assert result["result"] == "rejected"
    assert [c["asset_tag"] for c in result["candidates"]] == ["SR-1", "SR-2"]


def test_defect_and_maintenance_events_name_the_device(client, db_session, realtime_events):
    product, _case, _jobs = _seed(db_session)
    device = _device(db_session, product, "SR-1")
    events = realtime_events

    report = client.post("/api/v1/inventory/defect-reports", json={"device_id": device.id, "title": "Broken"})
    assert report.status_code in (200, 201), report.text
    record = client.post(
        "/api/v1/inventory/maintenance",
        json={"device_id": device.id, "maintenance_type": "inspection", "scheduled_date": "2026-12-20"},
    )
    assert record.status_code in (200, 201), record.text

    by_entity = {
        payload["entity"]: payload
        for _topic, payload in events
        if payload and payload.get("entity") in ("defect_report", "maintenance")
    }
    assert by_entity["defect_report"]["device_id"] == device.id
    assert by_entity["maintenance"]["device_id"] == device.id
