"""scan_service.process_scan, one test (or a few) per scan action, called directly
without the HTTP route. Rules shared with packing and the route (double scans,
cases, events) are covered in test_scan_rules.py and test_bulk_stock.py."""
from datetime import date
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.domain.auth.models import User
from app.domain.inventory import bulk_stock, scan_service
from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    InventoryAuditLog,
    Product,
    StockMovement,
    Zone,
)
from app.domain.inventory.schemas import InventoryScanRequest
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, JobRequirement


def _code(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8].upper()}"


@pytest.fixture()
def user(db_session):
    row = User(email=f"{uuid4().hex}@example.com", password_hash="x", full_name="Scanner", role="editor")
    db_session.add(row)
    db_session.commit()
    return row


def _scan(db, user, code, action, **extra):
    return scan_service.process_scan(db, InventoryScanRequest(scan_code=code, action=action, **extra), user)


def _refused(db, user, code, action, **extra) -> HTTPException:
    with pytest.raises(HTTPException) as info:
        _scan(db, user, code, action, **extra)
    return info.value


def _product(db, product_type="equipment", **extra):
    product = Product(sku=_code("SS"), name=f"Item {uuid4().hex[:4]}", product_type=product_type, **extra)
    db.add(product)
    db.commit()
    return product


def _device(db, product, status="available", **extra):
    device = Device(product_id=product.id, asset_tag=_code("D"), status=status, **extra)
    db.add(device)
    db.commit()
    return device


def _zone(db):
    zone = Zone(name=f"Shelf {uuid4().hex[:4]}", code=_code("Z"))
    db.add(zone)
    db.commit()
    return zone


def _job(db, product=None, status="confirmed", required=2):
    job = Job(job_code=_code("J"), start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), status=status)
    db.add(job)
    db.flush()
    if product is not None:
        db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=required, quantity_picked=0))
    db.commit()
    return job


def _picked(db, job, product):
    db.expire_all()
    req = db.scalar(select(JobRequirement).where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id))
    return req.quantity_picked if req else None


def _history(db, code):
    db.expire_all()
    return list(db.scalars(select(InventoryAuditLog).where(InventoryAuditLog.scan_code == code).order_by(InventoryAuditLog.id)))


# --- input ---------------------------------------------------------------------------


def test_an_empty_code_is_refused_without_history(db_session, user):
    error = _refused(db_session, user, "  ", "lookup")
    assert error.status_code == 400
    assert _history(db_session, "") == []


def test_an_unknown_code_is_answered_and_logged(db_session, user):
    code = _code("NOPE")
    response = _scan(db_session, user, code, "lookup")
    assert not response.success
    assert response.message_code == "device_not_found"
    [row] = _history(db_session, code)
    assert row.success is False


def test_an_unknown_action_on_a_device_is_refused_and_logged(db_session, user):
    device = _device(db_session, _product(db_session))
    error = _refused(db_session, user, device.asset_tag, "teleport")
    assert error.status_code == 400
    [row] = _history(db_session, device.asset_tag)
    assert (row.success, row.device_id) == (False, device.id)


# --- device actions ------------------------------------------------------------------


def test_lookup_returns_the_device_with_details(db_session, user):
    product = _product(db_session)
    device = _device(db_session, product)
    response = _scan(db_session, user, device.asset_tag, "lookup")
    assert response.success and response.message_code == "device_found"
    assert (response.device_id, response.product_id) == (device.id, product.id)
    assert response.device_details is not None
    [row] = _history(db_session, device.asset_tag)
    assert (row.action, row.device_id, row.product_id) == ("lookup", device.id, product.id)


def test_move_to_a_zone(db_session, user):
    device = _device(db_session, _product(db_session))
    zone = _zone(db_session)
    response = _scan(db_session, user, device.asset_tag, "move", zone_id=zone.id)
    assert response.message_code == "moved_to_zone"
    db_session.refresh(device)
    assert device.location_zone_id == zone.id
    [row] = _history(db_session, device.asset_tag)
    assert row.zone_id == zone.id
    movement = db_session.scalar(select(StockMovement).where(StockMovement.device_id == device.id))
    assert movement.scan_id == row.id


