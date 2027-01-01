"""Bulk (quantity-tracked) stock and consumables."""
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select

from app.domain.inventory.models import Device, Product, StockLevel, StockMovement, Zone
from app.domain.jobs.models import Job, JobRequirement

PRODUCTS_URL = "/api/v1/inventory/products"
SCAN_URL = "/api/v1/inventory/scan/process"


def _zone(db, code):
    zone = Zone(name=f"Shelf {code}", code=code)
    db.add(zone)
    db.commit()
    return zone


def _bulk(db, sku, product_type="equipment", **extra):
    product = Product(sku=sku, name=f"Item {sku}", product_type=product_type, tracking_mode="bulk", **extra)
    db.add(product)
    db.commit()
    return product


def _job(db, code, product_id=None, required=10, status="confirmed"):
    job = Job(job_code=code, start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), status=status)
    db.add(job)
    db.flush()
    if product_id is not None:
        db.add(JobRequirement(job_id=job.id, product_id=product_id, quantity_required=required, quantity_picked=0))
    db.commit()
    return job


def _stock(client, product_id):
    response = client.get(f"{PRODUCTS_URL}/{product_id}/stock")
    assert response.status_code == 200, response.text
    return response.json()


def _receive(client, product_id, zone_id, quantity):
    response = client.post(f"{PRODUCTS_URL}/{product_id}/stock/receive", json={"zone_id": zone_id, "quantity": quantity})
    assert response.status_code == 200, response.text
    return response.json()


def _scan(client, code, action, **extra):
    return client.post(SCAN_URL, json={"scan_code": code, "action": action, **extra})


def _movements(db, product_id):
    db.expire_all()
    return list(
        db.scalars(select(StockMovement).where(StockMovement.product_id == product_id).order_by(StockMovement.id)).all()
    )


def _picked(db, job_id, product_id):
    db.expire_all()
    return db.scalar(
        select(JobRequirement.quantity_picked).where(
            JobRequirement.job_id == job_id, JobRequirement.product_id == product_id
        )
    )


# --- Tracking mode ------------------------------------------------------------


def test_a_consumable_is_always_counted_by_quantity(client):
    created = client.post(PRODUCTS_URL, json={"sku": "BK-TAPE-NEW", "name": "Gaffer", "product_type": "consumable"})
    assert created.status_code == 200, created.text
    assert created.json()["tracking_mode"] == "bulk"

    refused = client.put(f"{PRODUCTS_URL}/{created.json()['id']}", json={"tracking_mode": "serialized"})
    assert refused.status_code == 400
    assert refused.json()["message_code"] == "consumable_must_be_bulk"


def test_a_product_with_devices_cannot_become_bulk(client, db_session):
    product = Product(sku="BK-HASDEV", name="Has devices", product_type="equipment")
    db_session.add(product)
    db_session.flush()
    db_session.add(Device(product_id=product.id, asset_tag="BK-HASDEV-1"))
    db_session.commit()

    response = client.put(f"{PRODUCTS_URL}/{product.id}", json={"tracking_mode": "bulk"})
    assert response.status_code == 409
    assert response.json()["message_code"] == "bulk_product_has_devices"


def test_bulk_product_with_stock_cannot_go_back_to_serialized(client, db_session):
    zone = _zone(db_session, "BK-Z-SER")
    product = _bulk(db_session, "BK-BACK")
    _receive(client, product.id, zone.id, 3)

    response = client.put(f"{PRODUCTS_URL}/{product.id}", json={"tracking_mode": "serialized"})
    assert response.status_code == 409
    assert response.json()["message_code"] == "bulk_product_has_stock"


def test_bulk_products_get_no_devices(client, db_session):
    product = _bulk(db_session, "BK-NODEV")
    response = client.post(f"{PRODUCTS_URL}/{product.id}/devices", json={"quantity": 1, "auto_generate": True})
    assert response.status_code == 400
    assert response.json()["message_code"] == "bulk_product_no_devices"


