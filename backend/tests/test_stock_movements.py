"""Stock movements: the ledger, and the current state stored on devices and products."""
import importlib.util
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import delete, select

from app.domain.inventory.models import (
    Device,
    InventoryAuditLog,
    Product,
    StockMovement,
    Zone,
)
from app.domain.jobs.models import Job, JobRequirement

DEVICES_URL = "/api/v1/inventory/devices"
SCAN_URL = "/api/v1/inventory/scan/process"


def _device(db, tag, status="available", product=None, **extra):
    if product is None:
        product = Product(sku=f"SM-{tag}", name=f"Product {tag}", product_type="equipment")
        db.add(product)
        db.flush()
    device = Device(product_id=product.id, asset_tag=tag, status=status, **extra)
    db.add(device)
    db.commit()
    return device


def _job(db, code, *product_ids):
    job = Job(job_code=code, start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), status="confirmed")
    db.add(job)
    db.flush()
    for product_id in product_ids:
        db.add(JobRequirement(job_id=job.id, product_id=product_id, quantity_required=5, quantity_picked=0, source="manual"))
    db.commit()
    return job


def _movements(db, **where):
    query = select(StockMovement).order_by(StockMovement.id)
    for key, value in where.items():
        query = query.where(getattr(StockMovement, key) == value)
    return list(db.scalars(query).all())


# --- Scanning out and in ------------------------------------------------------


def test_scanning_out_and_in_stores_the_job_and_logs_each_movement(client, db_session):
    zone = Zone(name="Rack SM", code="SM-RACK")
    db_session.add(zone)
    db_session.flush()
    device = _device(db_session, "SM-OUT")
    job = _job(db_session, "SM-JOB", device.product_id)

    out = client.post(SCAN_URL, json={"scan_code": "SM-OUT", "action": "job_out", "job_code": "SM-JOB"})
    assert out.json()["success"], out.text
    db_session.expire_all()
    assert db_session.get(Device, device.id).current_job_id == job.id
    [scan_out] = _movements(db_session, device_id=device.id)
    assert (scan_out.reason, scan_out.to_job_id, scan_out.from_status, scan_out.to_status) == (
        "scan_out",
        job.id,
        "available",
        "in_use",
    )
    audit = db_session.get(InventoryAuditLog, scan_out.scan_id)
    assert audit.action == "job_out" and audit.device_id == device.id

    read = client.get(f"{DEVICES_URL}/{device.id}").json()
    assert (read["current_job_id"], read["current_job_code"]) == (job.id, "SM-JOB")

    back = client.post(SCAN_URL, json={"scan_code": "SM-OUT", "action": "job_in", "zone_id": zone.id})
    assert back.json()["success"], back.text
    db_session.expire_all()
    stored = db_session.get(Device, device.id)
    assert (stored.current_job_id, stored.status, stored.location_zone_id) == (None, "available", zone.id)
    scan_in = _movements(db_session, device_id=device.id)[-1]
    assert (scan_in.reason, scan_in.from_job_id, scan_in.to_zone_id, scan_in.to_status) == (
        "scan_in",
        job.id,
        zone.id,
        "available",
    )
    assert db_session.get(InventoryAuditLog, scan_in.scan_id).action == "job_in"


def test_a_case_scan_logs_a_movement_for_every_device_inside(client, db_session):
    case_product = Product(sku="SM-CASE-P", name="Case", product_type="case")
    db_session.add(case_product)
    db_session.flush()
    case = _device(db_session, "SM-CASE", product=case_product)
    inner_a = _device(db_session, "SM-IN-A", case_device_id=case.id)
    inner_b = _device(db_session, "SM-IN-B", case_device_id=case.id)
    job = _job(db_session, "SM-CASE-JOB", case_product.id, inner_a.product_id, inner_b.product_id)

    out = client.post(SCAN_URL, json={"scan_code": "SM-CASE", "action": "job_out", "job_code": "SM-CASE-JOB"})
    assert out.json()["success"], out.text
    db_session.expire_all()
    for device in (case, inner_a, inner_b):
        assert db_session.get(Device, device.id).current_job_id == job.id
        [movement] = _movements(db_session, device_id=device.id)
        assert movement.reason == "scan_out"
        assert db_session.get(InventoryAuditLog, movement.scan_id).device_id == device.id


