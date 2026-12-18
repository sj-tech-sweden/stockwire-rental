"""Device status: the fixed list of statuses and the changes allowed between them."""
import importlib.util
from datetime import date
from itertools import product as pairs
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError

from app.domain.inventory.device_status import (
    ALLOWED_TRANSITIONS,
    SCAN_ONLY_STATUSES,
    DeviceStatus,
    DeviceStatusError,
    check_initial_status,
    check_transition,
)
from app.domain.inventory.models import DefectReport, Device, Product
from app.domain.jobs.models import Job, JobRequirement

DEVICES_URL = "/api/v1/inventory/devices"
SCAN_URL = "/api/v1/inventory/scan/process"

ALL_PAIRS = [(a, b) for a, b in pairs(DeviceStatus, DeviceStatus) if a != b]


def _device(db, tag, status="available", sku=None):
    product = db.query(Product).filter_by(sku=sku or f"DS-{tag}").one_or_none()
    if product is None:
        product = Product(sku=sku or f"DS-{tag}", name=f"Product {tag}", product_type="equipment")
        db.add(product)
        db.flush()
    device = Device(product_id=product.id, asset_tag=tag, status=status)
    db.add(device)
    db.commit()
    return device


# --- The transition table ---------------------------------------------------


@pytest.mark.parametrize(("current", "target"), ALL_PAIRS, ids=[f"{a}->{b}" for a, b in ALL_PAIRS])
def test_each_change_by_hand_follows_the_table(current, target):
    allowed = target in ALLOWED_TRANSITIONS[current] and target not in SCAN_ONLY_STATUSES
    if allowed:
        assert check_transition(current, target) == target
    else:
        with pytest.raises(DeviceStatusError):
            check_transition(current, target)


@pytest.mark.parametrize(("current", "target"), ALL_PAIRS, ids=[f"{a}->{b}" for a, b in ALL_PAIRS])
def test_each_change_by_scanning_follows_the_table(current, target):
    if target in ALLOWED_TRANSITIONS[current]:
        assert check_transition(current, target, by_scan=True) == target
    else:
        with pytest.raises(DeviceStatusError):
            check_transition(current, target, by_scan=True)


def test_only_available_or_reserved_devices_go_out_on_a_job():
    sources = {status for status in DeviceStatus if DeviceStatus.IN_USE in ALLOWED_TRANSITIONS[status]}
    assert sources == {DeviceStatus.AVAILABLE, DeviceStatus.RESERVED}


def test_a_sold_device_cannot_change_status():
    assert ALLOWED_TRANSITIONS[DeviceStatus.SOLD] == frozenset()


def test_keeping_the_same_status_is_always_allowed():
    for status in DeviceStatus:
        assert check_transition(status, status) == status


def test_unknown_statuses_are_refused():
    with pytest.raises(DeviceStatusError) as exc:
        check_transition("available", "on_site")
    assert exc.value.code == "device_status_unknown"


def test_a_stored_value_from_before_the_list_can_be_replaced():
    assert check_transition("on_site", "available") == DeviceStatus.AVAILABLE


def test_a_new_device_cannot_start_out_on_a_job():
    assert check_initial_status(None) == DeviceStatus.AVAILABLE
    assert check_initial_status("retired") == DeviceStatus.RETIRED
    with pytest.raises(DeviceStatusError):
        check_initial_status("in_use")


# --- API and database -------------------------------------------------------


def test_the_api_refuses_an_unknown_status(client, db_session):
    device = _device(db_session, "DS-UNKNOWN")
    response = client.put(f"{DEVICES_URL}/{device.id}", json={"status": "on_site"})
    assert response.status_code == 422


def test_the_api_refuses_setting_a_device_out_on_a_job_by_hand(client, db_session):
    device = _device(db_session, "DS-BYHAND")
    single = client.put(f"{DEVICES_URL}/{device.id}", json={"status": "in_use"})
    bulk = client.post(f"{DEVICES_URL}/bulk-update", json={"ids": [device.id], "patch": {"status": "in_use"}})
    assert single.status_code == 409
    assert "Only scanning" in single.json()["detail"]
    assert bulk.status_code == 409
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "available"


