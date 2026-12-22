"""Tests for case suggestions, reclaimable excess and buffered overlap windows."""
from datetime import date

from app.domain.integrations.links import set_product_link
from app.domain.cases.settings import get_case_rules, get_date_buffers
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.models import Device, Product, ProductComponent
from app.domain.jobs.models import Job, JobRequirement


def _product(db, sku, name="Gear", product_type="equipment"):
    product = Product(sku=sku, name=name, product_type=product_type)
    db.add(product)
    db.commit()
    return product


def _case(db, sku, contents: list[tuple[Product, int]]):
    case = _product(db, sku, name=f"Case {sku}", product_type="case")
    for product, quantity in contents:
        db.add(
            ProductComponent(
                parent_product_id=case.id,
                component_product_id=product.id,
                quantity=quantity,
                is_scannable=True,
            )
        )
    db.commit()
    return case


def _job(db, code, start, end):
    job = Job(job_code=code, start_date=start, end_date=end, status="confirmed")
    db.add(job)
    db.commit()
    return job


def _requirement(db, job, product, quantity, picked=0):
    requirement = JobRequirement(
        job_id=job.id,
        product_id=product.id,
        quantity_required=quantity,
        quantity_picked=picked,
        source="manual",
    )
    db.add(requirement)
    db.commit()
    return requirement


def _devices(db, product, count, prefix):
    for index in range(count):
        db.add(Device(product_id=product.id, asset_tag=f"{prefix}-{index}", status="available"))
    db.commit()


def test_prepacked_case_covers_needed_quantity_without_changing_billed_amount(client, db_session):
    led = _product(db_session, "LED-1", "LED bar")
    case = _case(db_session, "CASE-8", [(led, 8)])
    job = _job(db_session, "CASE-J1", date(2026, 7, 10), date(2026, 7, 12))
    requirement = _requirement(db_session, job, led, 4)
    _devices(db_session, led, 8, "LED")
    case_device = Device(product_id=case.id, asset_tag="CASE-8-1", status="available")
    db_session.add(case_device)
    db_session.commit()

    suggestions = client.get(f"/api/v1/cases/jobs/{job.id}/suggestions")
    assert suggestions.status_code == 200, suggestions.text
    body = suggestions.json()
    assert len(body["suggestions"]) == 1
    suggestion = body["suggestions"][0]
    assert suggestion["tier"] == "grouping"
    assert suggestion["case_product_id"] == case.id
    assert "Covers 4 of 4 needed LED bar" in suggestion["reason"]
    assert suggestion["coverage"][0]["case_units"] == 8
    assert suggestion["excess_units"] == 4

    # Confirming the case through the existing device endpoint must not change billing.
    led_device = db_session.query(Device).filter(Device.product_id == led.id).first()
    updated = client.put(
        f"/api/v1/inventory/devices/{led_device.id}",
        json={"case_device_id": case_device.id},
    )
    assert updated.status_code == 200, updated.text
    db_session.expire_all()
    assert db_session.get(JobRequirement, requirement.id).quantity_required == 4


def test_prefers_physical_case_device_with_least_excess(client, db_session):
    led = _product(db_session, "LED-P", "LED bar")
    case = _case(db_session, "CASE-PHYS", [(led, 8)])
    job = _job(db_session, "CASE-PHYS-J", date(2026, 7, 10), date(2026, 7, 11))
    _requirement(db_session, job, led, 6)
    big = Device(product_id=case.id, asset_tag="CASE-BIG", status="available")
    small = Device(product_id=case.id, asset_tag="CASE-SMALL", status="available")
    db_session.add_all([big, small])
    db_session.commit()
    for index in range(8):
        db_session.add(Device(product_id=led.id, asset_tag=f"IN-BIG-{index}", case_device_id=big.id, status="available"))
    for index in range(6):
        db_session.add(Device(product_id=led.id, asset_tag=f"IN-SMALL-{index}", case_device_id=small.id, status="available"))
    db_session.commit()

    suggestions = client.get(f"/api/v1/cases/jobs/{job.id}/suggestions")
    assert suggestions.status_code == 200, suggestions.text
    suggestions = suggestions.json()["suggestions"]
    assert len(suggestions) == 1
    assert suggestions[0]["case_asset_tag"] == "CASE-SMALL"
    assert suggestions[0]["excess_units"] == 0
    assert suggestions[0]["coverage"][0]["case_units"] == 6


