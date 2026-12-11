"""Guards that keep jobs and devices consistent with what is scanned out."""
from datetime import date

from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import Job, JobRequirement

SCAN_URL = "/api/v1/inventory/scan/process"


def _seed(db, status="confirmed"):
    product = Product(sku="GD-CAB", name="Cable", product_type="equipment")
    db.add(product)
    db.flush()
    job = Job(job_code="GD-A", start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), status=status)
    db.add(job)
    db.flush()
    db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=2, quantity_picked=0, source="manual"))
    devices = [Device(product_id=product.id, asset_tag=tag, status="available") for tag in ("GD-1", "GD-2")]
    db.add_all(devices)
    db.commit()
    return job, devices


def _scan(client, code, action, job_code="GD-A"):
    return client.post(SCAN_URL, json={"scan_code": code, "action": action, "job_code": job_code})


def _scan_ok(client, code, action):
    response = _scan(client, code, action)
    assert response.json()["success"], response.text


def _set_job_status(db, job, status):
    job.status = status
    db.commit()


def test_nothing_can_be_scanned_out_to_a_closed_job(client, db_session):
    for status in ("cancelled", "completed"):
        db_session.query(Device).delete()
        db_session.query(JobRequirement).delete()
        db_session.query(Job).delete()
        db_session.query(Product).delete()
        db_session.commit()
        _seed(db_session, status=status)

        response = _scan(client, "GD-1", "job_out")

        assert response.status_code == 409
        assert response.json()["detail"] == f"Job GD-A is {status}; nothing can be scanned out to it"


def test_gear_can_still_be_scanned_in_from_a_closed_job(client, db_session):
    job = _seed(db_session)[0]
    _scan_ok(client, "GD-1", "job_out")
    _set_job_status(db_session, job, "completed")

    response = _scan(client, "GD-1", "job_in")

    assert response.status_code == 200, response.text
    assert response.json()["success"]


def test_a_job_with_items_out_cannot_be_deleted(client, db_session):
    job = _seed(db_session)[0]
    _scan_ok(client, "GD-1", "job_out")

    response = client.delete(f"/api/v1/jobs/{job.id}")

    assert response.status_code == 409
    assert response.json()["detail"] == "1 items are still out on job GD-A; scan them in before deleting it"

    _scan_ok(client, "GD-1", "job_in")
    deleted = client.delete(f"/api/v1/jobs/{job.id}")
    assert deleted.status_code == 204


def test_a_device_out_on_a_job_cannot_be_deleted(client, db_session):
    out, home = _seed(db_session)[1]
    _scan_ok(client, "GD-1", "job_out")

    single = client.delete(f"/api/v1/inventory/devices/{out.id}")
    bulk = client.post("/api/v1/inventory/devices/bulk-delete", json={"ids": [out.id, home.id]})

    assert single.status_code == 409
    assert single.json()["detail"] == "GD-1 is out on job GD-A; scan it in first"
    assert bulk.status_code == 409
    db_session.expire_all()
    assert db_session.get(Device, home.id) is not None
    deleted = client.delete(f"/api/v1/inventory/devices/{home.id}")
    assert deleted.status_code == 204


def test_the_status_of_a_device_out_on_a_job_cannot_be_set_by_hand(client, db_session):
    out, home = _seed(db_session)[1]
    _scan_ok(client, "GD-1", "job_out")

    single = client.put(f"/api/v1/inventory/devices/{out.id}", json={"status": "available"})
    bulk = client.post(
        "/api/v1/inventory/devices/bulk-update",
        json={"ids": [out.id, home.id], "patch": {"status": "maintenance"}},
    )

    assert single.status_code == 409
    assert single.json()["detail"] == "GD-1 is out on job GD-A; scan it in first"
    assert bulk.status_code == 409
    # Other fields, and the status of a device at home, can still be edited.
    notes = client.put(f"/api/v1/inventory/devices/{out.id}", json={"notes": "scratched"})
    status_at_home = client.put(f"/api/v1/inventory/devices/{home.id}", json={"status": "maintenance"})
    assert notes.status_code == 200
    assert status_at_home.status_code == 200


def test_the_first_scan_out_starts_the_job(client, db_session):
    job = _seed(db_session)[0]

    _scan_ok(client, "GD-1", "job_out")
    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "in_progress"


def test_scanning_leaves_a_job_past_the_start_alone(client, db_session):
    job = _seed(db_session)[0]
    _scan_ok(client, "GD-1", "job_out")
    _set_job_status(db_session, job, "completed")

    _scan_ok(client, "GD-1", "job_in")

    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "completed"


def test_the_first_packing_scan_starts_the_job(client, db_session):
    job = _seed(db_session)[0]
    session = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session")
    assert session.status_code == 200, session.text

    packed = client.post(
        f"/api/v1/warehouse/packing/sessions/{session.json()['session']['id']}/scans",
        json={"scan_code": "GD-1", "scan_id": "first-scan-1"},
    )

    assert packed.status_code == 200, packed.text
    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "in_progress"


def test_a_product_with_devices_out_cannot_be_deleted_with_its_devices(client, db_session):
    out = _seed(db_session)[1][0]
    _scan_ok(client, "GD-1", "job_out")

    single = client.delete(f"/api/v1/inventory/products/{out.product_id}", params={"delete_linked_devices": True})
    bulk = client.post(
        "/api/v1/inventory/products/bulk-delete",
        params={"delete_linked_devices": True},
        json={"ids": [out.product_id]},
    )

    assert single.status_code == 409
    assert single.json()["detail"] == "GD-1 is out on job GD-A; scan it in first"
    assert bulk.status_code == 409
    db_session.expire_all()
    assert db_session.get(Device, out.id) is not None
