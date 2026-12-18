import json
from datetime import date

import pytest

from app.domain.integrations.links import linked_to, set_product_link
from app.domain.customers.models import Company
from app.domain.inventory.models import Device, Product, ProductSupplier
from app.domain.jobs import router as jobs_router
from app.domain.jobs.models import Job, JobRequirement
from app.domain.partners import router as partners_router
from app.domain.partners import sync as partners_sync
from app.domain.partners.sync import run_catalog_sync
from app.domain.settings.models import AppSetting


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch):
    monkeypatch.setattr(partners_router, "validate_partner_url", lambda raw, resolve=True: raw.strip().rstrip("/"))
    monkeypatch.setattr(partners_sync, "validate_partner_url", lambda raw, resolve=True: raw.strip().rstrip("/"))


def _seed_partner(db, **extra):
    db.query(AppSetting).filter_by(key="integrations.plugins").delete()
    db.add(
        AppSetting(
            key="integrations.plugins",
            value_json=json.dumps(
                {
                    "stockwire_instances": [
                        {
                            "id": "p1",
                            "name": "Partner A",
                            "enabled": True,
                            "api_url": "https://a.example.com",
                            "api_key": "k" * 30,
                            "create_subrent_jobs": True,
                            "accept_subrent_jobs": True,
                            **extra,
                        }
                    ]
                }
            ),
        )
    )
    db.commit()


def _instance(db):
    db.expire_all()
    data = json.loads(db.query(AppSetting).filter_by(key="integrations.plugins").one().value_json)
    return data["stockwire_instances"][0]


def test_catalog_exposes_rate_and_stock(client, db_session):
    product = Product(sku="MIC-1", name="Mic", daily_rate=120)
    empty = Product(sku="NOSTOCK", name="No stock")
    db_session.add_all([product, empty])
    db_session.flush()
    db_session.add_all(
        [
            Device(product_id=product.id, asset_tag="MIC-1-1", status="available"),
            Device(product_id=product.id, asset_tag="MIC-1-2", status="in_use"),
            Device(product_id=product.id, asset_tag="MIC-1-3", status="available", condition="damaged"),
            Device(product_id=product.id, asset_tag="MIC-1-4", status="maintenance"),
        ]
    )
    db_session.commit()
    rows = {row["sku"]: row for row in client.get("/api/v1/partner/catalog").json()}
    assert rows["MIC-1"]["total_quantity"] == 2
    assert rows["MIC-1"]["daily_rate"] == 120
    assert rows["NOSTOCK"]["total_quantity"] == 0


def test_partner_availability_endpoint(client, db_session):
    product = Product(sku="MIC-1", name="Mic")
    db_session.add(product)
    db_session.flush()
    db_session.add_all([Device(product_id=product.id, asset_tag=f"MIC-1-{i}", status="available") for i in range(3)])
    job = Job(job_code="J1", company_name="C", status="confirmed", start_date=date(2026, 9, 10), end_date=date(2026, 9, 11))
    db_session.add(job)
    db_session.flush()
    db_session.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=2))
    db_session.commit()

    body = {"start_date": "2026-09-10", "end_date": "2026-09-11", "skus": ["mic-1", "UNKNOWN"]}
    rows = client.post("/api/v1/partner/availability", json=body).json()
    assert rows == [{"sku": "MIC-1", "available_quantity": 1, "total_quantity": 3}]
    assert client.post("/api/v1/partner/availability", json={**body, "start_date": "2026-09-12"}).status_code == 422


CATALOG = [
    {"sku": "R-1", "name": "Wireless mic", "category": "audio", "daily_rate": 150, "total_quantity": 4, "barcode": "123"},
    {"sku": "R-2", "name": "Linked item", "category": "audio", "daily_rate": 10, "total_quantity": 2},
    {"sku": "R-3", "name": "Out of stock", "category": "audio", "daily_rate": 10, "total_quantity": 0},
]