def test_the_current_job_no_longer_comes_from_the_audit_log(client, db_session):
    device = _device(db_session, "SM-NOLOG")
    job = _job(db_session, "SM-NOLOG-JOB", device.product_id)
    assert client.post(SCAN_URL, json={"scan_code": "SM-NOLOG", "action": "job_out", "job_code": "SM-NOLOG-JOB"}).json()[
        "success"
    ]

    # With the scan history gone, the device is still out on the job.
    db_session.execute(sa.update(StockMovement).values(scan_id=None))
    db_session.execute(delete(InventoryAuditLog))
    db_session.commit()

    listed = client.get(DEVICES_URL, params={"search": "SM-NOLOG"}).json()["items"]
    assert [(row["asset_tag"], row["current_job_code"]) for row in listed] == [("SM-NOLOG", "SM-NOLOG-JOB")]
    again = client.post(SCAN_URL, json={"scan_code": "SM-NOLOG", "action": "job_out", "job_code": "SM-NOLOG-JOB"})
    assert again.status_code == 409
    back = client.post(SCAN_URL, json={"scan_code": "SM-NOLOG", "action": "job_in"})
    assert back.json()["success"], back.text
    db_session.expire_all()
    assert db_session.get(Device, device.id).current_job_id is None
    assert db_session.scalar(
        select(JobRequirement.quantity_picked).where(JobRequirement.job_id == job.id)
    ) == 0


# --- Status changes and moves -------------------------------------------------


def test_a_status_change_by_hand_logs_a_movement(client, db_session):
    device = _device(db_session, "SM-STATUS")

    response = client.put(f"{DEVICES_URL}/{device.id}", json={"status": "maintenance"})
    assert response.status_code == 200, response.text
    response = client.put(f"{DEVICES_URL}/{device.id}", json={"status": "missing"})
    assert response.status_code == 200, response.text
    # Saving the same status again is not a movement.
    client.put(f"{DEVICES_URL}/{device.id}", json={"status": "missing", "notes": "Looked everywhere"})

    db_session.expire_all()
    rows = [(m.reason, m.from_status, m.to_status) for m in _movements(db_session, device_id=device.id)]
    assert rows == [("status_change", "available", "maintenance"), ("write_off", "maintenance", "missing")]


def test_a_bulk_status_change_logs_a_movement_per_device(client, db_session):
    first = _device(db_session, "SM-BULK-1")
    second = _device(db_session, "SM-BULK-2")

    response = client.post(f"{DEVICES_URL}/bulk-update", json={"ids": [first.id, second.id], "patch": {"status": "retired"}})
    assert response.status_code == 200, response.text
    db_session.expire_all()
    for device in (first, second):
        assert [m.reason for m in _movements(db_session, device_id=device.id)] == ["write_off"]


def test_moving_a_device_logs_where_it_came_from_and_went(client, db_session):
    rack_a = Zone(name="Rack A SM", code="SM-A")
    rack_b = Zone(name="Rack B SM", code="SM-B")
    db_session.add_all([rack_a, rack_b])
    db_session.flush()
    device = _device(db_session, "SM-MOVE", location_zone_id=rack_a.id)

    moved = client.post(SCAN_URL, json={"scan_code": "SM-MOVE", "action": "move", "zone_id": rack_b.id})
    assert moved.json()["success"], moved.text
    edited = client.put(f"{DEVICES_URL}/{device.id}", json={"location_zone_id": rack_a.id})
    assert edited.status_code == 200, edited.text

    db_session.expire_all()
    rows = [(m.reason, m.from_zone_id, m.to_zone_id, m.scan_id is not None) for m in _movements(db_session, device_id=device.id)]
    assert rows == [("move", rack_a.id, rack_b.id, True), ("move", rack_b.id, rack_a.id, False)]


def test_an_open_defect_logs_the_change_to_maintenance(client, db_session):
    device = _device(db_session, "SM-DEFECT")
    response = client.post(SCAN_URL, json={"scan_code": "SM-DEFECT", "action": "report_defect", "defect_title": "Buzz"})
    assert response.json()["success"], response.text
    db_session.expire_all()
    [movement] = _movements(db_session, device_id=device.id)
    assert (movement.reason, movement.to_status) == ("status_change", "maintenance")


# --- Sub-rental units ---------------------------------------------------------


