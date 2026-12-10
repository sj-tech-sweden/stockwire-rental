"""Job scan-out / scan-in rules: device status, double scans, cases and events."""
from datetime import date

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.domain.cases.engine import case_devices_for
from app.domain.inventory import router as inventory_router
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
    assert _picked(db_session, job_a, product) == 1
    assert _picked(db_session, job_b, product) == 0


def test_device_in_maintenance_cannot_be_scanned_out(client, db_session):
    product, _case, _jobs = _seed(db_session)
    _device(db_session, product, "SR-M", status="maintenance")

    response = _scan(client, "SR-M", "job_out", "SR-A")

    assert response.status_code == 409
    assert response.json()["detail"] == "SR-M is in maintenance"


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
        inventory_router,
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