def test_catalog_sync_imports_rental_products_and_keeps_local_edits(client, db_session, monkeypatch):
    company = Company(name="Partner A", is_rental_supplier=True)
    db_session.add(company)
    db_session.flush()
    _seed_partner(
        db_session,
        supplier_company_id=company.id,
        product_mappings=[{"local_product_id": 999, "remote_product_sku": "r-2"}],
    )
    monkeypatch.setattr(partners_sync, "partner_json_request", lambda *a, **k: CATALOG)

    counts = run_catalog_sync(db_session, "p1")
    assert counts == {"imported": 1, "updated": 0, "skipped": 2, "total": 3}
    product = db_session.query(Product).filter(linked_to(Product, "product", "stockwire", instance_id=None)).one()
    assert product.sku == "SWP-P1-R-1"
    assert product.is_rental_product and product.product_type == "rental"
    assert product.external_reference == "p1:R-1"
    assert float(product.rental_price) == 150 and float(product.daily_rate) == 150
    assert db_session.query(ProductSupplier).filter_by(product_id=product.id, supplier_id=company.id).count() == 1

    # Re-sync updates the partner price and name but keeps our own resale rate.
    product.daily_rate = 200
    db_session.commit()
    changed = [{**CATALOG[0], "name": "Wireless mic v2", "daily_rate": 160}]
    monkeypatch.setattr(partners_sync, "partner_json_request", lambda *a, **k: changed)
    assert run_catalog_sync(db_session, "p1")["updated"] == 1
    db_session.refresh(product)
    assert product.name == "Wireless mic v2"
    assert float(product.rental_price) == 160 and float(product.daily_rate) == 200
    assert db_session.query(Product).filter(linked_to(Product, "product", "stockwire", instance_id=None)).count() == 1


def test_catalog_sync_never_takes_over_an_existing_product(client, db_session, monkeypatch):
    _seed_partner(db_session)
    db_session.add(Product(sku="SWP-P1-R-1", name="Ours"))
    db_session.commit()
    monkeypatch.setattr(partners_sync, "partner_json_request", lambda *a, **k: [CATALOG[0]])
    assert run_catalog_sync(db_session, "p1")["skipped"] == 1
    assert db_session.query(Product).filter_by(sku="SWP-P1-R-1").one().name == "Ours"


def test_catalog_sync_endpoint_reports_status_and_keeps_config(client, db_session, monkeypatch):
    _seed_partner(db_session, inbound_key_name="partner:x")
    monkeypatch.setattr(partners_sync, "partner_json_request", lambda *a, **k: [CATALOG[0]])

    started = client.post("/api/v1/partner-links/p1/sync-catalog")
    assert started.status_code == 200 and started.json()["started"] is True
    status = client.get("/api/v1/partner-links/p1/sync-catalog").json()
    assert status["running"] is False
    assert status["imported"] == 1 and status["total"] == 1
    assert _instance(db_session)["inbound_key_name"] == "partner:x"
    assert client.post("/api/v1/partner-links/missing/sync-catalog").status_code == 404


def test_catalog_sync_failure_is_reported_not_raised(client, db_session, monkeypatch):
    from app.domain.partners.service import PartnerRequestError

    _seed_partner(db_session)

    def boom(*a, **k):
        raise PartnerRequestError("Partner returned HTTP 401", 401)

    monkeypatch.setattr(partners_sync, "partner_json_request", boom)
    assert client.post("/api/v1/partner-links/p1/sync-catalog").json()["started"] is True
    status = client.get("/api/v1/partner-links/p1/sync-catalog").json()
    assert status["running"] is False
    assert "Sync failed" in status["message"]