def test_sub_rental_scans_keep_the_units_on_hand_and_log_each_unit(client, db_session):
    product = Product(sku="SM-RENT", name="Hired mixer", product_type="rental", is_rental_product=True)
    db_session.add(product)
    db_session.commit()
    _job(db_session, "SM-RENT-JOB", product.id)

    def scan(action, **extra):
        return client.post(SCAN_URL, json={"scan_code": "SM-RENT", "action": action, **extra})

    refused = scan("rental_job_out", job_code="SM-RENT-JOB")
    assert refused.status_code == 400
    assert scan("rental_receive").json()["success"]
    assert scan("rental_receive").json()["success"]
    assert scan("rental_job_out", job_code="SM-RENT-JOB").json()["success"]
    db_session.expire_all()
    assert db_session.get(Product, product.id).rental_on_hand == 1
    assert scan("rental_job_in", job_code="SM-RENT-JOB").json()["success"]
    assert scan("rental_return_supplier").json()["success"]

    db_session.expire_all()
    assert db_session.get(Product, product.id).rental_on_hand == 1
    rows = [(m.reason, m.device_id, m.quantity) for m in _movements(db_session, product_id=product.id)]
    assert rows == [
        ("receive", None, 1),
        ("receive", None, 1),
        ("scan_out", None, 1),
        ("scan_in", None, 1),
        ("return_supplier", None, 1),
    ]


# --- Backfill -----------------------------------------------------------------


def _old_current_job_by_device(audit_rows):
    """The computation the backfill replaces: latest successful job scan wins."""
    latest = {}
    for row in sorted(audit_rows, key=lambda r: (r["created_at"], r["id"])):
        if row["source"] == "scan" and row["success"] and row["device_id"] and row["action"] in ("job_out", "job_in"):
            latest[row["device_id"]] = row
    return {
        device_id: row["job_id"]
        for device_id, row in latest.items()
        if row["action"] == "job_out" and row["job_id"] is not None
    }


def _old_rental_on_hand(audit_rows, product_id):
    def count(action):
        return sum(1 for r in audit_rows if r["success"] and r["product_id"] == product_id and r["action"] == action)

    return max(count("rental_receive") + count("rental_job_in") - count("rental_job_out") - count("rental_return_supplier"), 0)


AUDIT_KEYS = ("id", "created_at", "source", "action", "success", "device_id", "product_id", "job_id")


