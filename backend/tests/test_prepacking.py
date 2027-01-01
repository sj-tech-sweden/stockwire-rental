"""Packing a job in two steps: prepack in cases, load them in a vehicle, unload and unpack."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.domain.inventory.models import Device, Product, StockLevel, Zone
from app.domain.jobs import prepacking
from app.domain.jobs.models import Job, JobRequirement, JobVehicleLoad, PackedItem
from app.domain.route_planner.models import DeliveryRoute, RouteStop, RouteVehicle, Vehicle

PACKING = "/api/v1/warehouse/packing"
UNPACK = "/api/v1/warehouse/unpack"
ROUTES = "/api/v1/route-planner"


@pytest.fixture()
def gear(db_session, valkey_fake):
    """Two jobs, two empty cases, CASE-P that normally holds IN-P, loose mics, cables and hired lamps."""
    db = db_session
    case_product = Product(
        sku="PP-CASE", name="Flight case", product_type="case", weight_kg=20, height_cm=100, width_cm=100, depth_cm=100
    )
    mic = Product(sku="PP-MIC", name="Microphone", product_type="equipment", weight_kg=1, height_cm=10, width_cm=10, depth_cm=10)
    cable = Product(sku="PP-CABLE", name="Cable", product_type="equipment", tracking_mode="bulk", weight_kg=2)
    rental = Product(sku="PP-RENT", name="Hired lamp", product_type="rental", is_rental_product=True, rental_on_hand=3)
    shelf, dock = Zone(name="Shelf", code="PP-Z"), Zone(name="Dock", code="PP-D")
    jobs = {
        code: Job(job_code=code, start_date=date(2026, 12, day), end_date=date(2026, 12, day + 2), status="confirmed")
        for code, day in (("PP-1", 10), ("PP-2", 20))
    }
    van, truck = Vehicle(name="Van", vehicle_type="van", max_weight_kg=30), Vehicle(name="Truck", vehicle_type="truck")
    db.add_all([case_product, mic, cable, rental, shelf, dock, *jobs.values(), van, truck])
    db.flush()
    db.add(StockLevel(product_id=cable.id, zone_id=shelf.id, on_hand=50))
    for product, units in ((mic, 2), (cable, 10), (rental, 2)):
        db.add(JobRequirement(job_id=jobs["PP-1"].id, product_id=product.id, quantity_required=units, quantity_picked=0))

    def device(tag, product, **extra):
        row = Device(product_id=product.id, asset_tag=tag, status="available", location_zone_id=shelf.id, **extra)
        db.add(row)
        db.flush()
        return row

    devices = [device(tag, case_product) for tag in ("CASE-A", "CASE-B", "CASE-P")]
    devices += [device(tag, mic) for tag in ("MIC-1", "MIC-2", "MIC-3")]
    devices.append(device("IN-P", mic, case_device_id=devices[2].id))
    db.commit()
    return {
        "job": jobs["PP-1"].id, "job2": jobs["PP-2"].id, "cable": cable.id, "rental": rental.id, "mic": mic.id,
        "shelf": shelf.id, "dock": dock.id, "van": van.id, "truck": truck.id, "ids": {row.asset_tag: row.id for row in devices},
    }  # fmt: skip


@pytest.fixture()
def scan(client, gear):
    """Scan through a packing session of the given mode."""
    sessions = {}

    def _scan(mode, code, job="job", **extra):
        if (mode, job) not in sessions:
            opened = client.post(f"{PACKING}/jobs/{gear[job]}/session", params={"mode": mode})
            assert opened.status_code == 200, opened.text
            sessions[(mode, job)] = opened.json()["session"]["id"]
        response = client.post(
            f"{PACKING}/sessions/{sessions[(mode, job)]}/scans", json={"scan_id": uuid4().hex, "scan_code": code, **extra}
        )
        assert response.status_code == 200, response.text
        return response.json()

    return _scan


@pytest.fixture()
def packed_case(scan):
    """CASE-A, prepacked with a mic, ten cables and a hired lamp."""
    scan("prepack", "CASE-A", open_case=True)
    scan("prepack", "MIC-1", into_case="CASE-A")
    scan("prepack", "PP-CABLE", into_case="CASE-A", quantity=10)
    scan("prepack", "PP-RENT", into_case="CASE-A")


def _get(client, url):
    response = client.get(url)
    assert response.status_code == 200, response.text
    return response.json()


def _view(client, gear, job="job"):
    return _get(client, f"{PACKING}/jobs/{gear[job]}/prepacked")


def _where(view):
    return {line["asset_tag"] or line["product_name"]: (line["case_tag"], line["quantity"]) for line in view["lines"]}


def _device(db, gear, tag):
    db.expire_all()
    return db.get(Device, gear["ids"][tag])


def _shelf(db, gear):
    db.expire_all()
    return db.query(StockLevel).filter_by(product_id=gear["cable"], zone_id=gear["shelf"]).one().on_hand


def _loads(client, gear):
    view = _get(client, f"{PACKING}/jobs/{gear['job']}/loads")
    return view, {row["asset_tag"] or row["product_name"]: row for row in view["entries"]}


def _lines(result):
    return {line["product_name"]: line for line in result["snapshot"]["lines"]}


# --- Prepacking -------------------------------------------------------------------


def test_prepacked_gear_stays_in_the_warehouse(client, db_session, gear, scan, packed_case):
    view = _view(client, gear)
    assert _where(view) == {
        "CASE-A": (None, 1), "MIC-1": ("CASE-A", 1), "Cable": ("CASE-A", 10), "Hired lamp": ("CASE-A", 1),
    }  # fmt: skip
    assert (view["needed"], view["prepacked"], view["loaded"]) == (14, 12, 0)
    device = _device(db_session, gear, "MIC-1")
    assert (device.current_job_id, device.status, device.case_device_id) == (None, "available", None)
    assert _shelf(db_session, gear) == 40
    assert db_session.get(Product, gear["rental"]).rental_on_hand == 3
    job = _get(client, f"/api/v1/jobs/{gear['job']}")
    assert job["status"] == "confirmed"


def test_the_packing_list_counts_what_is_prepacked(client, gear, scan, packed_case):
    line = _lines(scan("prepack", "MIC-2"))["Microphone"]
    assert (line["packed"], line["prepacked"], line["remaining"], line["complete"]) == (0, 2, 0, True)
    line = _lines(scan("pack", "MIC-2"))["Microphone"]
    assert (line["packed"], line["prepacked"], line["remaining"], line["complete"]) == (1, 1, 0, False)
    extra = scan("prepack", "MIC-3")
    assert (extra["result"], extra["warnings"]) == ("packed", ["over_pack"])


def test_a_prepacked_case_takes_what_it_normally_holds(client, gear, scan):
    scan("prepack", "CASE-P")
    assert _where(_view(client, gear)) == {"CASE-P": (None, 1), "IN-P": ("CASE-P", 1)}


def test_scanning_twice_says_so_and_another_open_case_moves_it(client, gear, scan, packed_case):
    again = scan("prepack", "MIC-1", into_case="CASE-A")
    assert (again["result"], again["message_code"]) == ("already_packed", "already_prepacked")
    scan("prepack", "CASE-B", open_case=True)
    assert scan("prepack", "MIC-1", into_case="CASE-B")["message_code"] == "packed_in_case"
    assert _where(_view(client, gear))["MIC-1"] == ("CASE-B", 1)
    scan("prepack", "CASE-B", into_case="CASE-A")
    assert scan("prepack", "CASE-A", into_case="CASE-B")["message_code"] == "move_into_itself"


def test_more_than_there_is_cannot_be_prepacked(client, db_session, gear, scan):
    assert scan("prepack", "PP-RENT", quantity=4)["message_code"] == "rental_none_on_hand"
    scan("prepack", "PP-RENT", quantity=2)
    assert scan("prepack", "PP-RENT", quantity=2, job="job2")["message_code"] == "rental_none_on_hand"
    assert scan("prepack", "PP-CABLE", quantity=51)["result"] == "rejected"
    assert _shelf(db_session, gear) == 50


def test_undo_puts_everything_back(client, db_session, gear, scan, packed_case):
    case = next(line for line in _view(client, gear)["lines"] if line["asset_tag"] == "CASE-A")
    response = client.post(f"{PACKING}/jobs/{gear['job']}/prepacked/undo", json={"item_ids": [case["id"]]})
    assert response.status_code == 200, response.text
    assert response.json()["lines"] == []
    assert _shelf(db_session, gear) == 50


def test_a_waiting_place_does_not_move_the_case(client, db_session, gear, scan, packed_case):
    case = next(line for line in _view(client, gear)["lines"] if line["asset_tag"] == "CASE-A")
    url = f"{PACKING}/jobs/{gear['job']}/prepacked/{case['id']}/place"
    lines = client.put(url, json={"zone_id": gear["dock"]}).json()["lines"]
    assert next(line for line in lines if line["id"] == case["id"])["waiting_place"] == "Dock"
    assert _device(db_session, gear, "CASE-A").location_zone_id == gear["shelf"]
    assert client.put(url, json={"zone_id": 99999}).status_code == 404


def test_the_pick_list_leaves_out_what_is_prepacked(client, gear, scan, packed_case):
    picks = _get(client, f"{PACKING}/jobs/{gear['job']}/pick-list")
    assert "MIC-1" not in str(picks) and "Cable" not in str(picks)


def test_products_show_what_is_prepacked(client, gear, scan, packed_case):
    product = _get(client, f"/api/v1/inventory/products/{gear['cable']}")
    assert product["packed_quantity"] == 10


# --- Loading ----------------------------------------------------------------------


def test_loading_the_case_sends_out_all_that_is_in_it(client, db_session, gear, scan, packed_case):
    loaded = scan("pack", "CASE-A")
    assert (loaded["result"], loaded["message_code"], loaded["message_params"]["units"]) == ("packed", "case_loaded", 13)
    assert loaded["warnings"] == []
    for tag in ("CASE-A", "MIC-1"):
        device = _device(db_session, gear, tag)
        assert (device.current_job_id, device.status) == (gear["job"], "in_use")
    view = _view(client, gear)
    assert (view["lines"], view["prepacked"], view["loaded"]) == ([], 0, 12)
    assert db_session.get(Product, gear["rental"]).rental_on_hand == 2
    assert _shelf(db_session, gear) == 40
    cases = _get(client, f"{PACKING}/jobs/{gear['job']}/cases")["cases"]
    inside = {line["asset_tag"] or line["product_name"]: line["quantity"] for line in cases[0]["lines"]}
    assert inside == {"MIC-1": 1, "Cable": 10, "Hired lamp": 1}


def test_loose_prepacked_units_go_out_before_more_leave_the_shelf(client, db_session, gear, scan):
    scan("prepack", "PP-CABLE", quantity=6)
    scan("pack", "PP-CABLE", quantity=8)
    assert _shelf(db_session, gear) == 42
    assert _view(client, gear)["lines"] == []


def test_what_broke_stays_behind_and_is_shown(client, db_session, gear, scan, packed_case):
    _device(db_session, gear, "MIC-1").status = "maintenance"
    db_session.commit()
    line = next(line for line in _view(client, gear)["lines"] if line["asset_tag"] == "MIC-1")
    assert line["problem"] == "maintenance"
    assert _view(client, gear)["prepacked"] == 11
    loaded = scan("pack", "CASE-A")
    assert loaded["message_params"]["left"] == "MIC-1"
    assert _device(db_session, gear, "MIC-1").current_job_id is None


def test_the_case_goes_out_with_its_usual_gear_when_only_one_thing_was_prepacked(client, db_session, gear, scan):
    scan("prepack", "IN-P")
    loaded = scan("pack", "CASE-P")
    assert loaded["result"] == "packed"
    assert _device(db_session, gear, "IN-P").current_job_id == gear["job"]
    assert _view(client, gear)["lines"] == []


# --- Another job ------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["pack", "prepack"])
def test_another_job_takes_it_only_after_a_yes(client, db_session, gear, scan, packed_case, mode):
    refused = scan(mode, "CASE-A", job="job2")
    assert (refused["result"], refused["message_code"]) == ("rejected", "prepacked_for_other_job")
    assert refused["message_params"]["job"] == "PP-1"
    assert scan(mode, "CASE-A", job="job2", take_prepacked=True)["result"] == "packed"
    view = _view(client, gear)
    assert view["lines"] == [] and view["prepacked"] == 0
    assert {line["taken_by_job_code"] for line in view["taken"]} == {"PP-2"}
    assert sum(line["quantity"] for line in view["taken"]) == 13
    # Packing another in its place settles the note.
    scan("prepack", "MIC-2")
    assert "MIC-1" not in {line["asset_tag"] for line in _view(client, gear)["taken"]}


def test_unpacking_the_last_thing_frees_the_case(client, db_session, gear, scan):
    scan("prepack", "CASE-P", open_case=True)
    scan("prepack", "MIC-1", into_case="CASE-P")
    db_session.get(Job, gear["job"]).status = "cancelled"
    db_session.commit()
    assert [line["asset_tag"] for line in _get(client, UNPACK)[0]["lines"]] == ["MIC-1"]
    client.post(f"{UNPACK}/scan", json={"scan_code": "MIC-1"})
    assert _get(client, UNPACK) == []
    assert db_session.query(PackedItem).count() == 0


def test_a_case_holds_gear_for_one_job(client, gear, scan, packed_case):
    refused = scan("prepack", "MIC-2", job="job2", into_case="CASE-A")
    assert (refused["result"], refused["message_code"]) == ("rejected", "prepacked_for_other_job")


def test_one_thing_can_be_taken_out_of_the_case(client, db_session, gear, scan, packed_case):
    scan("pack", "MIC-1", job="job2", take_prepacked=True)
    assert set(_where(_view(client, gear))) == {"CASE-A", "Cable", "Hired lamp"}
    assert _device(db_session, gear, "MIC-1").current_job_id == gear["job2"]


def test_a_cancelled_job_leaves_its_gear_to_unpack(client, db_session, gear, scan, packed_case):
    db_session.get(Job, gear["job"]).status = "cancelled"
    db_session.commit()
    group = _get(client, UNPACK)[0]
    assert (group["case_tag"], group["job_code"], group["reason"]) == ("CASE-A", "PP-1", "cancelled")
    assert (group["case_place"], len(group["lines"])) == ("Shelf", 3)
    # Another job can take loose gear freely, but a case with something in it asks first.
    assert scan("pack", "MIC-1", job="job2")["result"] == "packed"
    assert scan("pack", "CASE-A", job="job2")["message_code"] == "case_not_unpacked"
    assert scan("pack", "CASE-A", job="job2", take_prepacked=True)["result"] == "packed"
    assert _get(client, UNPACK) == []


# --- Vehicles ---------------------------------------------------------------------


def test_vehicle_when_loading(client, gear, scan, packed_case):
    loaded = scan("pack", "CASE-A", vehicle_id=gear["van"])
    assert loaded["message_params"]["vehicle"] == "Van"
    scan("pack", "MIC-2", vehicle_id=gear["truck"])
    scan("pack", "MIC-3")
    _view_, entries = _loads(client, gear)
    assert [share["vehicle_id"] for share in entries["CASE-A"]["out"]] == [gear["van"]]
    assert entries["CASE-A"]["weight_kg"] == 41 and entries["CASE-A"]["contents"] == 12
    assert entries["CASE-A"]["unmeasured"] == ["Hired lamp"]
    assert [share["vehicle_id"] for share in entries["MIC-2"]["out"]] == [gear["truck"]]
    assert entries["MIC-3"]["out"] == []
    moved = scan("pack", "CASE-A", vehicle_id=gear["truck"])
    assert (moved["result"], moved["message_code"]) == ("packed", "moved_to_vehicle")


def test_the_vehicle_can_be_changed_afterwards(client, gear, scan, packed_case):
    scan("pack", "CASE-A", vehicle_id=gear["van"])
    url = f"{PACKING}/jobs/{gear['job']}/loads"
    body = {"direction": "out", "device_id": gear["ids"]["CASE-A"], "vehicle_id": gear["truck"]}
    assert client.post(url, json=body).json()["entries"][0]["out"][0]["vehicle_id"] == gear["truck"]
    assert client.post(url, json={**body, "vehicle_id": 9999}).status_code == 404
    assert client.post(url, json={"direction": "out"}).status_code == 400


def test_loading_at_the_venue(client, db_session, gear, scan, packed_case):
    scan("pack", "CASE-A", vehicle_id=gear["van"])
    scan("pack", "MIC-2")
    scan("pack", "PP-CABLE", quantity=3)
    assert _loads(client, gear)[0]["left_at_venue"] == 5
    assert scan("load_home", "CASE-A", vehicle_id=gear["truck"])["message_code"] == "loaded_home"
    assert scan("load_home", "CASE-A", vehicle_id=gear["truck"])["result"] == "already_packed"
    assert scan("load_home", "PP-CABLE", quantity=2)["message_code"] == "units_loaded_home"
    assert scan("load_home", "PP-CABLE", quantity=2)["message_code"] == "units_not_at_venue"
    assert scan("load_home", "MIC-3")["message_code"] == "device_not_on_job"
    view, entries = _loads(client, gear)
    assert (view["left_at_venue"], view["anything_loaded_home"]) == (2, True)
    assert entries["CASE-A"]["home"] == [{"vehicle_id": gear["truck"], "quantity": 1}]
    # It is out until it is checked in.
    assert _device(db_session, gear, "CASE-A").current_job_id == gear["job"]
    line = _lines(scan("load_home", "MIC-2"))["Microphone"]
    assert (line["needed"], line["packed"], line["remaining"]) == (1, 1, 0)


# --- Check-in in two steps ---------------------------------------------------------


def test_unload_then_unpack(client, db_session, gear, scan, packed_case):
    scan("pack", "CASE-A")
    unloaded = scan("return", "CASE-A", unload_only=True)
    assert (unloaded["result"], unloaded["message_code"]) == ("packed", "case_unloaded")
    assert _device(db_session, gear, "MIC-1").current_job_id is None
    assert _get(client, f"/api/v1/returns/jobs/{gear['job']}")["outstanding_units"] == 0
    (group,) = _get(client, UNPACK)
    assert (group["case_tag"], group["reason"]) == ("CASE-A", "unloaded")
    places = {line["asset_tag"] or line["product_name"]: (line["place"], line["quantity"]) for line in group["lines"]}
    assert places == {"MIC-1": ("Shelf", 1), "Cable": ("Shelf", 10), "Hired lamp": (None, 1)}
    assert _shelf(db_session, gear) == 40
    assert db_session.get(Product, gear["rental"]).rental_on_hand == 3

    scanned = client.post(f"{UNPACK}/scan", json={"scan_code": "MIC-1"}).json()
    assert (scanned["message_code"], scanned["message_params"]["place"]) == ("unpacked_to", "Shelf")
    assert client.post(f"{UNPACK}/scan", json={"scan_code": "MIC-1"}).status_code == 409
    rest = [line["id"] for line in _get(client, UNPACK)[0]["lines"]]
    assert client.post(UNPACK, json={"item_ids": rest}).json() == []
    assert _shelf(db_session, gear) == 50


def test_unpacking_a_case_with_one_scan(client, db_session, gear, scan, packed_case):
    scan("pack", "CASE-A")
    scan("return", "CASE-A", unload_only=True)
    assert client.post(f"{UNPACK}/scan", json={"scan_code": "CASE-A"}).json()["message_code"] == "case_unpacked"
    assert _get(client, UNPACK) == []
    assert _shelf(db_session, gear) == 50


def test_two_people_unpack_the_same_units(client, db_session, gear, scan, packed_case):
    row = db_session.query(PackedItem).filter_by(product_id=gear["cable"]).one()
    # Somebody else unpacked them after this request read the row.
    db_session.execute(delete(PackedItem).where(PackedItem.id == row.id), execution_options={"synchronize_session": False})
    prepacking.unpack(db_session, [row])
    db_session.commit()
    assert _shelf(db_session, gear) == 40


def test_what_lives_in_the_case_needs_no_unpacking(client, gear, scan):
    scan("prepack", "CASE-P")
    scan("pack", "CASE-P")
    scan("return", "CASE-P", unload_only=True)
    assert _get(client, UNPACK) == []


def test_ordinary_check_in_works_as_before(client, db_session, gear, scan, packed_case):
    scan("pack", "CASE-A")
    scan("return", "CASE-A")
    assert _device(db_session, gear, "MIC-1").current_job_id == gear["job"]
    assert scan("return", "MIC-1")["result"] == "packed"
    assert _get(client, UNPACK) == []


# --- Other parts of the warehouse --------------------------------------------------


def test_deleting_a_product_that_is_prepacked_is_refused(client, gear, scan, packed_case):
    response = client.delete(f"/api/v1/inventory/products/{gear['cable']}")
    assert response.status_code in (400, 409)


def test_prepacked_gear_is_not_missing_in_a_stocktake(client, gear, scan, packed_case):
    url = "/api/v1/stocktakes"
    count = client.post(url, json={"scope_zone_id": gear["shelf"]})
    assert count.status_code == 201, count.text
    expected = {row["asset_tag"] for row in count.json()["expected_devices"]}
    assert "MIC-2" in expected and not {"MIC-1", "CASE-A"} & expected
    view = client.post(f"{url}/{count.json()['id']}/submit").json()
    assert "MIC-1" not in {row["device_label"] for row in view["lines"]}
    applied = client.post(f"{url}/{count.json()['id']}/apply")
    assert applied.status_code == 200, applied.text
    assert set(_where(_view(client, gear))) == {"CASE-A", "MIC-1", "Cable", "Hired lamp"}


# --- Route planner ----------------------------------------------------------------


def _route(db, gear, vehicles=("van",), day=date(2026, 12, 10), name="Out", job="job"):
    route = DeliveryRoute(name=name, start_date=day)
    db.add(route)
    db.flush()
    db.add(RouteStop(route_id=route.id, job_id=gear[job], stop_order=1))
    for vehicle in vehicles:
        db.add(RouteVehicle(route_id=route.id, vehicle_id=gear[vehicle]))
    db.commit()
    return route.id


def test_transport_of_a_job(client, db_session, gear, scan, packed_case):
    out = _route(db_session, gear)
    _route(db_session, gear, vehicles=("truck",), day=date(2026, 12, 12), name="Home")
    transport = _get(client, f"{ROUTES}/jobs/{gear['job']}/transport")
    assert [(route["name"], route["direction"], route["vehicles"][0]["name"]) for route in transport["routes"]] == [
        ("Out", "out", "Van"), ("Home", "home", "Truck"),
    ]  # fmt: skip
    assert (transport["needed"], transport["prepacked"], transport["loaded"]) == (14, 12, 0)
    assert [(row["vehicle_name"], row["units"], row["planned"]) for row in transport["out"]] == [("Van", 0, True)]
    scan("pack", "CASE-A", vehicle_id=gear["van"])
    scan("pack", "MIC-2", vehicle_id=gear["truck"])
    van, truck = _get(client, f"{ROUTES}/jobs/{gear['job']}/transport")["out"]
    assert (van["units"], Decimal(van["weight_kg"]), van["too_heavy"], van["unmeasured"]) == (13, 41, True, ["Hired lamp"])
    assert (truck["vehicle_name"], truck["units"], truck["planned"], truck["too_heavy"]) == ("Truck", 1, False, False)

    stop = _get(client, f"{ROUTES}/routes/{out}")["stops"][0]
    assert (stop["units_needed"], stop["units_prepacked"], stop["units_loaded"]) == (14, 0, 13)
    packing = _get(client, f"{ROUTES}/routes/{out}/packing-list")
    (case,) = packing["stops"][0]["cases"]
    assert (case["asset_tag"], case["state"], case["vehicle_name"]) == ("CASE-A", "loaded", "Van")
    assert {(line["product_name"], line["quantity"]) for line in case["contents"]} == {
        ("Microphone", 1), ("Cable", 10), ("Hired lamp", 1),
    }  # fmt: skip
    assert packing["vehicle_loads"][0]["too_heavy"] is True


def test_the_packing_list_shows_prepacked_cases(client, db_session, gear, scan, packed_case):
    out = _route(db_session, gear)
    (case,) = _get(client, f"{ROUTES}/routes/{out}/packing-list")["stops"][0]["cases"]
    assert (case["state"], case["vehicle_name"], len(case["contents"])) == ("prepacked", None, 3)


def test_the_proposed_vehicle(client, db_session, gear):
    _route(db_session, gear, vehicles=("van",), name="Other", job="job2")
    big = Vehicle(name="Big", vehicle_type="truck", max_weight_kg=5000)
    db_session.add(big)
    db_session.commit()

    def suggest(**extra):
        response = client.post(f"{ROUTES}/suggest-vehicles", json={"job_ids": [gear["job"]], **extra})
        assert response.status_code == 200, response.text
        return response.json()

    first = suggest()[0]
    assert (first["vehicles"][0]["name"], first["unmeasured"]) == ("Van", ["Cable", "Hired lamp"])
    # The van is on another route that day.
    busy = suggest(day="2026-12-10")
    assert busy[0]["vehicles"][0]["name"] == "Big"
    assert next(s for s in busy if s["vehicles"][0]["name"] == "Van")["busy_on"] == ["Other"]
    route = _route(db_session, gear, vehicles=("truck",), day=date(2026, 12, 11))
    assert (suggest(route_id=route)[0]["on_route"], suggest(route_id=route)[0]["vehicles"][0]["name"]) == (True, "Truck")
    assert client.post(f"{ROUTES}/suggest-vehicles", json={"job_ids": [], "route_id": 9999}).status_code == 404


def test_deleting_a_vehicle_keeps_the_job(client, db_session, gear, scan, packed_case):
    scan("pack", "CASE-A", vehicle_id=gear["van"])
    response = client.delete(f"{ROUTES}/vehicles/{gear['van']}")
    assert response.status_code in (200, 204)
    assert _get(client, f"{PACKING}/jobs/{gear['job']}/loads")["entries"]


def test_deleting_the_job_keeps_the_gear_to_unpack(client, db_session, gear, scan, packed_case):
    response = client.delete(f"/api/v1/jobs/{gear['job']}")
    assert response.status_code in (200, 204)
    db_session.expire_all()
    assert db_session.query(JobVehicleLoad).count() == 0
    assert db_session.query(PackedItem).count() == 4
    assert _get(client, UNPACK)[0]["reason"] == "deleted"