def test_move_into_a_case(db_session, user):
    zone = _zone(db_session)
    case = _device(db_session, _product(db_session, product_type="case"), location_zone_id=zone.id)
    device = _device(db_session, _product(db_session))
    response = _scan(db_session, user, device.asset_tag, "move", case_device_id=case.id)
    assert response.message_code == "moved_into_case"
    db_session.refresh(device)
    assert (device.case_device_id, device.location_zone_id) == (case.id, zone.id)


def test_move_needs_a_target_and_a_real_case(db_session, user):
    device = _device(db_session, _product(db_session))
    not_a_case = _device(db_session, _product(db_session))
    assert _refused(db_session, user, device.asset_tag, "move").status_code == 400
    error = _refused(db_session, user, device.asset_tag, "move", case_device_id=not_a_case.id)
    assert error.status_code == 400
    assert _refused(db_session, user, device.asset_tag, "move", zone_id=10**9).status_code == 404
    assert [row.success for row in _history(db_session, device.asset_tag)] == [False, False, False]


def test_assign_component(db_session, user):
    parent = _device(db_session, _product(db_session))
    device = _device(db_session, _product(db_session))
    response = _scan(db_session, user, device.asset_tag, "assign_component", parent_component_device_id=parent.id)
    assert response.message_code == "assigned_component"
    db_session.refresh(device)
    assert device.parent_component_device_id == parent.id
    error = _refused(db_session, user, device.asset_tag, "assign_component", parent_component_device_id=device.id)
    assert error.status_code == 400


def test_maintenance_by_calendar_and_by_runtime(db_session, user):
    device = _device(db_session, _product(db_session), usage_hours=10)
    assert _scan(db_session, user, device.asset_tag, "maintenance").message_code == "maintenance_scheduled"
    _scan(db_session, user, device.asset_tag, "maintenance", interval_mode="runtime", interval_value=5)
    rows = list(db_session.scalars(select(DeviceMaintenance).where(DeviceMaintenance.device_id == device.id).order_by(DeviceMaintenance.id)))
    assert rows[0].scheduled_date == date.today() and rows[0].maintenance_type == "inspection"
    assert float(rows[1].due_usage_hours) == 15


def test_report_defect(db_session, user, realtime_events):
    device = _device(db_session, _product(db_session))
    response = _scan(db_session, user, device.asset_tag, "report_defect", defect_title="Broken", defect_severity="high")
    assert response.message_code == "defect_reported"
    report = db_session.scalar(select(DefectReport).where(DefectReport.device_id == device.id))
    assert (report.title, report.severity, report.status) == ("Broken", "high", "open")
    assert any(topic == "inventory.updated" and payload["entity"] == "defect_report" for topic, payload in realtime_events)
    assert _refused(db_session, user, device.asset_tag, "report_defect").status_code == 400


def test_job_out_starts_the_job_and_counts_the_pick(db_session, user, realtime_events):
    product = _product(db_session)
    device = _device(db_session, product)
    job = _job(db_session, product)
    response = _scan(db_session, user, device.asset_tag, "job_out", job_code=job.job_code)
    assert response.message_code == "scanned_out"
    assert response.affected_device_ids == [device.id]
    db_session.refresh(device)
    db_session.refresh(job)
    assert (device.status, device.current_job_id, job.status) == ("in_use", job.id, "in_progress")
    assert _picked(db_session, job, product) == 1
    assert ("jobs.updated", {"entity": "job", "action": "update", "id": job.id}) in realtime_events