def test_sub_rentals_cannot_be_bulk(client):
    response = client.post(
        PRODUCTS_URL,
        json={"sku": "BK-RENT", "name": "Rental", "product_type": "equipment", "is_rental_product": True, "tracking_mode": "bulk"},
    )
    assert response.status_code == 400
    assert response.json()["message_code"] == "bulk_not_allowed_for_type"


# --- Receive, count and move ---------------------------------------------------


def test_receive_count_and_move_write_levels_and_movements(client, db_session):
    shelf_a = _zone(db_session, "BK-Z-A")
    shelf_b = _zone(db_session, "BK-Z-B")
    product = _bulk(db_session, "BK-XLR")

    stock = _receive(client, product.id, shelf_a.id, 200)
    assert stock["on_hand"] == 200

    moved = client.post(
        f"{PRODUCTS_URL}/{product.id}/stock/move",
        json={"from_zone_id": shelf_a.id, "to_zone_id": shelf_b.id, "quantity": 24},
    )
    assert moved.status_code == 200, moved.text
    levels = {level["zone_id"]: level["on_hand"] for level in moved.json()["levels"]}
    assert levels == {shelf_a.id: 176, shelf_b.id: 24}

    counted = client.post(f"{PRODUCTS_URL}/{product.id}/stock/count", json={"zone_id": shelf_b.id, "counted": 20})
    assert counted.status_code == 200, counted.text
    assert counted.json()["on_hand"] == 196

    reasons = [(m.reason, m.quantity, m.from_zone_id, m.to_zone_id) for m in _movements(db_session, product.id)]
    assert reasons == [
        ("receive", 200, None, shelf_a.id),
        ("move", 24, shelf_a.id, shelf_b.id),
        ("adjust", 4, shelf_b.id, None),
    ]


def test_moving_more_than_is_in_the_zone_is_refused(client, db_session):
    shelf_a = _zone(db_session, "BK-Z-MA")
    shelf_b = _zone(db_session, "BK-Z-MB")
    product = _bulk(db_session, "BK-MOVE")
    _receive(client, product.id, shelf_a.id, 5)

    response = client.post(
        f"{PRODUCTS_URL}/{product.id}/stock/move",
        json={"from_zone_id": shelf_a.id, "to_zone_id": shelf_b.id, "quantity": 6},
    )
    assert response.status_code == 409
    assert response.json()["message_code"] == "bulk_not_enough_in_zone"
    assert _stock(client, product.id)["on_hand"] == 5


def test_a_location_holding_bulk_stock_is_not_deleted(client, db_session):
    shelf = _zone(db_session, "BK-Z-DEL")
    product = _bulk(db_session, "BK-DEL")
    _receive(client, product.id, shelf.id, 2)

    response = client.post("/api/v1/inventory/locations/bulk-delete", json={"ids": [shelf.id]})
    assert response.status_code == 200, response.text
    assert response.json()["deleted"] == 0
    db_session.expire_all()
    assert db_session.get(Zone, shelf.id) is not None


# --- Scanning ------------------------------------------------------------------


def test_scan_without_quantity_asks_for_one_and_changes_nothing(client, db_session):
    shelf = _zone(db_session, "BK-Z-ASK")
    product = _bulk(db_session, "BK-ASK", barcode="7300000000011")
    job = _job(db_session, "BK-JOB-ASK", product.id, required=12)
    _receive(client, product.id, shelf.id, 30)

    response = _scan(client, "7300000000011", "job_out", job_code=job.job_code)
    body = response.json()
    assert response.status_code == 200, response.text
    assert body["success"] is False
    assert body["message_code"] == "bulk_quantity_required"
    assert body["suggested_quantity"] == 12
    assert body["tracking_mode"] == "bulk"
    assert _stock(client, product.id)["on_hand"] == 30
    assert _picked(db_session, job.id, product.id) == 0