def test_local_availability_uses_synced_references_and_mappings(client, db_session, monkeypatch):
    synced = Product(sku="SWP-P1-R-1", name="Synced", is_rental_product=True)
    mapped = Product(sku="OWN-1", name="Mapped")
    unrelated = Product(sku="OWN-2", name="Unrelated")
    db_session.add_all([synced, mapped, unrelated])
    db_session.flush()
    set_product_link(db_session, synced, "stockwire", "p1:R-1")
    db_session.flush()
    _seed_partner(db_session, product_mappings=[{"local_product_id": mapped.id, "remote_product_sku": "R-9"}])
    sent = {}

    def fake(method, url, api_key, body=None):
        sent.update(url=url, body=body)
        return [
            {"sku": "R-1", "available_quantity": 3, "total_quantity": 4},
            {"sku": "r-9", "available_quantity": 0, "total_quantity": 2},
        ]

    monkeypatch.setattr(partners_router, "partner_json_request", fake)
    rows = client.get(
        "/api/v1/partner-links/p1/availability",
        params={"start_date": "2026-09-10", "end_date": "2026-09-11", "product_ids": f"{synced.id},{mapped.id},{unrelated.id}"},
    ).json()
    assert sent["url"].endswith("/api/v1/partner/availability")
    assert sorted(sent["body"]["skus"]) == ["R-1", "R-9"]
    by_id = {row["product_id"]: row for row in rows}
    assert by_id[synced.id]["available_quantity"] == 3
    assert by_id[mapped.id]["available_quantity"] == 0
    assert unrelated.id not in by_id


class _FakeResponse:
    def __init__(self, body):
        self._body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, _limit=-1):
        return self._body


def test_create_stockwire_subrentals_requests_only_the_difference(client, db_session, monkeypatch):
    synced = Product(sku="SWP-P1-R-1", name="Synced", is_rental_product=True)
    other = Product(sku="SWP-P2-X", name="Other partner", is_rental_product=True)
    db_session.add_all([synced, other])
    db_session.flush()
    set_product_link(db_session, synced, "stockwire", "p1:R-1")
    db_session.flush()
    set_product_link(db_session, other, "stockwire", "p2:X")
    db_session.flush()
    job = Job(job_code="J1", company_name="C", status="confirmed", start_date=date(2026, 9, 10), end_date=date(2026, 9, 11))
    db_session.add(job)
    db_session.flush()
    requirement = JobRequirement(job_id=job.id, product_id=synced.id, quantity_required=3)
    db_session.add_all([requirement, JobRequirement(job_id=job.id, product_id=other.id, quantity_required=1)])
    _seed_partner(db_session)

    sent = []

    def fake_open(req, timeout, **kwargs):
        body = json.loads(req.data)
        sent.append(body)
        assert req.headers["X-api-key"] == "k" * 30
        return _FakeResponse({"request_key": body["request_key"], "status": "accepted", "job_id": 50 + len(sent)})

    monkeypatch.setattr(jobs_router, "_validate_stockwire_subrental_url", lambda url, key: url + "/api/v1/jobs/subrentals/incoming")
    monkeypatch.setattr(jobs_router, "_open_outbound_integration_request", fake_open)

    first = client.post(f"/api/v1/jobs/{job.id}/create-stockwire-subrentals", json={"instance_id": "p1"})
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "accepted"
    assert sent[0]["items"] == [{"product_sku": "R-1", "quantity": 3}]  # other partner's product excluded

    again = client.post(f"/api/v1/jobs/{job.id}/create-stockwire-subrentals", json={"instance_id": "p1"})
    assert again.status_code == 409

    requirement.quantity_required = 5
    db_session.commit()
    second = client.post(f"/api/v1/jobs/{job.id}/create-stockwire-subrentals", json={"instance_id": "p1"})
    assert second.status_code == 200, second.text
    assert sent[1]["items"] == [{"product_sku": "R-1", "quantity": 2}]

    listing = client.get(f"/api/v1/jobs/{job.id}/partner-subrentals").json()
    assert [r["status"] for r in listing] == ["accepted", "accepted"]
    assert [r["items"][0]["quantity"] for r in listing] == [3, 2]
    assert _instance(db_session)["link_status"] == "connected"

    # The partner's job is linked on the job, the latest accepted request winning.
    from app.domain.integrations.links import get_link

    link = get_link(db_session, "job", job.id, "partner", "p1")
    assert link is not None and link.external_id == "52"

    nothing = client.post(f"/api/v1/jobs/{job.id}/create-stockwire-subrentals", json={"instance_id": "p3"})
    assert nothing.status_code == 403