def test_job_out_refuses_a_second_scan_and_a_closed_job(db_session, user):
    product = _product(db_session)
    device = _device(db_session, product)
    job = _job(db_session, product)
    _scan(db_session, user, device.asset_tag, "job_out", job_code=job.job_code)
    error = _refused(db_session, user, device.asset_tag, "job_out", job_code=job.job_code)
    assert error.status_code == 409
    closed = _job(db_session, status="completed")
    other = _device(db_session, product)
    assert _refused(db_session, user, other.asset_tag, "job_out", job_code=closed.job_code).status_code == 409
    refused = _history(db_session, other.asset_tag)[-1]
    assert (refused.success, refused.device_id, refused.job_id) == (False, other.id, None)
    assert "completed" in refused.message


def test_job_out_of_a_case_takes_its_contents(db_session, user):
    product = _product(db_session)
    case = _device(db_session, _product(db_session, product_type="case"))
    inside = [_device(db_session, product, case_device_id=case.id) for _ in range(2)]
    job = _job(db_session, product)
    response = _scan(db_session, user, case.asset_tag, "job_out", job_code=job.job_code)
    assert response.message_code == "case_scanned_out"
    assert set(response.affected_device_ids) == {case.id, *(d.id for d in inside)}
    assert _picked(db_session, job, product) == 2
    # One row for the case and one for each device inside it.
    assert len(_history(db_session, case.asset_tag)) == 3


def test_job_in_brings_the_device_back(db_session, user):
    product = _product(db_session)
    device = _device(db_session, product)
    job = _job(db_session, product)
    zone = _zone(db_session)
    _scan(db_session, user, device.asset_tag, "job_out", job_code=job.job_code)
    response = _scan(db_session, user, device.asset_tag, "job_in", job_code=job.job_code, zone_id=zone.id)
    assert response.message_code == "scanned_in"
    db_session.refresh(device)
    assert (device.status, device.current_job_id, device.location_zone_id) == ("available", None, zone.id)
    assert _picked(db_session, job, product) == 0


def test_job_in_without_a_job_is_a_global_check_in(db_session, user):
    product = _product(db_session)
    device = _device(db_session, product)
    job = _job(db_session, product)
    _scan(db_session, user, device.asset_tag, "job_out", job_code=job.job_code)
    response = _scan(db_session, user, device.asset_tag, "job_in")
    # The return still counts against the job the device went out on.
    assert response.message_code == "scanned_in"
    assert response.job_id == job.id
    assert _picked(db_session, job, product) == 0


def test_job_in_refuses_a_device_that_is_not_out(db_session, user):
    device = _device(db_session, _product(db_session))
    error = _refused(db_session, user, device.asset_tag, "job_in")
    assert error.status_code == 409
    assert error.code == "device_not_scanned_out"


def test_job_in_finds_a_missing_device(db_session, user):
    product = _product(db_session)
    device = _device(db_session, product)
    job = _job(db_session, product)
    _scan(db_session, user, device.asset_tag, "job_out", job_code=job.job_code)
    job_returns._mark_device_missing(db_session, job, device, user.id)
    db_session.commit()
    response = _scan(db_session, user, device.asset_tag, "job_in")
    assert response.message_code == "missing_found"
    assert response.affected_job_ids == [job.id]
    db_session.refresh(device)
    assert device.status == "available"


# --- rental (sub-rented) products ----------------------------------------------------


def _rental(db):
    return _product(db, product_type="rental", is_rental_product=True)


def test_rental_receive_and_return_to_supplier(db_session, user):
    product = _rental(db_session)
    assert _scan(db_session, user, product.sku, "rental_receive").message_code == "rental_received"
    db_session.refresh(product)
    assert product.rental_on_hand == 1
    assert _scan(db_session, user, product.sku, "rental_return_supplier").message_code == "rental_returned"
    db_session.refresh(product)
    assert product.rental_on_hand == 0
    error = _refused(db_session, user, product.sku, "rental_return_supplier")
    assert error.code == "rental_none_on_hand"