def test_prefers_smallest_case_that_covers_needed_quantity(client, db_session):
    led = _product(db_session, "LED-6", "LED bar")
    _case(db_session, "CASE-8X", [(led, 8)])
    best_case = _case(db_session, "CASE-6X", [(led, 6)])
    job = _job(db_session, "CASE-FIT", date(2026, 7, 10), date(2026, 7, 11))
    _requirement(db_session, job, led, 6)

    suggestions = client.get(f"/api/v1/cases/jobs/{job.id}/suggestions")
    assert suggestions.status_code == 200, suggestions.text
    body = suggestions.json()
    assert len(body["suggestions"]) == 1
    assert body["suggestions"][0]["case_product_id"] == best_case.id
    assert body["suggestions"][0]["excess_units"] == 0


def test_explicit_rule_wins_and_has_readable_reason(client, db_session):
    led = _product(db_session, "LED-R", "Wireless mic")
    case = _case(db_session, "RACK-M", [(led, 4)])
    job = _job(db_session, "CASE-J2", date(2026, 7, 10), date(2026, 7, 11))
    _requirement(db_session, job, led, 2)

    saved = client.put(
        "/api/v1/cases/settings",
        json={
            "dateBuffers": {"pre_days": 1, "post_days": 1},
            "rules": [
                {
                    "id": "rule-1",
                    "matchType": "product",
                    "value": str(led.id),
                    "caseProductId": case.id,
                    "reason": "Always use the wireless mic rack",
                    "enabled": True,
                }
            ],
        },
    )
    assert saved.status_code == 200, saved.text

    suggestions = client.get(f"/api/v1/cases/jobs/{job.id}/suggestions").json()
    assert suggestions["suggestions"][0]["tier"] == "rule"
    assert suggestions["suggestions"][0]["reason"] == "Always use the wireless mic rack"
    assert get_case_rules(db_session)[0]["caseProductId"] == case.id


def test_four_jobs_two_cases_flags_reclaimable_excess_without_blocking(client, db_session):
    led = _product(db_session, "LED-X", "LED bar")
    case_a = _case(db_session, "CASE-A", [(led, 8)])
    case_b = _case(db_session, "CASE-B", [(led, 8)])
    assert case_a.id != case_b.id
    # 12 units for 16 needed: each job reserves 4, so the three overlapping jobs
    # are each 4 units short and can reclaim job A's excess.
    _devices(db_session, led, 12, "LEDX")

    jobs = [
        _job(db_session, f"CASE-{index}", date(2026, 9, 10), date(2026, 9, 12))
        for index in range(4)
    ]
    for index, job in enumerate(jobs):
        response = client.post(
            "/api/v1/jobs/requirements",
            json={"job_id": job.id, "product_id": led.id, "quantity_required": 4},
        )
        assert response.status_code in (200, 201), response.text

    suggestions = client.get(f"/api/v1/cases/jobs/{jobs[0].id}/suggestions")
    assert suggestions.status_code == 200
    assert any("reclaimable" in warning for warning in suggestions.json()["warnings"])

    excess = client.get(f"/api/v1/cases/jobs/{jobs[0].id}/reclaimable-excess")
    assert excess.status_code == 200, excess.text
    assert len(excess.json()) == 1
    entry = excess.json()[0]
    assert entry["excess_units"] == 4
    assert len(entry["overlapping_jobs"]) == 3
    assert all(item["shortfall"] == 4 for item in entry["overlapping_jobs"])
    assert all(item["reclaimable_units"] == 4 for item in entry["overlapping_jobs"])

    availability = client.get(
        "/api/v1/inventory/products/availability",
        params={
            "product_ids": str(led.id),
            "start_date": "2026-09-10",
            "end_date": "2026-09-12",
        },
    )
    assert availability.status_code == 200