def test_scan_out_and_back_in_by_quantity(client, db_session):
    shelf = _zone(db_session, "BK-Z-OUT")
    product = _bulk(db_session, "BK-CLAMP")
    job = _job(db_session, "BK-JOB-OUT", product.id, required=10)
    _receive(client, product.id, shelf.id, 30)

    out = _scan(client, "BK-CLAMP", "job_out", job_code=job.job_code, quantity=10)
    assert out.json()["success"], out.text
    assert out.json()["message_code"] == "bulk_scanned_out"
    assert _picked(db_session, job.id, product.id) == 10
    stock = _stock(client, product.id)
    assert (stock["on_hand"], stock["out"]) == (20, 10)
    assert stock["out_on_jobs"] == [
        {"job_id": job.id, "job_code": "BK-JOB-OUT", "job_status": "in_progress", "quantity": 10, "owners": []}
    ]

    # A check-in without a job finds the only job it is out on, and goes back
    # to the shelf it came from.
    back = _scan(client, "BK-CLAMP", "job_in", quantity=8)
    assert back.json()["success"], back.text
    assert back.json()["zone_id"] == shelf.id
    assert _picked(db_session, job.id, product.id) == 2
    stock = _stock(client, product.id)
    assert (stock["on_hand"], stock["out"]) == (28, 2)

    too_many = _scan(client, "BK-CLAMP", "job_in", job_code=job.job_code, quantity=3)
    assert too_many.status_code == 409
    assert too_many.json()["message_code"] == "bulk_more_than_out"
    assert _stock(client, product.id)["on_hand"] == 28

    reasons = [(m.reason, m.quantity) for m in _movements(db_session, product.id)]
    assert reasons == [("receive", 30), ("scan_out", 10), ("scan_in", 8)]
    assert all(m.scan_id is not None for m in _movements(db_session, product.id)[1:])


def test_scan_out_takes_from_several_shelves_and_refuses_more_than_on_hand(client, db_session):
    shelf_a = _zone(db_session, "BK-Z-S1")
    shelf_b = _zone(db_session, "BK-Z-S2")
    product = _bulk(db_session, "BK-SPLIT")
    job = _job(db_session, "BK-JOB-SPLIT", product.id)
    _receive(client, product.id, shelf_a.id, 4)
    _receive(client, product.id, shelf_b.id, 6)

    refused = _scan(client, "BK-SPLIT", "job_out", job_code=job.job_code, quantity=11)
    assert refused.status_code == 409
    assert refused.json()["message_code"] == "bulk_not_enough_on_hand"
    db_session.expire_all()
    assert _stock(client, product.id)["on_hand"] == 10

    out = _scan(client, "BK-SPLIT", "job_out", job_code=job.job_code, quantity=8)
    assert out.json()["success"], out.text
    levels = {level["zone_id"]: level["on_hand"] for level in _stock(client, product.id)["levels"]}
    assert levels == {shelf_a.id: 2}


def test_scanning_a_bin_finds_the_bulk_product_in_it(client, db_session):
    shelf = _zone(db_session, "BK-BIN-1")
    target = _zone(db_session, "BK-BIN-2")
    product = _bulk(db_session, "BK-BINNED")
    _receive(client, product.id, shelf.id, 24)

    lookup = _scan(client, "BK-BIN-1", "lookup")
    assert lookup.json()["success"], lookup.text
    assert lookup.json()["product_id"] == product.id
    assert lookup.json()["on_hand"] == 24

    moved = _scan(client, "BK-BIN-1", "move", zone_id=target.id, quantity=24)
    assert moved.json()["success"], moved.text
    assert {level["zone_id"]: level["on_hand"] for level in moved.json()["stock_levels"]} == {target.id: 24}


# --- Consumables ---------------------------------------------------------------