def test_the_api_refuses_a_change_the_table_does_not_allow(client, db_session):
    device = _device(db_session, "DS-SOLD", status="sold")
    response = client.put(f"{DEVICES_URL}/{device.id}", json={"status": "available"})
    assert response.status_code == 409
    assert response.json()["detail"] == "DS-SOLD: A device cannot go from sold to available"


def test_a_refused_bulk_change_leaves_every_device_alone(client, db_session):
    ok = _device(db_session, "DS-BULK-OK", sku="DS-BULK")
    sold = _device(db_session, "DS-BULK-SOLD", status="sold", sku="DS-BULK")
    response = client.post(
        f"{DEVICES_URL}/bulk-update",
        json={"ids": [ok.id, sold.id], "patch": {"status": "retired", "notes": "end of life"}},
    )
    assert response.status_code == 409
    db_session.expire_all()
    assert db_session.get(Device, ok.id).status == "available"
    assert db_session.get(Device, ok.id).notes is None


def test_the_api_allows_a_change_the_table_allows(client, db_session):
    device = _device(db_session, "DS-MISSING")
    response = client.put(f"{DEVICES_URL}/{device.id}", json={"status": "missing"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "missing"


def test_a_device_cannot_be_created_out_on_a_job(client, db_session):
    product = Product(sku="DS-CREATE", name="Create", product_type="equipment")
    db_session.add(product)
    db_session.commit()
    response = client.post(DEVICES_URL, json={"product_id": product.id, "asset_tag": "DS-NEW", "status": "in_use"})
    assert response.status_code == 409


def test_the_database_refuses_an_unknown_status(db_session):
    product = Product(sku="DS-DB", name="DB", product_type="equipment")
    db_session.add(product)
    db_session.flush()
    db_session.add(Device(product_id=product.id, asset_tag="DS-DB-1", status="on_site"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# --- Scanning and defects ---------------------------------------------------


def test_scanning_still_moves_a_device_out_and_back(client, db_session):
    device = _device(db_session, "DS-SCAN")
    job = Job(job_code="DS-JOB", start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), status="confirmed")
    db_session.add(job)
    db_session.flush()
    db_session.add(
        JobRequirement(job_id=job.id, product_id=device.product_id, quantity_required=1, quantity_picked=0, source="manual")
    )
    db_session.commit()

    out = client.post(SCAN_URL, json={"scan_code": "DS-SCAN", "action": "job_out", "job_code": "DS-JOB"})
    assert out.json()["success"], out.text
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "in_use"

    back = client.post(SCAN_URL, json={"scan_code": "DS-SCAN", "action": "job_in", "job_code": "DS-JOB"})
    assert back.json()["success"], back.text
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "available"


def test_closing_a_defect_does_not_bring_back_a_retired_device(client, db_session):
    device = _device(db_session, "DS-RETIRED", status="retired")
    defect = DefectReport(device_id=device.id, title="Hum", status="open", severity="low")
    db_session.add(defect)
    db_session.commit()

    response = client.put(f"/api/v1/inventory/defect-reports/{defect.id}", json={"status": "resolved"})
    assert response.status_code == 200, response.text
    db_session.expire_all()
    assert db_session.get(Device, device.id).status == "retired"


# --- Migration of stored values ---------------------------------------------


def test_the_migration_maps_old_values_onto_the_list():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "20261216_0116_device_status_values.py"
    spec = importlib.util.spec_from_file_location("migration_0116", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE devices (id INTEGER PRIMARY KEY, status VARCHAR(50), condition VARCHAR(50))"))
        old = {1: None, 2: " Available ", 3: "on_site", 4: "in_store", 5: "damaged", 6: "lost", 7: "borrowed", 8: "sold"}
        for device_id, status in old.items():
            conn.execute(
                sa.text("INSERT INTO devices (id, status, condition) VALUES (:id, :status, 'good')"),
                {"id": device_id, "status": status},
            )
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        rows = dict(conn.execute(sa.text("SELECT id, status FROM devices")).fetchall())
        damaged = conn.execute(sa.text("SELECT condition FROM devices WHERE id = 5")).scalar()
        with pytest.raises(IntegrityError):
            conn.execute(sa.text("INSERT INTO devices (id, status) VALUES (9, 'on_site')"))

    assert rows == {
        1: "available",
        2: "available",
        3: "in_use",
        4: "available",
        5: "maintenance",
        6: "missing",
        7: "quarantine",
        8: "sold",
    }
    assert damaged == "damaged"
