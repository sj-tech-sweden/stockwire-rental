"""Regression tests for bulk requirement upserts."""
from decimal import Decimal

from app.domain.inventory.models import Product, VendorProduct
from app.domain.jobs.models import Job, JobRequirement


def _product(db_session, sku: str) -> Product:
    p = Product(sku=sku, name=sku, product_type="equipment")
    db_session.add(p)
    db_session.commit()
    return p


def _vendor_product(db_session, name: str) -> VendorProduct:
    vp = VendorProduct(name=name, sku=name, currency="SEK")
    db_session.add(vp)
    db_session.commit()
    return vp


def _job(db_session, code: str) -> Job:
    job = Job(job_code=code)
    db_session.add(job)
    db_session.commit()
    return job


def test_bulk_upsert_product_requirement(client, db_session):
    job = _job(db_session, "BULK-1")
    product = _product(db_session, "PROD-1")

    resp = client.put(
        f"/api/v1/jobs/{job.id}/requirements/bulk",
        json={
            "items": [
                {
                    "product_id": product.id,
                    "quantity_required": 3,
                    "quantity_picked": 1,
                    "notes": "note",
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data) == 1
    assert data[0]["product_id"] == product.id
    assert data[0]["quantity_required"] == 3
    assert data[0]["vendor_product_id"] is None


def test_bulk_upsert_vendor_product_requirement(client, db_session):
    job = _job(db_session, "BULK-2")
    vp = _vendor_product(db_session, "VP-1")

    resp = client.put(
        f"/api/v1/jobs/{job.id}/requirements/bulk",
        json={
            "items": [
                {
                    "vendor_product_id": vp.id,
                    "unit_price": "123.45",
                    "quantity_required": 2,
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data) == 1
    assert data[0]["product_id"] is None
    assert data[0]["vendor_product_id"] == vp.id
    assert Decimal(data[0]["unit_price"]) == Decimal("123.45")


def test_bulk_upsert_preserves_existing_unit_price(client, db_session):
    job = _job(db_session, "BULK-3")
    product = _product(db_session, "PROD-3")
    req = JobRequirement(
        job_id=job.id,
        product_id=product.id,
        quantity_required=1,
        unit_price=Decimal("99.00"),
    )
    db_session.add(req)
    db_session.commit()

    # Frontend save that does not send unit_price should not wipe it.
    resp = client.put(
        f"/api/v1/jobs/{job.id}/requirements/bulk",
        json={"items": [{"product_id": product.id, "quantity_required": 5}]},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert Decimal(data[0]["unit_price"]) == Decimal("99.00")
    assert data[0]["quantity_required"] == 5


def test_bulk_upsert_deletes_missing_requirements(client, db_session):
    job = _job(db_session, "BULK-4")
    product = _product(db_session, "PROD-4")
    req = JobRequirement(job_id=job.id, product_id=product.id, quantity_required=1)
    db_session.add(req)
    db_session.commit()

    resp = client.put(
        f"/api/v1/jobs/{job.id}/requirements/bulk",
        json={"items": []},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == []


def test_bulk_upsert_keeps_external_rows_a_stale_ui_omits(client, db_session):
    """Stagewire pushes survive a save from a page that loaded before the push."""
    job = _job(db_session, "BULK-5")
    product = _product(db_session, "PROD-5")
    vp = _vendor_product(db_session, "VP-5")
    external = JobRequirement(
        job_id=job.id, product_id=product.id, quantity_required=2, source="external"
    )
    manual = JobRequirement(
        job_id=job.id, vendor_product_id=vp.id, quantity_required=1, source="manual"
    )
    db_session.add_all([external, manual])
    db_session.commit()

    # A tab opened before the Stagewire push does not know about `external`.
    resp = client.put(f"/api/v1/jobs/{job.id}/requirements/bulk", json={"items": []})
    assert resp.status_code == 200, resp.text
    assert [r["id"] for r in resp.json()] == [external.id]


def test_requirement_push_by_api_key_is_external(client, db_session):
    """Integration pushes are tagged external, so the bulk guard recognises them."""
    from datetime import UTC, datetime

    from app.domain.auth.deps import require_editor
    from app.domain.auth.models import User
    from app.main import app

    job = _job(db_session, "BULK-6")
    product = _product(db_session, "PROD-6")
    integration_user = User(
        id=0,
        email="api-key:stagewire",
        password_hash="",
        full_name="Stagewire",
        role="admin",
        is_active=True,
        is_admin=True,
        auth_source="api_key",
        created_at=datetime.now(UTC),
    )
    app.dependency_overrides[require_editor] = lambda: integration_user
    try:
        resp = client.post(
            f"/api/v1/jobs/{job.id}/requirements",
            json={"product_id": product.id, "quantity_required": 1, "label": "Stagewire mic"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["source"] == "external"
    finally:
        app.dependency_overrides.pop(require_editor, None)


def test_requirement_push_by_editor_is_manual(client, db_session):
    """A human adding a line in the UI keeps the normal (deletable) provenance."""
    job = _job(db_session, "BULK-7")
    product = _product(db_session, "PROD-7")

    resp = client.post(
        f"/api/v1/jobs/{job.id}/requirements",
        json={"product_id": product.id, "quantity_required": 1},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["source"] == "manual"


def test_saving_the_job_page_never_overwrites_scan_progress(client, db_session):
    # The office has the job open from before the warehouse started scanning:
    # its rows still say 0 picked, and it does not know about a product the
    # scan added. Saving a quantity change must keep what was scanned.
    job = _job(db_session, "BULK-SCAN")
    planned = _product(db_session, "PROD-PLANNED")
    unplanned = _product(db_session, "PROD-UNPLANNED")
    db_session.add_all([
        JobRequirement(job_id=job.id, product_id=planned.id, quantity_required=4, quantity_picked=3),
        JobRequirement(job_id=job.id, product_id=unplanned.id, quantity_required=0, quantity_picked=1),
    ])
    db_session.commit()

    resp = client.put(
        f"/api/v1/jobs/{job.id}/requirements/bulk",
        json={"items": [{"product_id": planned.id, "quantity_required": 6, "quantity_picked": 0}]},
    )

    assert resp.status_code == 200, resp.text
    rows = {row["product_id"]: row for row in resp.json()}
    assert rows[planned.id]["quantity_required"] == 6
    assert rows[planned.id]["quantity_picked"] == 3
    assert rows[unplanned.id]["quantity_picked"] == 1


def test_a_new_line_starts_with_nothing_picked_and_unpicked_lines_can_be_removed(client, db_session):
    job = _job(db_session, "BULK-NEW")
    kept = _product(db_session, "PROD-KEPT")
    dropped = _product(db_session, "PROD-DROPPED")
    db_session.add(JobRequirement(job_id=job.id, product_id=dropped.id, quantity_required=2, quantity_picked=0))
    db_session.commit()

    resp = client.put(
        f"/api/v1/jobs/{job.id}/requirements/bulk",
        json={"items": [{"product_id": kept.id, "quantity_required": 2, "quantity_picked": 5}]},
    )

    assert resp.status_code == 200, resp.text
    assert [(row["product_id"], row["quantity_picked"]) for row in resp.json()] == [(kept.id, 0)]