def test_rental_job_out_and_in(db_session, user):
    product = _rental(db_session)
    job = _job(db_session, product)
    _scan(db_session, user, product.sku, "rental_receive")
    response = _scan(db_session, user, product.sku, "rental_job_out", job_code=job.job_code)
    assert response.message_code == "rental_scanned_out"
    assert _picked(db_session, job, product) == 1
    response = _scan(db_session, user, product.sku, "rental_job_in", job_code=job.job_code)
    assert response.message_code == "rental_scanned_in"
    assert _picked(db_session, job, product) == 0
    rows = _history(db_session, product.sku)
    assert [row.action for row in rows] == ["rental_receive", "rental_job_out", "rental_job_in"]
    assert rows[1].job_id == job.id


def test_an_unknown_rental_code_is_answered_and_logged(db_session, user):
    code = _code("NORENT")
    response = _scan(db_session, user, code, "rental_receive")
    assert response.message_code == "rental_product_not_found"
    assert len(_history(db_session, code)) == 1


# --- bulk (quantity-tracked) products ------------------------------------------------


def _bulk(db, quantity=10):
    product = _product(db, tracking_mode="bulk")
    zone = _zone(db)
    bulk_stock.receive(db, product, quantity, zone.id)
    db.commit()
    return product, zone


def test_bulk_lookup(db_session, user):
    product, _zone_row = _bulk(db_session)
    response = _scan(db_session, user, product.sku, "lookup")
    assert response.message_code == "bulk_product_found"
    assert response.on_hand == 10


def test_bulk_scan_asks_for_a_quantity_first(db_session, user):
    product, _zone_row = _bulk(db_session)
    job = _job(db_session, product, required=4)
    response = _scan(db_session, user, product.sku, "job_out", job_code=job.job_code)
    assert not response.success
    assert (response.message_code, response.suggested_quantity) == ("bulk_quantity_required", 4)


def test_bulk_move(db_session, user):
    product, zone = _bulk(db_session)
    target = _zone(db_session)
    response = _scan(db_session, user, product.sku, "move", zone_id=target.id, quantity=3)
    assert response.message_code == "bulk_moved"
    levels = {level.zone_id: level.on_hand for level in bulk_stock.levels_for_product(db_session, product.id)}
    assert levels == {zone.id: 7, target.id: 3}


def test_bulk_job_out_and_in(db_session, user):
    product, zone = _bulk(db_session)
    job = _job(db_session, product, required=4)
    response = _scan(db_session, user, product.sku, "job_out", job_code=job.job_code, quantity=4)
    assert response.message_code == "bulk_scanned_out"
    assert bulk_stock.out_on_job(db_session, product.id, job.id) == 4
    assert _picked(db_session, job, product) == 4
    response = _scan(db_session, user, product.sku, "job_in", quantity=3, zone_id=zone.id)
    assert response.message_code == "bulk_scanned_in"
    assert bulk_stock.out_on_job(db_session, product.id, job.id) == 1
    assert _picked(db_session, job, product) == 1


def test_a_refused_bulk_scan_keeps_only_its_history_row(db_session, user):
    product, _zone_row = _bulk(db_session, quantity=2)
    job = _job(db_session, product)
    error = _refused(db_session, user, product.sku, "job_out", job_code=job.job_code, quantity=5)
    assert error.status_code in (400, 409)
    assert bulk_stock.out_on_job(db_session, product.id, job.id) == 0
    [row] = _history(db_session, product.sku)
    assert (row.success, row.product_id) == (False, product.id)


def test_bulk_products_refuse_device_only_actions(db_session, user):
    product, _zone_row = _bulk(db_session)
    error = _refused(db_session, user, product.sku, "report_defect", defect_title="x")
    assert error.code == "bulk_action_unsupported"


def test_every_device_action_has_a_handler():
    assert set(scan_service.DEVICE_HANDLERS) == {
        "lookup", "move", "assign_component", "maintenance", "report_defect", "job_out", "job_in", "job_prepack",
        "job_load_home",
    }