# ---- periodic sync -------------------------------------------------------------

from datetime import UTC, datetime, timedelta  # noqa: E402

from app.domain.partners.sync import catalog_sync_due, run_due_catalog_syncs  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _due_instance(**overrides):
    return {
        "enabled": True,
        "api_url": "https://a.example.com",
        "api_key": "k" * 30,
        "catalog_sync_interval_minutes": 60,
        **overrides,
    }


def test_catalog_sync_due_rules():
    assert catalog_sync_due(_due_instance(), NOW)  # never synced
    assert not catalog_sync_due(_due_instance(catalog_sync_interval_minutes=0), NOW)
    assert not catalog_sync_due(_due_instance(enabled=False), NOW)
    assert not catalog_sync_due(_due_instance(api_key=""), NOW)
    assert not catalog_sync_due(_due_instance(catalog_sync_interval_minutes="abc"), NOW)
    recent = (NOW - timedelta(minutes=10)).isoformat()
    old = (NOW - timedelta(minutes=61)).isoformat()
    assert not catalog_sync_due(_due_instance(catalog_sync_finished_at=recent), NOW)
    assert catalog_sync_due(_due_instance(catalog_sync_finished_at=old), NOW)
    # A failed attempt still counts as an attempt, so failures wait a full interval.
    assert not catalog_sync_due(_due_instance(catalog_sync_finished_at=recent, catalog_last_sync_at=old), NOW)
    # A running sync blocks, unless it is stale (the process died without reporting).
    assert not catalog_sync_due(
        _due_instance(catalog_sync_running=True, catalog_sync_started_at=(NOW - timedelta(minutes=5)).isoformat()), NOW
    )
    assert catalog_sync_due(
        _due_instance(catalog_sync_running=True, catalog_sync_started_at=(NOW - timedelta(minutes=45)).isoformat()), NOW
    )


def test_scheduler_syncs_only_due_partners_and_records_health(client, db_session, monkeypatch):
    _seed_partner(db_session, catalog_sync_interval_minutes=60)
    monkeypatch.setattr(partners_sync, "partner_json_request", lambda *a, **k: [CATALOG[0]])

    assert run_due_catalog_syncs() == 1
    instance = _instance(db_session)
    assert instance["catalog_last_imported"] == 1
    assert instance["catalog_sync_running"] is False
    assert instance["link_status"] == "connected"
    assert instance["catalog_sync_interval_minutes"] == 60
    assert db_session.query(Product).filter(linked_to(Product, "product", "stockwire", instance_id=None)).count() == 1

    # Just synced, so nothing is due on the next tick.
    assert run_due_catalog_syncs() == 0


def test_scheduler_failure_updates_link_health_and_backs_off(client, db_session, monkeypatch):
    from app.domain.partners.service import PartnerRequestError

    _seed_partner(db_session, catalog_sync_interval_minutes=15)

    def rejected(*a, **k):
        raise PartnerRequestError("Partner returned HTTP 401", 401)

    monkeypatch.setattr(partners_sync, "partner_json_request", rejected)
    assert run_due_catalog_syncs() == 1
    instance = _instance(db_session)
    assert instance["link_status"] == "key_rejected"
    assert "Sync failed" in instance["catalog_sync_message"]
    assert run_due_catalog_syncs() == 0


def test_interval_setting_is_validated_and_saved(client, db_session):
    _seed_partner(db_session)
    current = client.get("/api/v1/settings/integrations").json()
    (instance,) = current["stockwire_instances"]
    assert instance["catalog_sync_interval_minutes"] == 0

    saved = client.put(
        "/api/v1/settings/integrations",
        json={**current, "stockwire_instances": [{**instance, "catalog_sync_interval_minutes": 360}]},
    )
    assert saved.status_code == 200, saved.text
    assert _instance(db_session)["catalog_sync_interval_minutes"] == 360
    too_big = client.put(
        "/api/v1/settings/integrations",
        json={**current, "stockwire_instances": [{**instance, "catalog_sync_interval_minutes": 99999}]},
    )
    assert too_big.status_code == 422