def test_configurable_buffers_change_overlap_detection(client, db_session):
    led = _product(db_session, "LED-BUF", "LED bar")
    _devices(db_session, led, 4, "BUF")
    a = _job(db_session, "BUF-A", date(2026, 8, 1), date(2026, 8, 2))
    b = _job(db_session, "BUF-B", date(2026, 8, 5), date(2026, 8, 6))
    _requirement(db_session, a, led, 4)
    _requirement(db_session, b, led, 4)

    assert get_date_buffers(db_session) == {"pre_days": 1, "post_days": 1}
    no_buffers = calculate_product_availability(
        db_session, [led.id], date(2026, 8, 3), date(2026, 8, 4),
        buffers={"pre_days": 0, "post_days": 0},
    )
    assert no_buffers[0]["max_reserved_quantity"] == 0

    saved = client.put(
        "/api/v1/cases/settings",
        json={"dateBuffers": {"pre_days": 2, "post_days": 3}, "rules": []},
    )
    assert saved.status_code == 200, saved.text
    assert get_date_buffers(db_session) == {"pre_days": 2, "post_days": 3}
    with_buffers = calculate_product_availability(
        db_session, [led.id], date(2026, 8, 3), date(2026, 8, 4),
        buffers=get_date_buffers(db_session),
    )
    assert with_buffers[0]["max_reserved_quantity"] == 8


def test_rental_shortages_exclude_target_job_and_apply_shared_buffers(client, db_session):
    led = _product(db_session, "SHORT-1", "Profile light")
    _devices(db_session, led, 4, "SHORT")
    target = _job(db_session, "SHORT-TARGET", date(2026, 9, 10), date(2026, 9, 10))
    nearby = _job(db_session, "SHORT-NEARBY", date(2026, 9, 8), date(2026, 9, 8))
    _requirement(db_session, target, led, 3)
    _requirement(db_session, nearby, led, 2)

    saved = client.put(
        "/api/v1/cases/settings",
        json={"dateBuffers": {"pre_days": 0, "post_days": 2}, "rules": []},
    )
    assert saved.status_code == 200, saved.text

    response = client.get("/api/v1/inventory/rental-shortages")
    assert response.status_code == 200, response.text
    target_shortage = next(row for row in response.json() if row["job_id"] == target.id)
    assert target_shortage["required_quantity"] == 3
    assert target_shortage["available_quantity"] == 2
    assert target_shortage["shortage_quantity"] == 1
    assert target_shortage["buffered_start_date"] == "2026-09-10"
    assert target_shortage["buffered_end_date"] == "2026-09-12"


def test_rental_shortages_suggest_eventory_items_by_category_and_name(client, db_session):
    led = _product(db_session, "SHORT-AUDIO", "Wireless microphone", product_type="equipment")
    led.category = "Audio"
    _requirement(
        db_session,
        _job(db_session, "SHORT-AUDIO-J", date(2026, 9, 10), date(2026, 9, 11)),
        led,
        1,
    )
    eventory_item = Product(
        sku="EV-MIC",
        name="Wireless mic rental",
        category="Audio",
        product_type="rental",
        is_rental_product=True,
        eventory_available_qty=2,
    )
    unrelated_item = Product(
        sku="EV-LIGHT",
        name="Stage light",
        category="Lighting",
        product_type="rental",
        is_rental_product=True,
        eventory_available_qty=5,
    )
    db_session.add_all([eventory_item, unrelated_item])
    db_session.commit()
    set_product_link(db_session, eventory_item, "eventory", "instance-a:mic-1")
    db_session.flush()
    set_product_link(db_session, unrelated_item, "eventory", "instance-a:light-1")
    db_session.commit()

    response = client.get("/api/v1/inventory/rental-shortages")
    assert response.status_code == 200, response.text
    shortage = response.json()[0]
    assert shortage["eventory_suggestions"] == [
        {
            "product_id": eventory_item.id,
            "sku": "EV-MIC",
            "name": "Wireless mic rental",
            "category": "Audio",
            "available_quantity": 2,
            "external_reference": "instance-a:mic-1",
            "match_reason": "same_category",
        }
    ]