def test_consumable_out_10_back_3_books_7_used(client, db_session):
    shelf = _zone(db_session, "BK-Z-TAPE")
    tape = _bulk(db_session, "BK-TAPE", product_type="consumable")
    job = _job(db_session, "BK-JOB-TAPE", tape.id, required=10)
    _receive(client, tape.id, shelf.id, 50)
    assert _scan(client, "BK-TAPE", "job_out", job_code=job.job_code, quantity=10).json()["success"]

    # The return can be done after the job is completed.
    job.status = "completed"
    db_session.commit()

    lines = client.get(f"/api/v1/inventory/jobs/{job.id}/bulk-stock").json()
    assert lines == [
        {
            "product_id": tape.id,
            "product_name": "Item BK-TAPE",
            "sku": "BK-TAPE",
            "consumable": True,
            "out_quantity": 10,
            "consumed_quantity": 0,
            "last_zone_id": shelf.id,
            "owners": [],
        }
    ]

    settled = client.post(
        f"/api/v1/inventory/jobs/{job.id}/consumables/return",
        json={"items": [{"product_id": tape.id, "returned_quantity": 3}]},
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["lines"] == [{"product_id": tape.id, "returned_quantity": 3, "consumed_quantity": 7}]

    stock = _stock(client, tape.id)
    assert (stock["on_hand"], stock["out"]) == (43, 0)
    [line] = client.get(f"/api/v1/inventory/jobs/{job.id}/bulk-stock").json()
    assert (line["out_quantity"], line["consumed_quantity"]) == (0, 7)
    # Nothing is out on the job any more, so it can be deleted and leaves returns due.
    assert _picked(db_session, job.id, tape.id) == 0
    reasons = [(m.reason, m.quantity) for m in _movements(db_session, tape.id)]
    assert reasons == [("receive", 50), ("scan_out", 10), ("scan_in", 3), ("consume", 7)]


def test_returning_no_consumables_books_everything_used(client, db_session):
    shelf = _zone(db_session, "BK-Z-BATT")
    batteries = _bulk(db_session, "BK-BATT", product_type="consumable")
    job = _job(db_session, "BK-JOB-BATT", batteries.id, required=4)
    _receive(client, batteries.id, shelf.id, 4)
    assert _scan(client, "BK-BATT", "job_out", job_code=job.job_code, quantity=4).json()["success"]

    settled = client.post(
        f"/api/v1/inventory/jobs/{job.id}/consumables/return",
        json={"items": [{"product_id": batteries.id, "returned_quantity": 0}]},
    )
    assert settled.json()["lines"][0]["consumed_quantity"] == 4
    assert _stock(client, batteries.id)["on_hand"] == 0


def test_partial_consumable_scan_back_then_settle(client, db_session):
    shelf = _zone(db_session, "BK-Z-TIES")
    ties = _bulk(db_session, "BK-TIES", product_type="consumable")
    job = _job(db_session, "BK-JOB-TIES", ties.id, required=100)
    _receive(client, ties.id, shelf.id, 100)
    assert _scan(client, "BK-TIES", "job_out", job_code=job.job_code, quantity=100).json()["success"]
    # Some come back by scanning; they don't close the return.
    assert _scan(client, "BK-TIES", "job_in", job_code=job.job_code, quantity=20).json()["success"]

    settled = client.post(
        f"/api/v1/inventory/jobs/{job.id}/consumables/return",
        json={"items": [{"product_id": ties.id, "returned_quantity": 30}]},
    )
    assert settled.json()["lines"][0] == {"product_id": ties.id, "returned_quantity": 30, "consumed_quantity": 50}
    assert _stock(client, ties.id)["on_hand"] == 50


def test_only_consumables_can_be_booked_as_used(client, db_session):
    shelf = _zone(db_session, "BK-Z-NOTC")
    cables = _bulk(db_session, "BK-NOTC")
    job = _job(db_session, "BK-JOB-NOTC", cables.id)
    _receive(client, cables.id, shelf.id, 5)
    assert _scan(client, "BK-NOTC", "job_out", job_code=job.job_code, quantity=5).json()["success"]

    response = client.post(
        f"/api/v1/inventory/jobs/{job.id}/consumables/return",
        json={"items": [{"product_id": cables.id, "returned_quantity": 1}]},
    )
    assert response.status_code == 400
    assert response.json()["message_code"] == "product_not_consumable"
    assert _stock(client, cables.id)["out"] == 5


# --- Purchasing, availability, low stock, valuation ------------------------------------


def test_receiving_a_po_line_for_a_bulk_product_adds_stock_not_devices(client, db_session):
    from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine

    shelf = _zone(db_session, "BK-Z-PO")
    product = _bulk(db_session, "BK-PO")
    po = PurchaseOrder(po_number="BK-PO-1", status="ordered")
    db_session.add(po)
    db_session.flush()
    line = PurchaseOrderLine(po_id=po.id, product_id=product.id, name="Bulk", qty=50, received_qty=0)
    db_session.add(line)
    db_session.commit()

    response = client.post(
        f"/api/v1/purchasing/purchase-orders/{po.id}/receive",
        json={"lines": [{"line_id": line.id, "received_qty": 50, "default_location_zone_id": shelf.id}]},
    )
    assert response.status_code == 200, response.text
    db_session.expire_all()
    assert db_session.scalar(select(Device).where(Device.product_id == product.id)) is None
    assert _stock(client, product.id)["levels"] == [
        {"zone_id": shelf.id, "zone_name": shelf.name, "zone_code": shelf.code, "on_hand": 50, "owner": None}
    ]
    assert [m.reason for m in _movements(db_session, product.id)] == ["receive"]


def test_availability_counts_bulk_units(client, db_session):
    shelf = _zone(db_session, "BK-Z-AV")
    product = _bulk(db_session, "BK-AV")
    _receive(client, product.id, shelf.id, 40)
    _job(db_session, "BK-JOB-AV", product.id, required=15)

    response = client.get(
        f"{PRODUCTS_URL}/{product.id}/availability", params={"start_date": "2026-12-20", "end_date": "2026-12-21"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["total_quantity"], body["available_quantity"]) == (40, 25)


def test_low_stock_counts_stock_you_own_and_will_have_back(client, db_session):
    shelf = _zone(db_session, "BK-Z-LOW")
    tape = _bulk(db_session, "BK-LOW", product_type="consumable", min_stock_level=10)
    _receive(client, tape.id, shelf.id, 12)
    job = _job(db_session, "BK-JOB-LOW", tape.id, required=5)
    serialized = Product(sku="BK-LOW-SER", name="Serialized", product_type="equipment", min_stock_level=3)
    db_session.add(serialized)
    db_session.flush()
    db_session.add_all(
        [
            Device(product_id=serialized.id, asset_tag="BK-LOW-1", status="available"),
            Device(product_id=serialized.id, asset_tag="BK-LOW-2", status="maintenance"),
            Device(product_id=serialized.id, asset_tag="BK-LOW-3", status="retired"),
        ]
    )
    db_session.commit()

    low = {row["sku"]: row for row in client.get("/api/v1/inventory/low-stock").json()}
    assert "BK-LOW" not in low
    # The retired one is gone; the one in maintenance comes back.
    assert low["BK-LOW-SER"]["current_count"] == 2

    # Consumables that went out are likely used, so only the shelf counts.
    assert _scan(client, "BK-LOW", "job_out", job_code=job.job_code, quantity=5).json()["success"]
    low = {row["sku"]: row for row in client.get("/api/v1/inventory/low-stock").json()}
    assert low["BK-LOW"]["current_count"] == 7


def test_finance_values_bulk_stock_per_unit(client, db_session):
    before = client.get("/api/v1/finance/summary").json()
    shelf = _zone(db_session, "BK-Z-FIN")
    product = _bulk(db_session, "BK-FIN", replace_cost=2)
    _receive(client, product.id, shelf.id, 25)

    after = client.get("/api/v1/finance/summary").json()
    key = "warehouse_products_value"
    assert float(after[key]) - float(before[key]) == pytest.approx(50)


# --- Packing -------------------------------------------------------------------


def test_packing_a_bulk_product_asks_for_a_quantity_under_the_same_scan(client, db_session, valkey_fake):
    shelf = _zone(db_session, "BK-Z-PACK")
    product = _bulk(db_session, "BK-PACK")
    job = _job(db_session, "BK-JOB-PACK", product.id, required=6)
    _receive(client, product.id, shelf.id, 10)
    session_id = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session").json()["session"]["id"]
    url = f"/api/v1/warehouse/packing/sessions/{session_id}/scans"

    ask = client.post(url, json={"scan_id": "bulk-scan-0001", "scan_code": "BK-PACK"})
    assert ask.status_code == 200, ask.text
    assert (ask.json()["result"], ask.json()["suggested_quantity"]) == ("needs_quantity", 6)

    packed = client.post(url, json={"scan_id": "bulk-scan-0001", "scan_code": "BK-PACK", "quantity": 6})
    assert packed.json()["result"] == "packed", packed.text
    [line] = packed.json()["snapshot"]["lines"]
    assert (line["packed"], line["complete"]) == (6, True)

    again = client.post(url, json={"scan_id": "bulk-scan-0001", "scan_code": "BK-PACK", "quantity": 6})
    assert again.json()["duplicate"] is True
    assert _stock(client, product.id)["on_hand"] == 4


def test_stock_levels_never_go_below_zero(db_session):
    product = _bulk(db_session, "BK-CHECK")
    shelf = _zone(db_session, "BK-Z-CHECK")
    db_session.add(StockLevel(product_id=product.id, zone_id=shelf.id, on_hand=-1))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_a_legacy_consumable_with_devices_can_still_be_edited(client, db_session):
    product = Product(sku="BK-OLD-CONS", name="Old consumable", product_type="consumable", tracking_mode="serialized")
    db_session.add(product)
    db_session.flush()
    db_session.add(Device(product_id=product.id, asset_tag="BK-OLD-CONS-1"))
    db_session.commit()

    response = client.put(f"{PRODUCTS_URL}/{product.id}", json={"product_type": "consumable", "name": "Renamed"})
    assert response.status_code == 200, response.text
    assert response.json()["tracking_mode"] == "serialized"

    rental = client.post(
        PRODUCTS_URL,
        json={"sku": "BK-RENT-CONS", "name": "Rented tape", "product_type": "consumable", "is_rental_product": True},
    )
    assert rental.status_code == 200, rental.text
    assert rental.json()["tracking_mode"] == "serialized"


def test_two_changes_to_one_shelf_in_one_request_both_count(db_session):
    from app.domain.inventory import bulk_stock

    shelf = _zone(db_session, "BK-Z-TWICE")
    product = _bulk(db_session, "BK-TWICE")
    bulk_stock.receive(db_session, product, 3, shelf.id)
    bulk_stock.receive(db_session, product, 4, shelf.id)
    db_session.commit()
    db_session.expire_all()
    assert bulk_stock.total_on_hand(db_session, [product.id]) == {product.id: 7}


def test_a_packing_scan_waiting_for_a_quantity_stays_listed(client, db_session, valkey_fake):
    shelf = _zone(db_session, "BK-Z-WAIT")
    product = _bulk(db_session, "BK-WAIT")
    other = Product(sku="BK-WAIT-DEV", name="Device product", product_type="equipment")
    db_session.add(other)
    db_session.flush()
    job = _job(db_session, "BK-JOB-WAIT", product.id, required=3)
    db_session.add(JobRequirement(job_id=job.id, product_id=other.id, quantity_required=12, quantity_picked=0))
    for index in range(12):
        db_session.add(Device(product_id=other.id, asset_tag=f"BK-WAIT-{index}", status="available"))
    db_session.commit()
    _receive(client, product.id, shelf.id, 5)
    session_id = client.post(f"/api/v1/warehouse/packing/jobs/{job.id}/session").json()["session"]["id"]
    url = f"/api/v1/warehouse/packing/sessions/{session_id}/scans"

    assert client.post(url, json={"scan_id": "wait-scan-bulk", "scan_code": "BK-WAIT"}).json()["result"] == "needs_quantity"
    for index in range(12):
        client.post(url, json={"scan_id": f"wait-scan-{index:04d}", "scan_code": f"BK-WAIT-{index}"})

    snapshot = client.get(f"/api/v1/warehouse/packing/sessions/{session_id}").json()
    assert "wait-scan-bulk" not in [row["scan_id"] for row in snapshot["recent_scans"]]
    assert [row["scan_id"] for row in snapshot["waiting_for_quantity"]] == ["wait-scan-bulk"]

    packed = client.post(url, json={"scan_id": "wait-scan-bulk", "scan_code": "BK-WAIT", "quantity": 3})
    assert packed.json()["result"] == "packed", packed.text
    assert packed.json()["snapshot"]["waiting_for_quantity"] == []


NOT_PLACED = {"map_x": None, "map_y": None, "map_rotation": None}


def test_the_levels_of_every_product_are_listed_per_location_without_empty_ones(client, db_session):
    first, second = _zone(db_session, "LVL-A"), _zone(db_session, "LVL-B")
    cable, tape = _bulk(db_session, "LVL-CABLE"), _bulk(db_session, "LVL-TAPE")
    _receive(client, cable.id, first.id, 4)
    _receive(client, cable.id, second.id, 6)
    _receive(client, tape.id, second.id, 2)
    client.post(f"{PRODUCTS_URL}/{tape.id}/stock/count", json={"zone_id": second.id, "counted": 0})
    levels = client.get("/api/v1/inventory/stock-levels").json()
    assert [level for level in levels if level["product_id"] in (cable.id, tape.id)] == [
        {"product_id": cable.id, "zone_id": first.id, "on_hand": 4, **NOT_PLACED},
        {"product_id": cable.id, "zone_id": second.id, "on_hand": 6, **NOT_PLACED},
    ]


def test_a_pile_is_placed_on_the_map_and_new_units_stand_where_the_old_ones_did(client, db_session, as_role):
    shelf, other = _zone(db_session, "POS-A"), _zone(db_session, "POS-B")
    cable = _bulk(db_session, "POS-CABLE")
    _receive(client, cable.id, shelf.id, 4)
    url = f"{PRODUCTS_URL}/{cable.id}/stock/position"

    placed = client.put(url, json={"zone_id": shelf.id, "map_x": 40, "map_y": -10, "map_rotation": 90})
    assert placed.status_code == 200, placed.text
    assert placed.json() == {"product_id": cable.id, "zone_id": shelf.id, "on_hand": 4, "map_x": 40, "map_y": -10, "map_rotation": 90}
    # Only what is sent changes.
    assert client.put(url, json={"zone_id": shelf.id, "map_x": 50}).json()["map_y"] == -10

    client.post(f"{PRODUCTS_URL}/{cable.id}/stock/move", json={"from_zone_id": shelf.id, "to_zone_id": other.id, "quantity": 4})
    levels = {row["zone_id"]: row for row in client.get("/api/v1/inventory/stock-levels").json() if row["product_id"] == cable.id}
    assert list(levels) == [other.id]
    assert levels[other.id]["map_x"] is None
    _receive(client, cable.id, shelf.id, 1)
    levels = {row["zone_id"]: row for row in client.get("/api/v1/inventory/stock-levels").json() if row["product_id"] == cable.id}
    assert levels[shelf.id]["map_x"] == 50

    assert client.put(url, json={"zone_id": 999999, "map_x": 1}).status_code == 404
    assert as_role("warehouse", "PUT", f"/inventory/products/{cable.id}/stock/position", json={"zone_id": shelf.id, "map_x": 1}).status_code == 403