def test_a_partner_job_id_already_linked_to_another_job_does_not_undo_the_accepted_subrental(
    client, db_session, monkeypatch
):
    from app.domain.integrations.links import get_link, set_link

    synced = Product(sku="SWP-P1-R-7", name="Synced 7", is_rental_product=True)
    db_session.add(synced)
    db_session.flush()
    set_product_link(db_session, synced, "stockwire", "p1:R-7")
    db_session.flush()
    other_job = Job(job_code="J-OTHER", company_name="C", status="confirmed")
    job = Job(job_code="J-LINK", company_name="C", status="confirmed", start_date=date(2026, 9, 10), end_date=date(2026, 9, 11))
    db_session.add_all([other_job, job])
    db_session.flush()
    db_session.add(JobRequirement(job_id=job.id, product_id=synced.id, quantity_required=2))
    _seed_partner(db_session)
    set_link(db_session, "job", other_job.id, "partner", "777", "p1")
    db_session.commit()

    def fake_open(req, timeout, **kwargs):
        body = json.loads(req.data)
        return _FakeResponse({"request_key": body["request_key"], "status": "accepted", "job_id": 777})

    monkeypatch.setattr(jobs_router, "_validate_stockwire_subrental_url", lambda url, key: url + "/api/v1/jobs/subrentals/incoming")
    monkeypatch.setattr(jobs_router, "_open_outbound_integration_request", fake_open)

    response = client.post(f"/api/v1/jobs/{job.id}/create-stockwire-subrentals", json={"instance_id": "p1"})

    assert response.status_code == 200 and response.json()["status"] == "accepted"
    assert response.json()["remote_job_id"] == "777"
    assert get_link(db_session, "job", job.id, "partner", "p1") is None
    assert get_link(db_session, "job", other_job.id, "partner", "p1").external_id == "777"


def test_the_scheduler_does_not_claim_a_partner_another_worker_is_syncing_but_a_manual_start_does(db_session):
    from app.domain.partners.sync import CATALOG_SYNC_RUNNING, claim_catalog_sync

    _seed_partner(
        db_session,
        catalog_sync_running=True,
        catalog_sync_started_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
    )

    # This worker's set is empty, as in a second process; the stored flag says it is taken.
    assert claim_catalog_sync(db_session, "p1", respect_stored_flag=True) is False
    assert "p1" not in CATALOG_SYNC_RUNNING

    assert claim_catalog_sync(db_session, "p1") is True  # a flag left by a crash must not lock the button
    CATALOG_SYNC_RUNNING.discard("p1")


def test_catalog_syncs_are_written_to_the_sync_log(client, db_session, monkeypatch):
    from app.domain.integrations.models import IntegrationSyncLog
    from app.domain.partners.service import PartnerRequestError

    _seed_partner(db_session)
    before = db_session.query(IntegrationSyncLog).filter_by(system="partner").count()

    monkeypatch.setattr(partners_sync, "partner_json_request", lambda *a, **k: [{"sku": "L-1", "name": "Logged", "daily_rate": 5}])
    client.post("/api/v1/partner-links/p1/sync-catalog")

    def boom(*a, **k):
        raise PartnerRequestError("Partner returned HTTP 401", 401)

    monkeypatch.setattr(partners_sync, "partner_json_request", boom)
    client.post("/api/v1/partner-links/p1/sync-catalog")

    db_session.expire_all()
    rows = db_session.query(IntegrationSyncLog).filter_by(system="partner").order_by(IntegrationSyncLog.id).all()
    assert len(rows) == before + 2
    ok, failed = rows[-2], rows[-1]
    assert ok.status == "success" and ok.external_id == "p1" and ok.entity_type == "product"
    assert failed.status == "failed" and "401" in failed.error_message
