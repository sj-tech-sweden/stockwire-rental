"""Stocktake: count a zone, review the variances and apply them to stock."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.domain.inventory.models import (
    Device,
    InventoryAuditLog,
    Product,
    StockLevel,
    StockMovement,
    StocktakeLine,
    Zone,
)
from app.domain.jobs.models import Job

URL = "/api/v1/stocktakes"
SCAN_URL = "/api/v1/inventory/scan/process"


def _zone(db, code, parent=None):
    zone = Zone(name=f"Shelf {code}", code=code, parent_id=parent.id if parent else None)
    db.add(zone)
    db.commit()
    return zone


def _product(db, sku, **extra):
    product = Product(sku=sku, name=f"Item {sku}", product_type=extra.pop("product_type", "equipment"), **extra)
    db.add(product)
    db.commit()
    return product


def _device(db, product, tag, zone, status="available", **extra):
    device = Device(product_id=product.id, asset_tag=tag, status=status, location_zone_id=zone.id if zone else None, **extra)
    db.add(device)
    db.commit()
    return device


def _level(db, product, zone, on_hand):
    db.add(StockLevel(product_id=product.id, zone_id=zone.id, on_hand=on_hand))
    db.commit()


def _create(client, **payload):
    response = client.post(URL, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _post(client, session_id, path, **payload):
    response = client.post(f"{URL}/{session_id}/{path}", json=payload or None)
    assert response.status_code == 200, response.text
    return response.json()


def _scan(client, session_id, code, zone_id, quantity=None):
    return client.post(f"{URL}/{session_id}/scan", json={"code": code, "zone_id": zone_id, "quantity": quantity})


def _lines(view):
    return {line["device_label"] or f"{line['product_id']}@{line['zone_id']}": line for line in view["lines"]}


def test_zone_count_finds_missing_moved_found_and_unexpected(client, db_session):
    db = db_session
    room = _zone(db, "ST-ROOM")
    shelf_a = _zone(db, "ST-A", room)
    shelf_b = _zone(db, "ST-B", room)
    elsewhere = _zone(db, "ST-ELSE")
    product = _product(db, "ST-MIC", replace_cost=Decimal(100))
    _device(db, product, "ST-1", shelf_a)  # counted where it is
    _device(db, product, "ST-2", shelf_a)  # not counted: missing
    _device(db, product, "ST-3", shelf_a)  # counted on shelf B: wrong location
    _device(db, product, "ST-4", shelf_b, status="missing")  # counted: found
    _device(db, product, "ST-5", elsewhere)  # counted here: unexpected
    _device(db, product, "ST-6", None, status="retired")  # counted: written off, not changed

    session = _create(client, scope_zone_id=room.id)
    assert session["status"] == "open"
    assert {zone["id"] for zone in session["zones"]} == {room.id, shelf_a.id, shelf_b.id}
    assert {d["asset_tag"] for d in session["expected_devices"]} == {"ST-1", "ST-2", "ST-3"}

    for tag, zone in (("ST-1", shelf_a), ("ST-3", shelf_b), ("ST-4", shelf_b), ("ST-5", shelf_a), ("ST-6", shelf_a)):
        response = _scan(client, session["id"], tag, zone.id)
        assert response.status_code == 200, response.text
        assert response.json()["kind"] == "device"

    # A zone outside the count is refused.
    response = _scan(client, session["id"], "ST-1", elsewhere.id)
    assert response.status_code == 400
    assert response.json()["message_code"] == "stocktake_zone_out_of_scope"

    view = _post(client, session["id"], "submit")
    assert view["status"] == "review"
    lines = _lines(view)
    assert lines["ST-1"]["variance"] == "match"
    assert lines["ST-2"]["variance"] == "missing"
    assert lines["ST-3"]["variance"] == "wrong_location"
    assert lines["ST-4"]["variance"] == "found"
    assert lines["ST-5"]["variance"] == "unexpected"
    assert lines["ST-6"]["variance"] == "written_off"
    assert not lines["ST-6"]["accepted"]
    assert lines["ST-2"]["value"] == "100.00" or Decimal(lines["ST-2"]["value"]) == Decimal(100)

    result = _post(client, session["id"], "apply")
    assert result["applied"] == 4
    assert result["skipped"] == 0
    assert result["view"]["status"] == "applied"

    db.expire_all()
    devices = {d.asset_tag: d for d in db.scalars(select(Device).where(Device.asset_tag.like("ST-%"))).all()}
    assert devices["ST-2"].status == "missing"
    assert devices["ST-3"].location_zone_id == shelf_b.id
    assert devices["ST-4"].status == "available"
    assert devices["ST-4"].location_zone_id == shelf_b.id
    assert devices["ST-5"].location_zone_id == shelf_a.id
    assert devices["ST-6"].status == "retired"

    movements = db.scalars(select(StockMovement).where(StockMovement.reason == "stocktake")).all()
    assert {m.device_id for m in movements} == {devices[t].id for t in ("ST-2", "ST-3", "ST-4", "ST-5")}
    # Every change shows in the device's history.
    audit = client.get("/api/v1/inventory/audit", params={"device_id": devices["ST-2"].id}).json()
    assert any(row["action"] == "stocktake" for row in audit)
    assert all(m.scan_id is not None for m in movements)


def test_unticked_line_and_changed_device_are_not_applied(client, db_session):
    db = db_session
    shelf = _zone(db, "STU-A")
    product = _product(db, "STU-P")
    _device(db, product, "STU-1", shelf)
    moved = _device(db, product, "STU-2", shelf)
    job = Job(job_code="STU-JOB", start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), status="confirmed")
    db.add(job)
    db.commit()

    session = _create(client, scope_zone_id=shelf.id)
    view = _post(client, session["id"], "submit")
    lines = _lines(view)
    assert lines["STU-1"]["variance"] == "missing"
    response = client.put(f"{URL}/{session['id']}/lines/{lines['STU-1']['id']}", json={"accepted": False})
    assert response.status_code == 200, response.text

    # STU-2 goes out on a job after review: applying must not mark it missing.
    response = client.post(SCAN_URL, json={"scan_code": "STU-2", "action": "job_out", "job_code": "STU-JOB"})
    assert response.status_code == 200, response.text

    result = _post(client, session["id"], "apply")
    assert result["applied"] == 0
    assert result["skipped"] == 1
    db.expire_all()
    assert db.get(Device, moved.id).status == "in_use"
    assert db.scalar(select(Device.status).where(Device.asset_tag == "STU-1")) == "available"


def test_bulk_count_corrects_shelf_by_difference_found(client, db_session):
    db = db_session
    shelf = _zone(db, "STB-A")
    cable = _product(db, "STB-CABLE", tracking_mode="bulk", barcode="7350000000017", replace_cost=Decimal(20))
    clamp = _product(db, "STB-CLAMP", tracking_mode="bulk")
    _level(db, cable, shelf, 10)
    _level(db, clamp, shelf, 5)

    session = _create(client, scope_zone_id=shelf.id)
    # A scan of a bulk product asks for the quantity first.
    response = _scan(client, session["id"], "7350000000017", shelf.id)
    assert response.json()["kind"] == "bulk_quantity_required"
    response = _scan(client, session["id"], "7350000000017", shelf.id, quantity=7)
    assert response.json()["kind"] == "bulk"
    # Entering it again replaces the count (an offline queue replaying).
    response = client.put(
        f"{URL}/{session['id']}/quantities", json={"product_id": cable.id, "zone_id": shelf.id, "counted": 8}
    )
    assert response.status_code == 200, response.text
    assert db.scalar(select(StocktakeLine.counted_quantity).where(StocktakeLine.product_id == cable.id)) == 8

    # Two cables go out on the shelf after the count: the correction must not undo that.
    level = db.scalar(select(StockLevel).where(StockLevel.product_id == cable.id))
    level.on_hand = 8
    db.commit()

    view = _post(client, session["id"], "submit")
    lines = _lines(view)
    assert lines[f"{cable.id}@{shelf.id}"]["variance"] == "quantity"
    assert lines[f"{clamp.id}@{shelf.id}"]["variance"] == "not_counted"
    assert not lines[f"{clamp.id}@{shelf.id}"]["accepted"]

    result = _post(client, session["id"], "apply")
    assert result["applied"] == 1
    db.expire_all()
    # Counted 8 where the system had 10: 2 short, taken off today's 8.
    assert db.scalar(select(StockLevel.on_hand).where(StockLevel.product_id == cable.id)) == 6
    assert db.scalar(select(StockLevel.on_hand).where(StockLevel.product_id == clamp.id)) == 5
    movement = db.scalar(select(StockMovement).where(StockMovement.reason == "stocktake"))
    assert movement.quantity == 2
    assert movement.from_zone_id == shelf.id
    assert db.get(InventoryAuditLog, movement.scan_id).product_id == cable.id

    report = client.get(f"{URL}/shrinkage").json()
    assert report["products"][0]["product_id"] == cable.id
    assert report["products"][0]["lost"] == 2
    assert Decimal(report["products"][0]["lost_value"]) == Decimal(40)
    assert report["periods"][0]["lost"] == 2


def test_first_count_puts_consumables_on_the_shelf(client, db_session):
    db = db_session
    shelf = _zone(db, "STF-A")
    tape = _product(db, "STF-TAPE", product_type="consumable", tracking_mode="bulk")
    stocked = _product(db, "STF-STOCKED", tracking_mode="bulk")
    _level(db, stocked, shelf, 3)

    assert client.get(f"{URL}/first-count").json()["product_ids"] == [tape.id]
    session = _create(client, first_count=True)
    assert session["scope_product_ids"] == [tape.id]
    assert [p["product_id"] for p in session["bulk_products"]] == [tape.id]

    # A product outside the count is refused.
    response = client.put(
        f"{URL}/{session['id']}/quantities", json={"product_id": stocked.id, "zone_id": shelf.id, "counted": 1}
    )
    assert response.status_code == 400
    response = client.put(
        f"{URL}/{session['id']}/quantities", json={"product_id": tape.id, "zone_id": shelf.id, "counted": 24}
    )
    assert response.status_code == 200, response.text
    _post(client, session["id"], "submit")
    _post(client, session["id"], "apply")
    db.expire_all()
    assert db.scalar(select(StockLevel.on_hand).where(StockLevel.product_id == tape.id)) == 24
    assert client.get(f"{URL}/first-count").json()["product_ids"] == []
    response = client.post(URL, json={"first_count": True})
    assert response.status_code == 409
    assert response.json()["message_code"] == "stocktake_nothing_to_count"


def test_case_scan_counts_contents_and_reopen_keeps_counts(client, db_session):
    db = db_session
    shelf = _zone(db, "STC-A")
    product = _product(db, "STC-P")
    case = _device(db, _product(db, "STC-CASE", product_type="case"), "STC-CASE-1", shelf)
    _device(db, product, "STC-1", shelf, case_device_id=case.id)
    _device(db, product, "STC-2", shelf, case_device_id=case.id)

    session = _create(client, scope_zone_id=shelf.id)
    response = _scan(client, session["id"], "STC-CASE-1", shelf.id)
    assert response.json()["counted_devices"] == 3
    view = _post(client, session["id"], "submit")
    assert {line["variance"] for line in view["lines"]} == {"match"}

    view = _post(client, session["id"], "reopen")
    assert view["status"] == "open"
    assert len(view["lines"]) == 3
    response = client.delete(f"{URL}/{session['id']}/devices/{case.id}")
    assert response.status_code == 200
    view = _post(client, session["id"], "submit")
    assert _lines(view)["STC-CASE-1"]["variance"] == "missing"
    view = _post(client, session["id"], "cancel")
    assert view["status"] == "cancelled"
    assert _scan(client, session["id"], "STC-1", shelf.id).status_code == 409


def test_case_contents_without_a_location_are_not_unexpected(client, db_session):
    db = db_session
    shelf = _zone(db, "STK-A")
    product = _product(db, "STK-P")
    case = _device(db, _product(db, "STK-CASE", product_type="case"), "STK-CASE-1", shelf)
    packed = _device(db, product, "STK-1", None, case_device_id=case.id)

    session = _create(client, scope_zone_id=shelf.id)
    assert _scan(client, session["id"], "STK-CASE-1", shelf.id).json()["counted_devices"] == 2
    view = _post(client, session["id"], "submit")
    assert _lines(view)["STK-1"]["variance"] == "match"
    read = next(row for row in view["counted_devices"] if row["device_id"] == packed.id)
    assert read["case_device_id"] == case.id
    assert read["case_label"] == "STK-CASE-1"


def test_cycle_count_suggests_zones_not_counted_longest(client, db_session):
    db = db_session
    counted = _zone(db, "STS-COUNTED")
    never = _zone(db, "STS-NEVER")
    product = _product(db, "STS-P", replace_cost=Decimal(50))
    _device(db, product, "STS-1", counted)
    _device(db, product, "STS-2", never)

    session = _create(client, scope_zone_id=counted.id)
    _scan(client, session["id"], "STS-1", counted.id)
    _post(client, session["id"], "submit")
    _post(client, session["id"], "apply")

    rows = client.get(f"{URL}/suggestions").json()
    ids = [row["zone_id"] for row in rows]
    assert ids.index(never.id) < ids.index(counted.id)
    assert rows[ids.index(never.id)]["last_counted_at"] is None
    assert rows[ids.index(counted.id)]["last_counted_at"] is not None


def test_device_from_another_site_is_listed_not_moved(client, db_session):
    from app.domain.inventory.models import Site

    db = db_session
    home = Site(code="STX-HOME", name="Home", is_default=True)
    away = Site(code="STX-AWAY", name="Away")
    db.add_all([home, away])
    db.commit()
    here = Zone(name="Here", code="STX-HERE", site_id=home.id)
    there = Zone(name="There", code="STX-THERE", site_id=away.id)
    db.add_all([here, there])
    db.commit()
    product = _product(db, "STX-P")
    device = _device(db, product, "STX-1", there)
    lost = _device(db, product, "STX-2", there, status="missing")

    session = _create(client, scope_zone_id=here.id)
    assert _scan(client, session["id"], "STX-1", here.id).status_code == 200
    assert _scan(client, session["id"], "STX-2", here.id).status_code == 200
    view = _post(client, session["id"], "submit")
    lines = _lines(view)
    assert lines["STX-1"]["variance"] == "other_site"
    assert not lines["STX-1"]["actionable"]
    # A lost device can't go on a transfer: found at another site, it is found there.
    assert lines["STX-2"]["variance"] == "found"
    result = _post(client, session["id"], "apply")
    assert result["applied"] == 1
    db.expire_all()
    assert db.get(Device, device.id).location_zone_id == there.id
    assert db.get(Device, lost.id).status == "available"
    assert db.get(Device, lost.id).location_zone_id == here.id


def test_offline_count_keeps_the_shelf_the_phone_saw(client, db_session):
    db = db_session
    shelf = _zone(db, "STO-A")
    cable = _product(db, "STO-CABLE", tracking_mode="bulk")
    _level(db, cable, shelf, 6)  # 4 went out after the phone counted 10 of 10
    session = _create(client, scope_zone_id=shelf.id)
    response = client.put(
        f"{URL}/{session['id']}/quantities",
        json={"product_id": cable.id, "zone_id": shelf.id, "counted": 10, "expected": 10},
    )
    assert response.status_code == 200, response.text
    view = _post(client, session["id"], "submit")
    assert _lines(view)[f"{cable.id}@{shelf.id}"]["variance"] == "match"


def test_count_whose_location_was_deleted_cannot_be_applied(client, db_session):
    db = db_session
    shelf = _zone(db, "STD-A")
    other = _zone(db, "STD-B")
    _device(db, _product(db, "STD-P"), "STD-1", other)
    session = _create(client, scope_zone_id=shelf.id)
    # Postgres sets scope_zone_id to NULL when the zone is deleted (SQLite here doesn't).
    from app.domain.inventory.models import StocktakeSession

    db.get(StocktakeSession, session["id"]).scope_zone_id = None
    db.delete(db.get(Zone, shelf.id))
    db.commit()
    response = client.post(f"{URL}/{session['id']}/submit")
    assert response.status_code == 409
    assert response.json()["message_code"] == "stocktake_scope_lost"


def test_device_map_position_is_kept_and_reset_when_it_moves(client, db_session):
    db = db_session
    shelf = _zone(db, "MAP-A")
    other = _zone(db, "MAP-B")
    device = _device(db, _product(db, "MAP-P"), "MAP-1", shelf)

    response = client.put(f"/api/v1/inventory/devices/{device.id}", json={"map_x": 40, "map_y": -25, "map_rotation": 90})
    assert response.status_code == 200
    assert (response.json()["map_x"], response.json()["map_y"]) == (40, -25)

    assert response.json()["map_rotation"] == 90
    response = client.put(f"/api/v1/inventory/devices/{device.id}", json={"notes": "x"})
    assert (response.json()["map_x"], response.json()["map_y"], response.json()["map_rotation"]) == (40, -25, 90)

    response = client.put(f"/api/v1/inventory/devices/{device.id}", json={"location_zone_id": other.id})
    assert response.status_code == 200
    assert response.json()["map_x"] is None and response.json()["map_y"] is None and response.json()["map_rotation"] is None

    response = client.put(f"/api/v1/inventory/devices/{device.id}", json={"map_x": 10**7})
    assert response.status_code == 422
    response = client.put(f"/api/v1/inventory/devices/{device.id}", json={"map_rotation": 360})
    assert response.status_code == 422


def test_device_map_position_is_reset_whichever_path_changes_the_location(client, db_session):
    db = db_session
    a = _zone(db, "MAPR-A")
    b = _zone(db, "MAPR-B")
    device = _device(db, _product(db, "MAPR-P"), "MAPR-1", a, map_x=5, map_y=6, map_rotation=45)

    device.location_zone_id = a.id  # unchanged: keeps its spot
    db.commit()
    assert (device.map_x, device.map_y, device.map_rotation) == (5, 6, 45)

    device.location_zone_id = b.id  # set directly, as transfers and returns do
    db.commit()
    db.refresh(device)
    assert (device.map_x, device.map_y, device.map_rotation) == (None, None, None)


def test_device_can_be_stacked_on_another_and_raised_and_is_reset_when_it_moves(client, db_session):
    db = db_session
    shelf = _zone(db, "STK-A")
    other = _zone(db, "STK-B")
    product = _product(db, "STK-P")
    base = _device(db, product, "STK-1", shelf)
    top = _device(db, product, "STK-2", shelf)
    url = f"/api/v1/inventory/devices/{top.id}"

    response = client.put(url, json={"map_z": 25, "map_on_device_id": base.id})
    assert response.status_code == 200, response.text
    assert (response.json()["map_z"], response.json()["map_on_device_id"]) == (25, base.id)

    kept = client.put(url, json={"notes": "x"}).json()
    assert kept["map_on_device_id"] == base.id  # kept
    result = client.put(url, json={"map_on_device_id": top.id})
    assert result.status_code == 400  # not on itself
    result = client.put(url, json={"map_on_device_id": 987654})
    assert result.status_code == 400  # a device that exists
    result = client.put(url, json={"map_z": -1})
    assert result.status_code == 422

    moved = client.put(url, json={"location_zone_id": other.id}).json()
    assert moved["map_z"] is None and moved["map_on_device_id"] is None


def test_stacks_cannot_loop_and_what_stands_on_a_device_is_released_when_it_moves(client, db_session):
    db = db_session
    shelf = _zone(db, "LOOP-A")
    other = _zone(db, "LOOP-B")
    product = _product(db, "LOOP-P")
    a, b, c = (_device(db, product, f"LOOP-{n}", shelf) for n in (1, 2, 3))
    put = lambda d, body: client.put(f"/api/v1/inventory/devices/{d.id}", json=body)  # noqa: E731
    result = put(b, {"map_on_device_id": a.id})
    assert result.status_code == 200  # b on a
    result = put(c, {"map_on_device_id": b.id, "map_z": 10})
    assert result.status_code == 200  # c on b on a
    result = put(a, {"map_on_device_id": b.id})
    assert result.status_code == 400  # a on b would loop
    result = put(a, {"map_on_device_id": c.id})
    assert result.status_code == 400  # and so would a on c, through b

    # b leaves for another room: c, which stood on b, is released; b is no longer on a.
    result = put(b, {"location_zone_id": other.id})
    assert result.status_code == 200
    db.expire_all()
    assert db.get(type(c), c.id).map_on_device_id is None
    assert db.get(type(c), c.id).map_z is None
    assert db.get(type(b), b.id).map_on_device_id is None


def test_a_new_device_cannot_stand_on_a_device_that_does_not_exist(client, db_session):
    product = _product(db_session, "NEWSTK-P")
    body = {"product_id": product.id, "asset_tag": "NEWSTK-1", "map_on_device_id": 987654}
    result = client.post("/api/v1/inventory/devices", json=body)
    assert result.status_code == 400


def test_layout_numbers_are_bounded(client, db_session):
    room = _zone(db_session, "BND-A")
    url = "/api/v1/inventory/zones/layout/bulk"
    for bad in ({"pos_x": 3_000_000_000}, {"map_width": -5}, {"color": "x" * 30}, {"rotation": 99999}):
        result = client.put(url, json={"items": [{"id": room.id, **bad}]})
        assert result.status_code == 422, bad
    result = client.put(url, json={"items": [{"id": room.id, "pos_x": 500, "color": "#ff0000"}]})
    assert result.status_code == 200


def test_locations_are_named_with_their_full_path(client, db_session):
    """Many racks have a shelf called "2", so only the path says which one is meant."""
    db = db_session
    racks = [_zone(db, f"PATH-{letter}") for letter in "AB"]
    shelves = []
    for rack in racks:
        shelf = Zone(name="2", code=f"{rack.code}-2", parent_id=rack.id)
        db.add(shelf)
        db.commit()
        shelves.append(shelf)
    product = _product(db, "PATH-P")
    _device(db, product, "PATH-1", shelves[0])

    session = _create(client, scope_zone_id=shelves[0].id)
    assert session["name"] == session["scope_zone_name"] == "Shelf PATH-A / 2"
    view = client.get(f"{URL}/{session['id']}").json()
    assert view["expected_devices"][0]["zone_name"] == "Shelf PATH-A / 2"

    refused = _scan(client, session["id"], "PATH-1", shelves[1].id)
    assert refused.json()["message_params"]["zone"] == "Shelf PATH-B / 2"

    moved = client.post(SCAN_URL, json={"scan_code": "PATH-1", "action": "move", "zone_id": shelves[1].id}).json()
    assert moved["message_params"]["zone"] == "Shelf PATH-B / 2"
