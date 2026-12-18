"""Warehouse dashboard aggregation and per-user layout preferences."""
from datetime import date

from app.domain.inventory.models import Device, Product, ProductComponent
from app.domain.jobs.models import Job, JobRequirement
from app.domain.warehouse.schemas import WIDGET_IDS

TODAY = date(2026, 12, 9)


def _product(db, sku, name):
    product = Product(sku=sku, name=name, product_type="equipment")
    db.add(product)
    db.flush()
    return product


def _job(db, code, start, end, status="confirmed"):
    job = Job(job_code=code, start_date=start, end_date=end, status=status)
    db.add(job)
    db.flush()
    return job


def _requirement(db, job, product, quantity, picked=0):
    db.add(
        JobRequirement(
            job_id=job.id,
            product_id=product.id,
            quantity_required=quantity,
            quantity_picked=picked,
            source="manual",
        )
    )
    db.flush()


def _seed(db):
    cable = _product(db, "WH-CABLE", "XLR cable")
    speaker = _product(db, "WH-SPK", "Speaker")

    packing = _job(db, "WH-PACK", date(2026, 12, 10), date(2026, 12, 12))
    _requirement(db, packing, cable, 4, picked=1)

    upcoming = _job(db, "WH-WEEK", date(2026, 12, 14), date(2026, 12, 15))
    _requirement(db, upcoming, cable, 2)

    returning = _job(db, "WH-RET", date(2026, 12, 5), date(2026, 12, 8))
    _requirement(db, returning, cable, 3, picked=2)

    short = _job(db, "WH-SHORT", date(2026, 12, 11), date(2026, 12, 11))
    _requirement(db, short, speaker, 3)

    db.commit()
    return cable, speaker


def test_dashboard_buckets_jobs_by_window(client, db_session):
    _seed(db_session)

    response = client.get("/api/v1/warehouse/dashboard", params={"today": TODAY.isoformat()})
    assert response.status_code == 200, response.text
    body = response.json()

    packing = {item["job_code"]: item for item in body["packing_today"]}
    assert set(packing) == {"WH-PACK"}
    assert packing["WH-PACK"]["buffered_start"] == "2026-12-09"
    assert packing["WH-PACK"]["units_needed"] == 4
    assert packing["WH-PACK"]["units_packed"] == 1

    # WH-RET ends Dec 8, but its post-job buffer runs to Dec 9, inside this week.
    week_codes = {item["job_code"] for item in body["this_week"]}
    assert {"WH-PACK", "WH-WEEK", "WH-RET"} <= week_codes
    this_week = {item["job_code"]: item for item in body["this_week"]}
    assert this_week["WH-RET"]["end_date"] == "2026-12-08"
    assert this_week["WH-RET"]["buffered_end"] == "2026-12-09"

    returns = {item["job_code"]: item for item in body["returns_due"]}
    assert set(returns) == {"WH-RET"}
    assert returns["WH-RET"]["units_out"] == 2
    assert returns["WH-RET"]["lines_out"] == 1


def test_dashboard_reports_upcoming_shortages(client, db_session):
    _seed(db_session)

    response = client.get("/api/v1/warehouse/dashboard", params={"today": TODAY.isoformat()})
    body = response.json()

    shortages = [item for item in body["shortages"] if item["job_code"] == "WH-SHORT"]
    assert len(shortages) == 1
    assert shortages[0]["needed"] == 3
    assert shortages[0]["available"] == 0
    assert shortages[0]["shortfall"] == 3


def test_dashboard_search_and_status_filters(client, db_session):
    _seed(db_session)

    response = client.get(
        "/api/v1/warehouse/dashboard",
        params={"today": TODAY.isoformat(), "search": "WH-PACK"},
    )
    body = response.json()
    assert [item["job_code"] for item in body["packing_today"]] == ["WH-PACK"]
    assert body["returns_due"] == []

    response = client.get(
        "/api/v1/warehouse/dashboard",
        params={"today": TODAY.isoformat(), "status": ["draft"]},
    )
    assert response.json()["packing_today"] == []


