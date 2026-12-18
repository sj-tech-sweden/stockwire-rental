"""Transfer orders: pack at one site, in transit, receive at another. Gear in transit is
available at neither site."""

import importlib.util
import uuid
from datetime import date
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import select

from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.device_status import DeviceStatus, DeviceStatusError, check_transition
from app.domain.inventory.models import (
    Device,
    Product,
    StockLevel,
    StockMovement,
    TransferOrder,
    Zone,
)

TRANSFERS = "/api/v1/transfers"
DAY = date(2027, 3, 1)


def _tok() -> str:
    return uuid.uuid4().hex[:6]


class World:
    """Two sites with a shelf each, one serialized product with devices at A, one bulk product."""

    def __init__(self, client, db):
        self.client, self.db = client, db
        self.a = self._site(default=True)
        self.b = self._site()
        self.zone_a = self._zone(self.a)
        self.zone_b = self._zone(self.b)
        self.product = self._product()
        self.bulk = self._product(tracking_mode="bulk")

    def _site(self, default=False):
        token = _tok()
        response = self.client.post("/api/v1/sites", json={"code": f"S-{token}", "name": f"Site {token}", "is_default": default})
        assert response.status_code == 200, response.text
        return response.json()["id"]

    def _zone(self, site_id, parent_id=None):
        zone = Zone(code=f"Z-{_tok()}", name="Shelf", site_id=None if parent_id else site_id, parent_id=parent_id)
        self.db.add(zone)
        self.db.commit()
        return zone.id

    def _product(self, **extra):
        product = Product(sku=f"P-{_tok()}", name=f"Item {_tok()}", product_type="equipment", **extra)
        self.db.add(product)
        self.db.commit()
        return product.id

    def device(self, zone_id=None, product_id=None):
        device = Device(product_id=product_id or self.product, asset_tag=f"T-{_tok()}", location_zone_id=zone_id or self.zone_a)
        self.db.add(device)
        self.db.commit()
        return device.id

    def stock(self, zone_id, quantity, product_id=None):
        self.db.add(StockLevel(product_id=product_id or self.bulk, zone_id=zone_id, on_hand=quantity))
        self.db.commit()

    def transfer(self, *lines):
        response = self.client.post(
            TRANSFERS,
            json={"from_site_id": self.a, "to_site_id": self.b, "lines": [{"product_id": p, "quantity": q} for p, q in lines]},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def post(self, transfer, action, **body):
        return self.client.post(f"{TRANSFERS}/{transfer['id']}/{action}", json=body) if body else self.client.post(
            f"{TRANSFERS}/{transfer['id']}/{action}"
        )

    def available(self, product_id):
        self.db.expire_all()
        return calculate_product_availability(self.db, [product_id], DAY, DAY)[0]["available_quantity"]

    def level(self, zone_id, product_id=None):
        self.db.expire_all()
        level = self.db.scalar(
            select(StockLevel).where(StockLevel.product_id == (product_id or self.bulk), StockLevel.zone_id == zone_id)
        )
        return level.on_hand if level else 0


@pytest.fixture()
def w(client, db_session):
    return World(client, db_session)


def test_a_device_in_transit_is_available_at_neither_site_and_after_receiving_at_the_other(w):
    device_id = w.device()
    before = w.available(w.product)
    transfer = w.transfer((w.product, 1))
    assert transfer["status"] == "draft" and transfer["code"].startswith("TO-")

    packed = w.post(transfer, "pack", device_id=device_id)
    assert packed.status_code == 200, packed.text
    assert packed.json()["status"] == "packing" and packed.json()["lines"][0]["packed_quantity"] == 1
    device = w.db.get(Device, device_id)
    w.db.refresh(device)
    assert (device.status, device.location_zone_id) == ("in_transit", None)
    assert w.available(w.product) == before - 1  # gone from A and not yet at B

    shipped = w.post(transfer, "ship").json()
    assert shipped["status"] == "in_transit"
    assert w.available(w.product) == before - 1

    received = w.post(transfer, "receive", device_id=device_id, zone_id=w.zone_b)
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "received" and received.json()["received_at"]
    w.db.refresh(device)
    assert (device.status, device.location_zone_id) == ("available", w.zone_b)
    assert w.available(w.product) == before

    movements = w.db.scalars(select(StockMovement).where(StockMovement.device_id == device_id).order_by(StockMovement.id)).all()
    assert [(m.reason, m.from_zone_id, m.to_zone_id, m.to_status) for m in movements] == [
        ("transfer", w.zone_a, None, "in_transit"),
        ("transfer", None, w.zone_b, "available"),
    ]


def test_a_device_is_found_by_its_scanned_code(w):
    device_id = w.device()
    tag = w.db.get(Device, device_id).asset_tag
    transfer = w.transfer((w.product, 1))
    resp = w.post(transfer, "pack", code=tag)
    assert resp.status_code == 200
    resp = w.post(transfer, "pack", code="no-such-code")
    assert resp.status_code == 404


def test_bulk_units_leave_the_source_shelf_when_packed_and_join_the_target_when_received(w):
    w.stock(w.zone_a, 10)
    transfer = w.transfer((w.bulk, 6))
    assert w.available(w.bulk) == 10

    resp = w.post(transfer, "pack", product_id=w.bulk, quantity=4, zone_code=w.db.get(Zone, w.zone_a).code)
    assert resp.status_code == 200
    assert w.level(w.zone_a) == 6 and w.available(w.bulk) == 6  # on the road, on no shelf

    resp = w.post(transfer, "pack", product_id=w.bulk, quantity=3, zone_id=w.zone_a)
    assert resp.status_code == 409  # only 2 more asked for
    resp = w.post(transfer, "pack", product_id=w.bulk, quantity=2, zone_id=w.zone_a)
    assert resp.status_code == 200
    w.post(transfer, "ship")

    half = w.post(transfer, "receive", product_id=w.bulk, quantity=5, zone_id=w.zone_b)
    assert half.status_code == 200 and half.json()["status"] == "in_transit"
    assert w.level(w.zone_b) == 5 and w.available(w.bulk) == 9
    resp = w.post(transfer, "receive", product_id=w.bulk, quantity=2, zone_id=w.zone_b)
    assert resp.status_code == 409  # 1 left
    done = w.post(transfer, "receive", product_id=w.bulk, quantity=1, zone_id=w.zone_b)
    assert done.json()["status"] == "received"
    assert (w.level(w.zone_a), w.level(w.zone_b), w.available(w.bulk)) == (4, 6, 10)


def test_packing_is_refused_for_a_wrong_site_a_busy_device_or_a_product_not_on_the_order(w):
    at_b = w.device(zone_id=w.zone_b)
    out = w.device()
    w.db.get(Device, out).status = "maintenance"
    w.db.commit()
    other = w.device(product_id=w._product())
    ok = w.device()
    transfer = w.transfer((w.product, 1))

    resp = w.post(transfer, "pack", device_id=at_b)
    assert resp.status_code == 409
    resp = w.post(transfer, "pack", device_id=out)
    assert resp.status_code == 409
    resp = w.post(transfer, "pack", device_id=other)
    assert resp.status_code == 400
    resp = w.post(transfer, "pack", device_id=ok)
    assert resp.status_code == 200
    resp = w.post(transfer, "pack", device_id=w.device())
    assert resp.status_code == 409  # the line is full


def test_a_device_out_on_a_job_cannot_be_packed(w):
    from app.domain.jobs.models import Job

    job = Job(job_code=f"J-{_tok()}", start_date=DAY, end_date=DAY, status="confirmed")
    w.db.add(job)
    w.db.commit()
    device_id = w.device()
    device = w.db.get(Device, device_id)
    device.current_job_id = job.id
    w.db.commit()
    resp = w.post(w.transfer((w.product, 1)), "pack", device_id=device_id)
    assert resp.status_code == 409


def test_receiving_needs_a_sent_transfer_the_right_device_and_a_zone_at_the_receiving_site(w):
    device_id = w.device()
    transfer = w.transfer((w.product, 1))
    w.post(transfer, "pack", device_id=device_id)
    resp = w.post(transfer, "receive", device_id=device_id, zone_id=w.zone_b)
    assert resp.status_code == 409  # not sent yet
    w.post(transfer, "ship")
    resp = w.post(transfer, "receive", device_id=device_id, zone_id=w.zone_a)
    assert resp.status_code == 409  # wrong site
    resp = w.post(transfer, "receive", device_id=w.device(), zone_id=w.zone_b)
    assert resp.status_code == 409  # not on the order
    resp = w.post(transfer, "receive", device_id=device_id)
    assert resp.status_code == 404  # no zone
    resp = w.post(transfer, "receive", device_id=device_id, zone_id=w.zone_b)
    assert resp.status_code == 200
    resp = w.post(transfer, "receive", device_id=device_id, zone_id=w.zone_b)
    assert resp.status_code == 409  # already done


def test_a_sub_zone_counts_as_part_of_its_sites(w):
    shelf_b = w._zone(w.b, parent_id=w.zone_b)
    device_id = w.device()
    transfer = w.transfer((w.product, 1))
    w.post(transfer, "pack", device_id=device_id)
    w.post(transfer, "ship")
    resp = w.post(transfer, "receive", device_id=device_id, zone_id=shelf_b)
    assert resp.status_code == 200


def test_nothing_can_be_shipped_before_something_is_packed(w):
    transfer = w.transfer((w.product, 1))
    resp = w.post(transfer, "ship")
    assert resp.status_code == 409


def test_cancelling_puts_packed_stock_back_where_it_was(w):
    device_id = w.device()
    w.stock(w.zone_a, 5)
    transfer = w.transfer((w.product, 1), (w.bulk, 3))
    w.post(transfer, "pack", device_id=device_id)
    w.post(transfer, "pack", product_id=w.bulk, quantity=3, zone_id=w.zone_a)
    assert w.level(w.zone_a) == 2

    cancelled = w.post(transfer, "cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled" and cancelled.json()["items"] == []
    device = w.db.get(Device, device_id)
    w.db.refresh(device)
    assert (device.status, device.location_zone_id) == ("available", w.zone_a)
    assert w.level(w.zone_a) == 5

    done = w.transfer((w.product, 1))
    w.post(done, "pack", device_id=w.device())
    w.post(done, "ship")
    w.post(done, "receive", device_id=w.db.scalar(select(Device.id).where(Device.status == "in_transit")), zone_id=w.zone_b)
    assert w.post(done, "cancel").status_code == 409


def test_lines_can_change_while_packing_but_not_below_what_is_packed(w):
    transfer = w.transfer((w.product, 2))
    w.post(transfer, "pack", device_id=w.device())
    url = f"{TRANSFERS}/{transfer['id']}"
    resp = w.client.put(url, json={"lines": [{"product_id": w.product, "quantity": 3}]})
    assert resp.status_code == 200
    resp = w.client.put(url, json={"lines": [{"product_id": w.product, "quantity": 1}]})
    assert resp.status_code == 200
    resp = w.client.put(url, json={"lines": [{"product_id": w.product, "quantity": 0}]})
    assert resp.status_code == 422
    resp = w.client.put(url, json={"lines": [{"product_id": w.bulk, "quantity": 1}]})
    assert resp.status_code == 409  # drops a packed line
    w.post(transfer, "ship")
    resp = w.client.put(url, json={"notes": "x", "lines": [{"product_id": w.product, "quantity": 1}]})
    assert resp.status_code == 409


def test_a_transfer_needs_two_different_sites_and_real_products(w):
    base = {"from_site_id": w.a, "to_site_id": w.a, "lines": []}
    resp = w.client.post(TRANSFERS, json=base)
    assert resp.status_code == 400
    resp = w.client.post(TRANSFERS, json={**base, "to_site_id": 999999})
    assert resp.status_code == 404
    bad = {**base, "to_site_id": w.b, "lines": [{"product_id": 999999, "quantity": 1}]}
    resp = w.client.post(TRANSFERS, json=bad)
    assert resp.status_code == 404


def test_the_list_filters_by_status_and_site(w):
    one = w.transfer((w.product, 1))
    w.post(one, "cancel")
    two = w.transfer((w.product, 1))
    ids = lambda **q: {t["id"] for t in w.client.get(TRANSFERS, params=q).json()}  # noqa: E731
    assert {one["id"], two["id"]} <= ids(site_id=w.a)
    assert one["id"] in ids(status="cancelled") and two["id"] not in ids(status="cancelled")
    resp = w.client.get(TRANSFERS, params={"status": "nonsense"})
    assert resp.status_code == 422


def test_a_plain_move_between_sites_is_refused_but_within_a_site_it_works(w, client):
    from app.domain.inventory.movements import move_device
    from app.domain.inventory.scan_errors import ScanError

    device = w.db.get(Device, w.device())
    with pytest.raises(ScanError) as error:
        move_device(w.db, device, w.zone_b)
    assert error.value.code == "transfer_required"
    sibling = w._zone(w.a)
    assert move_device(w.db, device, sibling) is not None

    w.stock(w.zone_a, 5)
    response = client.post(
        f"/api/v1/inventory/products/{w.bulk}/stock/move", json={"from_zone_id": w.zone_a, "to_zone_id": w.zone_b, "quantity": 1}
    )
    assert response.status_code == 409 and response.json()["message_code"] == "transfer_required"


def test_in_transit_can_only_be_set_by_packing(w):
    with pytest.raises(DeviceStatusError) as error:
        check_transition("available", DeviceStatus.IN_TRANSIT)
    assert error.value.code == "device_status_scan_only" and "transfer" in error.value.detail
    resp = w.client.put(f"/api/v1/inventory/devices/{w.device()}", json={"status": "in_transit"})
    assert resp.status_code == 409


def test_the_migration_adds_the_status_and_the_tables_and_downgrades_cleanly():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261230_0135_transfer_orders.py"
    spec = importlib.util.spec_from_file_location("migration_0135", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0135", "0134")

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        old = ", ".join(f"'{s}'" for s in migration.OLD_STATUSES)
        conn.exec_driver_sql(
            f"CREATE TABLE devices (id INTEGER PRIMARY KEY, status VARCHAR(50), CONSTRAINT ck_devices_status CHECK (status IN ({old})))"
        )
        for table in ("sites", "users", "products", "zones"):
            conn.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        conn.exec_driver_sql("INSERT INTO devices (status) VALUES ('in_transit')")  # allowed now
        assert {"transfer_orders", "transfer_lines", "transfer_items"} <= set(sa.inspect(conn).get_table_names())
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert conn.exec_driver_sql("SELECT status FROM devices").scalar() == "quarantine"
        assert not sa.inspect(conn).has_table("transfer_orders")


def test_a_sent_transfer_can_be_called_back_until_something_has_arrived(w):
    first, second = w.device(), w.device()
    w.stock(w.zone_a, 4)
    sent = w.transfer((w.product, 2), (w.bulk, 3))
    for device_id in (first, second):
        w.post(sent, "pack", device_id=device_id)
    w.post(sent, "pack", product_id=w.bulk, quantity=3, zone_id=w.zone_a)
    w.post(sent, "ship")
    assert w.level(w.zone_a) == 1

    called_back = w.post(sent, "cancel")
    assert called_back.status_code == 200 and called_back.json()["status"] == "cancelled"
    assert w.level(w.zone_a) == 4
    for device_id in (first, second):
        device = w.db.get(Device, device_id)
        w.db.refresh(device)
        assert (device.status, device.location_zone_id) == ("available", w.zone_a)

    partly = w.transfer((w.product, 2))
    third, fourth = w.device(), w.device()
    for device_id in (third, fourth):
        w.post(partly, "pack", device_id=device_id)
    w.post(partly, "ship")
    w.post(partly, "receive", device_id=third, zone_id=w.zone_b)
    refused = w.post(partly, "cancel")
    assert refused.status_code == 409 and refused.json()["message_code"] == "transfer_partly_received"


def test_a_short_shipment_is_closed_by_writing_off_what_did_not_arrive(w):
    arrived, lost = w.device(), w.device()
    w.stock(w.zone_a, 6)
    transfer = w.transfer((w.product, 2), (w.bulk, 5))
    for device_id in (arrived, lost):
        w.post(transfer, "pack", device_id=device_id)
    w.post(transfer, "pack", product_id=w.bulk, quantity=5, zone_id=w.zone_a)
    w.post(transfer, "ship")
    w.post(transfer, "receive", device_id=arrived, zone_id=w.zone_b)
    w.post(transfer, "receive", product_id=w.bulk, quantity=3, zone_id=w.zone_b)
    assert w.db.get(TransferOrder, transfer["id"]).status == "in_transit"

    closed = w.post(transfer, "close-short")
    assert closed.status_code == 200, closed.text
    body = closed.json()
    assert body["status"] == "received" and body["received_at"]
    assert {line["product_id"]: line["lost_quantity"] for line in body["lines"]} == {w.product: 1, w.bulk: 2}
    device = w.db.get(Device, lost)
    w.db.refresh(device)
    assert device.status == "missing"
    assert w.level(w.zone_b) == 3 and w.level(w.zone_a) == 1
    reasons = w.db.scalars(select(StockMovement.reason).where(StockMovement.device_id == lost).order_by(StockMovement.id)).all()
    assert reasons == ["transfer", "write_off"]
    assert w.post(transfer, "close-short").status_code == 409  # already finished
    assert w.available(w.product) == 1


def test_a_device_already_marked_missing_in_transit_can_be_closed_out(w):
    missing = w.device()
    transfer = w.transfer((w.product, 1))
    w.post(transfer, "pack", device_id=missing)
    w.post(transfer, "ship")
    assert w.client.put(f"/api/v1/inventory/devices/{missing}", json={"status": "missing"}).status_code == 200
    closed = w.post(transfer, "close-short")
    assert closed.status_code == 200 and closed.json()["status"] == "received"


def test_units_on_a_transfer_still_count_in_the_reorder_figures(w):
    from app.domain.inventory.bulk_stock import stock_for_reorder

    w.stock(w.zone_a, 5)
    transfer = w.transfer((w.bulk, 4))
    bulk = w.db.get(Product, w.bulk)
    assert stock_for_reorder(w.db, [bulk])[w.bulk] == 5
    w.post(transfer, "pack", product_id=w.bulk, quantity=4, zone_id=w.zone_a)
    w.post(transfer, "ship")
    w.db.expire_all()
    assert stock_for_reorder(w.db, [bulk])[w.bulk] == 5
    w.post(transfer, "receive", product_id=w.bulk, quantity=4, zone_id=w.zone_b)
    w.db.expire_all()
    assert stock_for_reorder(w.db, [bulk])[w.bulk] == 5


def test_the_lost_quantity_migration_adds_and_drops_the_column():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20270101_0137_transfer_lost_quantity.py"
    spec = importlib.util.spec_from_file_location("migration_0137", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0137", "0136")

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE transfer_items (id INTEGER PRIMARY KEY, quantity INTEGER)")
        conn.exec_driver_sql("INSERT INTO transfer_items (id, quantity) VALUES (1, 2)")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        assert conn.exec_driver_sql("SELECT lost_quantity FROM transfer_items").scalar() == 0
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert "lost_quantity" not in [c["name"] for c in sa.inspect(conn).get_columns("transfer_items")]
