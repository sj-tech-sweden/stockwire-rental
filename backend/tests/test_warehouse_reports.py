"""Warehouse reports (#1010): utilisation, payback, idle stock, shrinkage, maintenance.

The test database is shared between tests, so every test makes its own products
and reads its own rows, in 2025 where no other test writes movements.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from app.domain.inventory.models import (
    DefectReport,
    Device,
    DeviceMaintenance,
    Product,
    StockLevel,
    StockMovement,
    Zone,
)
from app.domain.jobs.models import Job, JobRequirement
from app.domain.reports import warehouse
from app.domain.reports.seed import seed_report_templates

URL = "/api/v1/reports/warehouse"
PERIOD = {"date_from": "2025-01-01", "date_to": "2025-12-31"}


def _at(day: str, hour: int = 12) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, tzinfo=UTC)


def _product(db, sku, **extra):
    product = Product(sku=sku, name=f"Item {sku}", **extra)
    db.add(product)
    db.commit()
    return product


def _device(db, product, tag, **extra):
    extra.setdefault("created_at", _at("2024-06-01"))
    device = Device(product_id=product.id, asset_tag=tag, **extra)
    db.add(device)
    db.commit()
    return device


def _job(db, code, start, end, lines=(), status="completed"):
    job = Job(job_code=code, start_date=date.fromisoformat(start), end_date=date.fromisoformat(end), status=status)
    db.add(job)
    db.flush()
    for product, quantity, unit_price in lines:
        db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=quantity, unit_price=unit_price))
    db.commit()
    return job


def _move(db, reason, at, device=None, product=None, quantity=1, **fields):
    db.add(
        StockMovement(
            reason=reason,
            device_id=device.id if device else None,
            product_id=product.id if product else device.product_id,
            quantity=quantity,
            created_at=_at(at) if isinstance(at, str) else at,
            **fields,
        )
    )
    db.commit()


def _trip(db, device, job, out_day, in_day=None):
    _move(db, "scan_out", out_day, device=device, to_job_id=job.id, from_status="available", to_status="in_use")
    if in_day:
        _move(db, "scan_in", in_day, device=device, from_job_id=job.id, from_status="in_use", to_status="available")


def _row(rows, **match):
    found = [row for row in rows if all(row.get(k) == v for k, v in match.items())]
    assert len(found) == 1, (match, rows)
    return found[0]


def test_utilisation_counts_days_out_over_days_owned(client, db_session):
    db = db_session
    speaker = _product(db, "WR-UTIL")
    busy = _device(db, speaker, "WR-UTIL-1")
    idle = _device(db, speaker, "WR-UTIL-2")
    # Bought mid-year: owned for half the period only.
    late = _device(db, speaker, "WR-UTIL-3", purchase_date=date(2025, 7, 1), created_at=_at("2025-07-01", 0))
    job = _job(db, "WR-UTIL-J", "2025-03-01", "2025-03-10")
    _trip(db, busy, job, "2025-03-01", "2025-03-11")  # 10 days
    _trip(db, late, job, "2025-12-22")  # still out: 10 days to the end of 2025

    report = client.get(f"{URL}/utilisation", params={**PERIOD, "product_id": speaker.id}).json()
    devices = report["devices"]
    assert _row(devices, asset_tag="WR-UTIL-1")["days_out"] == 10.0
    assert _row(devices, asset_tag="WR-UTIL-1")["days_owned"] == 365.0
    assert _row(devices, asset_tag="WR-UTIL-1")["trips"] == 1
    assert _row(devices, asset_tag="WR-UTIL-2")["utilisation"] == 0
    assert _row(devices, asset_tag="WR-UTIL-3")["days_owned"] == 184.0
    assert _row(devices, asset_tag="WR-UTIL-3")["days_out"] == 9.5
    product = _row(report["products"], product_id=speaker.id)
    assert product["units"] == 3
    assert product["days_out"] == 19.5
    assert product["utilisation"] == round(19.5 / (365 + 365 + 184), 4)
    assert idle.id in {row["device_id"] for row in devices}


def test_utilisation_leaves_out_time_after_a_device_was_written_off(client, db_session):
    db = db_session
    amp = _product(db, "WR-GONE")
    gone = _device(db, amp, "WR-GONE-1", status="retired")
    _move(db, "write_off", "2025-04-01", device=gone, from_status="available", to_status="retired")

    report = client.get(f"{URL}/utilisation", params={**PERIOD, "product_id": amp.id}).json()
    # 1 January to 1 April (noon).
    assert _row(report["devices"], asset_tag="WR-GONE-1")["days_owned"] == 90.5


def test_bulk_utilisation_uses_unit_days(client, db_session):
    db = db_session
    zone = Zone(name="WR shelf", code="WR-BULK-Z")
    db.add(zone)
    cable = _product(db, "WR-BULK", tracking_mode="bulk")
    db.add(StockLevel(product_id=cable.id, zone_id=zone.id, on_hand=10))
    db.commit()
    job = _job(db, "WR-BULK-J", "2025-05-01", "2025-05-02")
    _move(db, "scan_out", "2025-05-01", product=cable, quantity=4, from_zone_id=zone.id, to_job_id=job.id)
    _move(db, "scan_in", "2025-05-03", product=cable, quantity=4, from_job_id=job.id, to_zone_id=zone.id)

    report = client.get(f"{URL}/utilisation", params={**PERIOD, "product_id": cable.id}).json()
    row = _row(report["products"], product_id=cable.id)
    assert row["tracking_mode"] == "bulk"
    assert row["units"] == 10
    assert row["days_out"] == 8.0
    assert row["days_owned"] == 3650.0
    assert row["trips"] == 1


def test_payback_shares_a_job_line_between_the_devices_that_went_out(client, db_session):
    db = db_session
    light = _product(db, "WR-PAY", daily_rate=50)
    first = _device(db, light, "WR-PAY-1", purchase_price=Decimal("1000"))
    second = _device(db, light, "WR-PAY-2", purchase_price=Decimal("1000"))
    spare = _device(db, light, "WR-PAY-3", purchase_price=Decimal("1000"))
    # Two units at 100 a day for 3 days: 600, 300 per device.
    paid = _job(db, "WR-PAY-J1", "2025-02-01", "2025-02-03", lines=[(light, 2, Decimal("100"))])
    _trip(db, first, paid, "2025-02-01", "2025-02-04")
    _trip(db, second, paid, "2025-02-01", "2025-02-04")
    # One unit at the day rate (50) for 2 days, but a spare went along too: 100 shared by 2.
    spared = _job(db, "WR-PAY-J2", "2025-03-01", "2025-03-02", lines=[(light, 1, None)])
    _trip(db, first, spared, "2025-03-01", "2025-03-03")
    _trip(db, spare, spared, "2025-03-01", "2025-03-03")
    # A cancelled job earns nothing.
    cancelled = _job(db, "WR-PAY-J3", "2025-04-01", "2025-04-02", lines=[(light, 1, Decimal("900"))], status="cancelled")
    _trip(db, second, cancelled, "2025-04-01", "2025-04-02")

    report = client.get(f"{URL}/payback", params={**PERIOD, "product_id": light.id}).json()
    assert Decimal(str(_row(report["devices"], asset_tag="WR-PAY-1")["revenue"])) == Decimal("350")
    assert Decimal(str(_row(report["devices"], asset_tag="WR-PAY-2")["revenue"])) == Decimal("300")
    assert Decimal(str(_row(report["devices"], asset_tag="WR-PAY-3")["revenue"])) == Decimal("50")
    assert _row(report["devices"], asset_tag="WR-PAY-1")["payback"] == 0.35
    assert Decimal(str(_row(report["devices"], asset_tag="WR-PAY-1")["remaining"])) == Decimal("650")
    product = _row(report["products"], product_id=light.id)
    assert Decimal(str(product["revenue"])) == Decimal("700")
    assert product["payback"] == round(700 / 3000, 4)


def test_idle_lists_owned_stock_not_out_for_months(db_session):
    db = db_session
    mixer = _product(db, "WR-IDLE", replace_cost=Decimal("2500"))
    dusty = _device(db, mixer, "WR-IDLE-1")
    used = _device(db, mixer, "WR-IDLE-2")
    new = _device(db, mixer, "WR-IDLE-3", created_at=_at("2025-11-01"))
    sold = _device(db, mixer, "WR-IDLE-4", status="sold")
    old_job = _job(db, "WR-IDLE-J1", "2025-01-10", "2025-01-11")
    recent_job = _job(db, "WR-IDLE-J2", "2025-11-10", "2025-11-11")
    _trip(db, dusty, old_job, "2025-01-10", "2025-01-12")
    _trip(db, used, recent_job, "2025-11-10", "2025-11-12")

    report = warehouse.idle_report(db, months=6, today=date(2025, 12, 31))
    tags = {row["asset_tag"] for row in report["devices"]}
    assert "WR-IDLE-1" in tags
    assert not tags & {used.asset_tag, new.asset_tag, sold.asset_tag}
    row = _row(report["devices"], asset_tag="WR-IDLE-1")
    assert row["idle_days"] == 353
    assert row["value"] == Decimal("2500.00")
    assert report["cutoff"] == date(2025, 6, 30)


def test_shrinkage_counts_returns_stocktakes_and_corrections(client, db_session):
    db = db_session
    zone = Zone(name="WR shrink", code="WR-SHR-Z")
    db.add(zone)
    db.commit()
    radio = _product(db, "WR-SHR", replace_cost=Decimal("400"))
    tape = _product(db, "WR-SHR-B", tracking_mode="bulk", replace_cost=Decimal("10"))
    lost_on_job = _device(db, radio, "WR-SHR-1")
    lost_in_count = _device(db, radio, "WR-SHR-2")
    retired = _device(db, radio, "WR-SHR-3")
    job = _job(db, "WR-SHR-J", "2025-08-01", "2025-08-02")
    # Missing on return check-in.
    _move(db, "write_off", "2025-08-03", device=lost_on_job, from_job_id=job.id, from_status="in_use", to_status="missing")
    # Missing in a stocktake, then found again.
    _move(db, "stocktake", "2025-09-01", device=lost_in_count, from_status="available", to_status="missing")
    _move(db, "stocktake", "2025-10-01", device=lost_in_count, from_status="missing", to_status="available")
    # Retiring is a disposal, and retiring a missing device doesn't count it twice.
    _move(db, "write_off", "2025-09-15", device=retired, from_status="available", to_status="retired")
    _move(db, "status_change", "2025-09-20", device=lost_on_job, from_status="missing", to_status="retired")
    # Bulk: 5 written off a job as missing, 3 short by hand, 1 over in a stocktake.
    _move(db, "write_off", "2025-08-03", product=tape, quantity=5, from_job_id=job.id)
    _move(db, "adjust", "2025-09-02", product=tape, quantity=3, from_zone_id=zone.id)
    _move(db, "stocktake", "2025-10-02", product=tape, quantity=1, to_zone_id=zone.id)
    # A move between zones is not shrinkage.
    _move(db, "adjust", "2025-10-03", product=tape, quantity=2, from_zone_id=zone.id, to_zone_id=zone.id)

    report = client.get(f"{URL}/shrinkage", params=PERIOD).json()
    radio_row = _row(report["products"], product_id=radio.id)
    assert (radio_row["lost"], radio_row["found"]) == (2, 1)
    assert Decimal(str(radio_row["net_value"])) == Decimal("-400")
    tape_row = _row(report["products"], product_id=tape.id)
    assert (tape_row["lost"], tape_row["found"]) == (8, 1)
    assert Decimal(str(tape_row["lost_value"])) == Decimal("80")

    # The stocktake page keeps showing stocktakes only.
    stocktake_only = client.get("/api/v1/stocktakes/shrinkage", params=PERIOD).json()
    assert _row(stocktake_only["products"], product_id=radio.id)["lost"] == 1
    assert _row(stocktake_only["products"], product_id=tape.id)["lost"] == 0

    by_source = warehouse.shrinkage_report(db, date(2025, 8, 1), date(2025, 10, 31))["sources"]
    assert [row["source"] for row in by_source] == ["stocktake", "check_in", "other"]


def test_maintenance_cost_and_defect_rate(client, db_session):
    db = db_session
    hazer = _product(db, "WR-MNT")
    unit = _device(db, hazer, "WR-MNT-1")
    _device(db, hazer, "WR-MNT-2")
    job = _job(db, "WR-MNT-J", "2025-05-01", "2025-05-02")
    for day in ("2025-05-01", "2025-06-01", "2025-07-01", "2025-08-01"):
        _trip(db, unit, job, day, day[:8] + "02")
    db.add_all(
        [
            DeviceMaintenance(device_id=unit.id, status="completed", completed_date=date(2025, 6, 5), cost=Decimal("300")),
            DeviceMaintenance(device_id=unit.id, status="scheduled", scheduled_date=date(2025, 9, 1), cost=Decimal("50")),
            DeviceMaintenance(device_id=unit.id, status="completed", completed_date=date(2024, 6, 5), cost=Decimal("999")),
            DefectReport(device_id=unit.id, title="Fan noise", created_at=_at("2025-06-01")),
        ]
    )
    db.commit()

    response = client.post(
        f"/api/v1/inventory/maintenance/{db.query(DeviceMaintenance).filter_by(device_id=unit.id, status='scheduled').one().id}/complete",
        json={"completed_date": "2025-09-02", "cost": "75.50"},
    )
    assert response.status_code == 200, response.text
    assert Decimal(str(response.json()["cost"])) == Decimal("75.50")

    report = client.get(f"{URL}/maintenance", params={**PERIOD, "product_id": hazer.id}).json()
    row = _row(report["products"], product_id=hazer.id)
    assert row["maintenance_count"] == 2
    assert Decimal(str(row["maintenance_cost"])) == Decimal("375.50")
    assert Decimal(str(row["cost_per_device"])) == Decimal("187.75")
    assert row["defects"] == 1
    assert row["rentals"] == 4
    assert row["defect_rate"] == 0.25


def test_report_generator_renders_the_warehouse_templates(client, db_session):
    db = db_session
    seed_report_templates(db)
    gear = _product(db, "WR-GEN", replace_cost=Decimal("100"))
    device = _device(db, gear, "WR-GEN-1", purchase_price=Decimal("80"))
    job = _job(db, "WR-GEN-J", "2025-03-01", "2025-03-01", lines=[(gear, 1, Decimal("40"))])
    _trip(db, device, job, "2025-03-01", "2025-03-02")

    templates = {row["name"]: row for row in client.get("/api/v1/reports/templates").json()}
    for name in ("Asset Utilization & Idle Stock", "Equipment Payback", "Shrinkage Report", "Maintenance Cost & Defect Rate"):
        assert templates[name]["data_source_type"] == "warehouse_report"
        for fmt in ("pdf", "csv"):
            response = client.post(
                "/api/v1/reports/generate",
                json={
                    "template_id": templates[name]["id"],
                    "entity_type": "warehouse_report",
                    "entity_id": 0,
                    "format": fmt,
                    "params": PERIOD,
                },
            )
            assert response.status_code == 200, (name, fmt, response.text)

    preview = client.post(
        "/api/v1/reports/preview",
        json={
            "template_id": templates["Equipment Payback"]["id"],
            "entity_type": "warehouse_report",
            "entity_id": 0,
            "format": "html",
            "language": "sv",
            "params": PERIOD,
        },
    )
    assert preview.status_code == 200, preview.text
    assert "ÅTERBETALNING AV UTRUSTNING" in preview.text
    assert "WR-GEN-1" in preview.text

    designer = client.get(
        f"/api/v1/reports/templates/{templates['Equipment Payback']['id']}/preview",
        params={"entity_type": "warehouse_report", "entity_id": 0, **PERIOD},
    )
    assert designer.status_code == 200, designer.text
    assert designer.json()["context"]["period"]["date_to"] == "2025-12-31"

    context = warehouse.report_context(db, PERIOD)
    row = _row(context["payback"]["devices"], asset_tag="WR-GEN-1")
    assert row["revenue"] == "40.00"
    assert row["payback_pct"] == "50.0 %"
    assert context["period"]["date_from"] == "2025-01-01"


def test_dashboard_summary(client, db_session):
    response = client.get(f"{URL}/summary")
    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {"utilisation", "idle", "shrinkage"}
    assert data["idle"]["months"] == 6


def test_utilisation_judges_ownership_from_the_ledger_not_todays_status(client, db_session):
    db = db_session
    desk = _product(db, "WR-OWN")
    # Missing since 2026: still owned for all of 2025.
    later = _device(db, desk, "WR-OWN-1", status="missing")
    _move(db, "write_off", "2026-03-01", device=later, from_status="available", to_status="missing")
    # Missing for 30 days in 2025, then found: those days are not owned.
    found = _device(db, desk, "WR-OWN-2")
    _move(db, "write_off", "2025-05-01", device=found, from_status="available", to_status="missing")
    _move(db, "stocktake", "2025-05-31", device=found, from_status="missing", to_status="available")
    # Sold before the ledger began, with no retire date: never counted.
    _device(db, desk, "WR-OWN-3", status="sold")

    report = client.get(f"{URL}/utilisation", params={**PERIOD, "product_id": desk.id}).json()
    assert _row(report["devices"], asset_tag="WR-OWN-1")["days_owned"] == 365.0
    assert _row(report["devices"], asset_tag="WR-OWN-2")["days_owned"] == 335.0
    assert "WR-OWN-3" not in {row["asset_tag"] for row in report["devices"]}


def test_product_payback_counts_only_devices_with_a_price(client, db_session):
    db = db_session
    stand = _product(db, "WR-PRICE")
    priced = _device(db, stand, "WR-PRICE-1", purchase_price=Decimal("1000"))
    unpriced = _device(db, stand, "WR-PRICE-2")
    job = _job(db, "WR-PRICE-J", "2025-02-01", "2025-02-05", lines=[(stand, 2, Decimal("100"))])
    _trip(db, priced, job, "2025-02-01", "2025-02-06")
    _trip(db, unpriced, job, "2025-02-01", "2025-02-06")

    product = _row(client.get(f"{URL}/payback", params={**PERIOD, "product_id": stand.id}).json()["products"], product_id=stand.id)
    assert Decimal(str(product["revenue"])) == Decimal("1000")
    assert product["payback"] == 0.5


def test_idle_for_a_past_date_uses_the_ledger_as_it_was_then(db_session):
    db = db_session
    case = _product(db, "WR-PAST")
    # Idle in the first half of 2025, out in July: idle as of 30 June.
    july = _device(db, case, "WR-PAST-1")
    job = _job(db, "WR-PAST-J", "2025-07-05", "2025-07-06")
    _trip(db, july, job, "2025-07-05", "2025-07-07")
    # Sold in August: still stock on 30 June.
    sold = _device(db, case, "WR-PAST-2", status="sold")
    _move(db, "write_off", "2025-08-01", device=sold, from_status="available", to_status="sold")
    # Out on a job over 30 June: not idle then.
    busy = _device(db, case, "WR-PAST-3")
    _trip(db, busy, job, "2024-12-20", "2025-07-02")

    tags = {row["asset_tag"] for row in warehouse.idle_report(db, months=6, today=date(2025, 6, 30))["devices"]}
    assert {"WR-PAST-1", "WR-PAST-2"} <= tags
    assert "WR-PAST-3" not in tags
    later = {row["asset_tag"] for row in warehouse.idle_report(db, months=3, today=date(2025, 9, 30))["devices"]}
    assert not later & {"WR-PAST-1", "WR-PAST-2"}