def test_dashboard_surfaces_reclaimable_excess_for_overlapping_jobs(client, db_session):
    led = _product(db_session, "WH-LED", "LED bar")
    case = _product(db_session, "WH-CASE8", "LED case")
    case.product_type = "case"
    db_session.flush()
    db_session.add(ProductComponent(parent_product_id=case.id, component_product_id=led.id, quantity=8, is_scannable=True))
    db_session.add(Device(product_id=case.id, asset_tag="WH-CASE8-1", status="available"))
    for index in range(8):
        db_session.add(Device(product_id=led.id, asset_tag=f"WH-LED-{index}", status="available"))

    packing = _job(db_session, "WH-LED-A", date(2026, 12, 10), date(2026, 12, 12))
    _requirement(db_session, packing, led, 4)
    overlapping = _job(db_session, "WH-LED-B", date(2026, 12, 13), date(2026, 12, 14))
    _requirement(db_session, overlapping, led, 6)
    db_session.commit()

    response = client.get("/api/v1/warehouse/dashboard", params={"today": TODAY.isoformat()})
    assert response.status_code == 200, response.text
    alerts = [item for item in response.json()["case_alerts"] if item["job_code"] == "WH-LED-A"]
    assert len(alerts) == 1
    assert alerts[0]["product_name"] == "LED bar"
    assert alerts[0]["excess_units"] == 4
    overlap = alerts[0]["overlapping_jobs"][0]
    assert overlap["job_code"] == "WH-LED-B"
    # Job B needs 6; 8 devices minus job A's 4 leaves 4 for B, so B is 2 short.
    assert overlap["shortfall"] == 2
    assert overlap["reclaimable_units"] == 2


def test_preferences_default_layout_and_round_trip(client):
    default = client.get("/api/v1/warehouse/preferences")
    assert default.status_code == 200, default.text
    widgets = [item["id"] for item in default.json()["layout"]]
    assert widgets == [
        "packing_today",
        "this_week",
        "case_alerts",
        "returns_due",
        "shortages",
        "live_activity",
        "system_health",
        "inventory_counts",
        "jobs_overview",
        "low_availability",
        "led_snapshot",
        "crew_availability",
        "offline_queue",
        "utilisation",
        "idle_stock",
        "shrinkage",
    ]
    # The warehouse report widgets start hidden.
    hidden = {item["id"] for item in default.json()["layout"] if not item["visible"]}
    assert hidden == {"utilisation", "idle_stock", "shrinkage"}

    payload = {
        "layout": [
            {"id": "shortages", "visible": True, "span": "wide"},
            {"id": "packing_today", "visible": False, "span": "full"},
        ],
        "saved_filters": [{"id": "f1", "name": "Venue A", "search": "Venue A", "statuses": ["confirmed"]}],
        "active_filter_id": "f1",
    }
    saved = client.put("/api/v1/warehouse/preferences", json=payload)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["layout"][0] == {"id": "shortages", "visible": True, "span": "wide"}
    # Widgets missing from the saved layout are appended with their defaults.
    assert {item["id"] for item in body["layout"]} == set(WIDGET_IDS)
    assert body["active_filter_id"] == "f1"
    assert body["saved_filters"][0]["name"] == "Venue A"

    reloaded = client.get("/api/v1/warehouse/preferences").json()
    assert reloaded["layout"][0]["id"] == "shortages"
    assert reloaded["active_filter_id"] == "f1"


def test_preferences_reject_duplicate_widgets_and_unknown_spans(client):
    duplicate = client.put(
        "/api/v1/warehouse/preferences",
        json={
            "layout": [
                {"id": "shortages", "visible": True, "span": "compact"},
                {"id": "shortages", "visible": False, "span": "compact"},
            ],
            "saved_filters": [],
        },
    )
    assert duplicate.status_code == 422

    bad_span = client.put(
        "/api/v1/warehouse/preferences",
        json={"layout": [{"id": "shortages", "visible": True, "span": "huge"}], "saved_filters": []},
    )
    assert bad_span.status_code == 422


def test_preferences_clear_unknown_active_filter(client):
    response = client.put(
        "/api/v1/warehouse/preferences",
        json={
            "layout": [{"id": "returns_due", "visible": True, "span": "compact"}],
            "saved_filters": [],
            "active_filter_id": "missing",
        },
    )
    assert response.status_code == 200
    assert response.json()["active_filter_id"] is None


def test_live_activity_carries_scan_message_codes(client, db_session):
    product = _product(db_session, "WH-LIVE", "Live cable")
    _job(db_session, "WH-LIVE-1", TODAY, TODAY)
    db_session.add(Device(product_id=product.id, asset_tag="WH-LIVE-D1", status="available"))
    db_session.commit()
    scan = {"scan_code": "WH-LIVE-D1", "action": "job_out", "job_code": "WH-LIVE-1"}
    assert client.post("/api/v1/inventory/scan/process", json=scan).json()["success"]

    response = client.get("/api/v1/warehouse/dashboard", params={"today": TODAY.isoformat()})

    item = next(row for row in response.json()["live_activity"] if row["scan_code"] == "WH-LIVE-D1")
    assert item["message_code"] == "scanned_out"
    assert item["message_params"] == {"job": "WH-LIVE-1"}