def _load_migration(filename):
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / filename
    spec = importlib.util.spec_from_file_location(filename.removesuffix(".py"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_migrations(
    audit_rows, *, zones=(), device_ids=range(1, 8), product_ids=(100, 101, 102), page=None, live_scans=()
):
    """Run migrations 0117 and 0118 on a minimal schema holding ``audit_rows``; return the results."""
    migration = _load_migration("20261216_0117_stock_movements.py")
    history = _load_migration("20261216_0118_stock_movements_history.py")
    if page is not None:
        history.HISTORY_PAGE = page

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        for table in ("jobs", "users", "zones"):
            conn.execute(sa.text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)"))
        for zone_id in zones:
            conn.execute(sa.text("INSERT INTO zones (id) VALUES (:id)"), {"id": zone_id})
        conn.execute(sa.text("CREATE TABLE devices (id INTEGER PRIMARY KEY, status VARCHAR(50))"))
        conn.execute(sa.text("CREATE TABLE products (id INTEGER PRIMARY KEY)"))
        conn.execute(
            sa.text(
                "CREATE TABLE inventory_audit_logs (id INTEGER PRIMARY KEY, created_at DATETIME, source VARCHAR(40),"
                " action VARCHAR(80), success BOOLEAN, device_id INTEGER, product_id INTEGER, job_id INTEGER,"
                " zone_id INTEGER, user_id INTEGER, details_json TEXT)"
            )
        )
        for device_id in device_ids:
            conn.execute(sa.text("INSERT INTO devices (id, status) VALUES (:id, 'available')"), {"id": device_id})
        for product_id in product_ids:
            conn.execute(sa.text("INSERT INTO products (id) VALUES (:id)"), {"id": product_id})
        for row in audit_rows:
            conn.execute(
                sa.text(
                    "INSERT INTO inventory_audit_logs VALUES (:id, :created_at, :source, :action, :success,"
                    " :device_id, :product_id, :job_id, :zone_id, :user_id, :details_json)"
                ),
                {"zone_id": None, "user_id": None, "details_json": None, **row},
            )
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            # A scan made after 0117 went live, which already has its movement.
            for row in live_scans:
                conn.execute(
                    sa.text(
                        "INSERT INTO inventory_audit_logs VALUES (:id, :created_at, :source, :action, :success,"
                        " :device_id, :product_id, :job_id, :zone_id, :user_id, :details_json)"
                    ),
                    {"zone_id": None, "user_id": None, "details_json": None, **row},
                )
                if not row.get("_no_movement"):
                    conn.execute(
                        sa.text(
                            "INSERT INTO stock_movements (created_at, device_id, product_id, quantity, reason, scan_id)"
                            " VALUES (:created_at, :device_id, :product_id, 1, 'scan_in', :id)"
                        ),
                        row,
                    )
            history.upgrade()
            # Running it again adds nothing.
            history.upgrade()
        current = dict(conn.execute(sa.text("SELECT id, current_job_id FROM devices WHERE current_job_id IS NOT NULL")).fetchall())
        on_hand = dict(conn.execute(sa.text("SELECT id, rental_on_hand FROM products")).fetchall())
        movements = [
            dict(row._mapping)
            for row in conn.execute(
                sa.text(
                    "SELECT scan_id, reason, device_id, product_id, from_zone_id, to_zone_id, from_job_id, to_job_id,"
                    " to_status, user_id FROM stock_movements ORDER BY id"
                )
            )
        ]
    return current, on_hand, movements


def test_the_backfill_matches_the_old_computation():

    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    audit = [
        # 1: out on job 10.
        (1, t0, "scan", "job_out", True, 1, None, 10),
        # 2: out on 10, back in.
        (2, t0, "scan", "job_out", True, 2, None, 10),
        (3, t0 + timedelta(hours=1), "scan", "job_in", True, 2, None, 10),
        # 3: out on 10, then a failed job_in, then out on 11.
        (4, t0, "scan", "job_out", True, 3, None, 10),
        (5, t0 + timedelta(hours=1), "scan", "job_in", False, 3, None, 10),
        (6, t0 + timedelta(hours=2), "scan", "job_out", True, 3, None, 11),
        # 4: same timestamp, the higher id wins: in.
        (7, t0, "scan", "job_out", True, 4, None, 10),
        (8, t0, "scan", "job_in", True, 4, None, None),
        # 5: only a non-scan source, and a later move.
        (9, t0, "assistant", "job_out", True, 5, None, 10),
        (10, t0 + timedelta(hours=1), "scan", "move", True, 5, None, None),
        # 6: global check-in without a job.
        (11, t0, "scan", "job_out", True, 6, None, 12),
        (12, t0 + timedelta(hours=1), "scan", "job_in", True, 6, None, None),
        # Sub-rental product 100: 3 received, 1 out, 1 failed out, 1 sent back.
        (13, t0, "scan", "rental_receive", True, None, 100, None),
        (14, t0, "scan", "rental_receive", True, None, 100, None),
        (15, t0, "scan", "rental_receive", True, None, 100, None),
        (16, t0, "scan", "rental_job_out", True, None, 100, 10),
        (17, t0, "scan", "rental_job_out", False, None, 100, 10),
        (18, t0, "scan", "rental_return_supplier", True, None, 100, None),
        # Sub-rental product 101: more out than in (old data), clamps to 0.
        (19, t0, "scan", "rental_job_out", True, None, 101, 10),
    ]
    rows = [dict(zip(AUDIT_KEYS, row)) for row in audit]
    current, on_hand, _ = _run_migrations(rows)

    assert current == _old_current_job_by_device(rows) == {1: 10, 3: 11}
    assert on_hand == {pid: _old_rental_on_hand(rows, pid) for pid in (100, 101, 102)} == {100: 1, 101: 0, 102: 0}


def _history_row(scan_id, reason, device_id=None, product_id=None, **extra):
    return {
        "scan_id": scan_id,
        "reason": reason,
        "device_id": device_id,
        "product_id": product_id,
        "from_zone_id": None,
        "to_zone_id": None,
        "from_job_id": None,
        "to_job_id": None,
        "to_status": None,
        "user_id": None,
        **extra,
    }


def _scans(*rows):
    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    return [
        {
            "source": "scan",
            "success": True,
            "device_id": None,
            "product_id": None,
            "job_id": None,
            **row,
            "created_at": t0 + timedelta(minutes=row["id"]),
        }
        for row in rows
    ]


def test_the_history_is_rebuilt_from_the_scans():
    rows = _scans(
        # Device 1: moved to zone 5, out on job 10, back in to zone 6 (from the payload).
        {"id": 1, "action": "move", "device_id": 1, "product_id": 1, "zone_id": 5, "user_id": 7},
        {"id": 2, "action": "job_out", "device_id": 1, "product_id": 1, "job_id": 10},
        {"id": 3, "action": "job_in", "device_id": 1, "product_id": 1, "details_json": '{"payload": {"zone_id": 6}}'},
        # Device 2: out on 10, scanned in under job 11: the movement names job 10.
        {"id": 4, "action": "job_out", "device_id": 2, "job_id": 10},
        {"id": 5, "action": "job_in", "device_id": 2, "job_id": 11},
        # Not movements: a failed scan, a lookup, and a scan from another source.
        {"id": 6, "action": "job_out", "device_id": 4, "job_id": 10, "success": False},
        {"id": 7, "action": "lookup", "device_id": 4},
        {"id": 8, "action": "job_out", "device_id": 4, "job_id": 10, "source": "assistant"},
        # Sub-rental product 100.
        {"id": 9, "action": "rental_receive", "product_id": 100},
        {"id": 10, "action": "rental_job_out", "product_id": 100, "job_id": 10},
    )

    # A page size of 3 makes the rebuild read the log in several pages.
    _, _, movements = _run_migrations(rows, zones=(5, 6), page=3)

    assert movements == [
        _history_row(1, "move", 1, 1, to_zone_id=5, user_id=7),
        # Where it came from is not guessed: zones also changed by hand, outside the log.
        _history_row(2, "scan_out", 1, 1, to_job_id=10, to_status="in_use"),
        _history_row(3, "scan_in", 1, 1, from_job_id=10, to_zone_id=6),
        _history_row(4, "scan_out", 2, to_job_id=10, to_status="in_use"),
        _history_row(5, "scan_in", 2, from_job_id=10),
        _history_row(9, "receive", product_id=100),
        _history_row(10, "scan_out", product_id=100, to_job_id=10),
    ]


def test_the_history_leaves_out_double_job_scans():
    rows = _scans(
        # Out on job 10 twice, then in twice (old double scans): one of each.
        {"id": 1, "action": "job_out", "device_id": 1, "job_id": 10},
        {"id": 2, "action": "job_out", "device_id": 1, "job_id": 10},
        {"id": 3, "action": "job_in", "device_id": 1, "job_id": 10},
        {"id": 4, "action": "job_in", "device_id": 1, "job_id": 10},
        # Out again on another job: a new movement.
        {"id": 5, "action": "job_out", "device_id": 1, "job_id": 11},
    )

    _, _, movements = _run_migrations(rows)

    assert [(m["scan_id"], m["reason"]) for m in movements] == [(1, "scan_out"), (3, "scan_in"), (5, "scan_out")]


def test_the_history_records_only_what_the_scans_say():
    rows = _scans(
        # Returned to zone 99, deleted since: the zone is left empty.
        {"id": 1, "action": "job_out", "device_id": 1, "job_id": 10},
        {"id": 2, "action": "job_in", "device_id": 1, "details_json": '{"payload": {"zone_id": 99}}'},
        # Moved into a case: the log has no zone for it, so no movement.
        {"id": 3, "action": "move", "device_id": 2, "details_json": '{"case_device_id": 3}'},
        # A device deleted since: the scan still counts for its product and job.
        {"id": 4, "action": "job_out", "product_id": 1, "job_id": 10},
        # Odd payloads do not stop the migration.
        {"id": 5, "action": "job_out", "device_id": 3, "job_id": 10},
        {"id": 6, "action": "job_in", "device_id": 3, "details_json": '{"payload": "x"}'},
        {"id": 7, "action": "job_out", "device_id": 4, "job_id": 10},
        {"id": 8, "action": "job_in", "device_id": 4, "details_json": "not json"},
    )

    _, _, movements = _run_migrations(rows, zones=(5,), product_ids=(1,))
    by_scan = {m["scan_id"]: m for m in movements}

    assert by_scan[2]["to_zone_id"] is None
    assert 3 not in by_scan
    assert by_scan[4] == _history_row(4, "scan_out", None, 1, to_job_id=10, to_status="in_use")
    assert (by_scan[6]["reason"], by_scan[8]["reason"]) == ("scan_in", "scan_in")


def test_the_history_stops_where_the_ledger_started():
    rows = _scans(
        {"id": 1, "action": "job_out", "device_id": 1, "job_id": 10},
    )
    live = _scans(
        # Scanned in after 0117 went live: its movement exists already.
        {"id": 2, "action": "job_in", "device_id": 1, "job_id": 10},
        # Moved to the zone it was in after 0117: the live code wrote no movement.
        {"id": 3, "action": "move", "device_id": 1, "zone_id": 5, "_no_movement": True},
    )

    _, _, movements = _run_migrations(rows, zones=(5,), live_scans=live)

    assert [(m["scan_id"], m["reason"]) for m in movements] == [(2, "scan_in"), (1, "scan_out")]
