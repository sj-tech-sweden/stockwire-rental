import json
from datetime import date
from uuid import uuid4

from app.domain.customers.models import Company
from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import (
    Job,
    JobRequirement,
    PartnerSubrentalRequest,
)
from app.domain.settings.models import AppSetting


def _stockwire_setting(db, peer):
    setting = AppSetting(
        key="integrations.plugins",
        value_json=json.dumps({"stockwire_instances": [peer]}),
    )
    db.add(setting)
    db.commit()
    return setting


def test_incoming_subrental_creates_confirmed_job_and_is_idempotent(client, db_session):
    company = Company(name="Partner Rentals", is_rental_supplier=True)
    product = Product(
        sku="LOCAL-MIC",
        name="Wireless microphone",
        is_rental_product=True,
    )
    db_session.add_all([company, product])
    db_session.flush()
    db_session.add(Device(product_id=product.id, asset_tag="LOCAL-MIC-1", status="available"))
    _stockwire_setting(
        db_session,
        {
            "id": "partner-a",
            "enabled": True,
            "accept_subrent_jobs": True,
            "supplier_company_id": company.id,
            "subrental_api_key": "shared-secret",
            "product_mappings": [
                {"local_product_id": product.id, "remote_product_sku": "REMOTE-MIC"},
            ],
        },
    )

    payload = {
        "request_key": str(uuid4()),
        "source_job_code": "JOB-CLIENT-1",
        "start_date": "2026-09-10",
        "end_date": "2026-09-11",
        "items": [{"product_sku": "REMOTE-MIC", "quantity": 1}],
    }
    headers = {"X-Stockwire-Subrental-Key": "shared-secret"}
    first = client.post("/api/v1/jobs/subrentals/incoming", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    result = first.json()
    assert result["status"] == "accepted"
    assert result["job_code"].startswith("SUB-PARTNERA-")

    subrent_job = db_session.get(Job, result["job_id"])
    assert subrent_job.company_id == company.id
    assert subrent_job.status == "confirmed"
    assert subrent_job.external_source == "stockwire_subrental"
    requirement = db_session.query(JobRequirement).filter_by(job_id=subrent_job.id).one()
    assert requirement.product_id == product.id
    assert requirement.quantity_required == 1
    assert requirement.source == "external"

    repeated = client.post("/api/v1/jobs/subrentals/incoming", json=payload, headers=headers)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["job_id"] == result["job_id"]
    assert db_session.query(Job).filter(Job.external_source == "stockwire_subrental").count() == 1
    assert db_session.query(PartnerSubrentalRequest).count() == 1


def test_incoming_subrental_requires_configured_permission_and_mapping(client, db_session):
    company = Company(name="Partner Rentals", is_rental_supplier=True)
    db_session.add(company)
    db_session.flush()
    _stockwire_setting(
        db_session,
        {
            "id": "partner-a",
            "enabled": True,
            "accept_subrent_jobs": False,
            "supplier_company_id": company.id,
            "subrental_api_key": "shared-secret",
            "product_mappings": [],
        },
    )
    payload = {
        "request_key": str(uuid4()),
        "source_job_code": "JOB-CLIENT-2",
        "start_date": "2026-09-10",
        "end_date": "2026-09-11",
        "items": [{"product_sku": "REMOTE-MIC", "quantity": 1}],
    }
    denied = client.post(
        "/api/v1/jobs/subrentals/incoming",
        json=payload,
        headers={"X-Stockwire-Subrental-Key": "shared-secret"},
    )
    assert denied.status_code == 403

    db_session.query(AppSetting).filter_by(key="integrations.plugins").update(
        {
            "value_json": json.dumps(
                {
                    "stockwire_instances": [
                        {
                            "id": "partner-a",
                            "enabled": True,
                            "accept_subrent_jobs": True,
                            "supplier_company_id": company.id,
                            "subrental_api_key": "shared-secret",
                            "product_mappings": [],
                        }
                    ]
                }
            )
        }
    )
    db_session.commit()
    missing_mapping = client.post(
        "/api/v1/jobs/subrentals/incoming",
        json=payload,
        headers={"X-Stockwire-Subrental-Key": "shared-secret"},
    )
    assert missing_mapping.status_code == 422


class _FakeResponse:
    def __init__(self, body):
        self._body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, _limit=-1):
        return self._body


def _shortage_fixture(db):
    product = Product(sku="LOCAL-MIC", name="Wireless microphone", is_rental_product=False)
    db.add(product)
    db.flush()
    job = Job(
        job_code="JOB-1",
        company_name="Client",
        status="confirmed",
        start_date=date(2026, 9, 10),
        end_date=date(2026, 9, 11),
    )
    db.add(job)
    db.flush()
    db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=2))
    db.commit()
    return job, product


def test_rental_shortages_report_missing_quantity(client, db_session):
    job, product = _shortage_fixture(db_session)
    response = client.get("/api/v1/inventory/rental-shortages")
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["job_id"] == job.id
    assert rows[0]["product_id"] == product.id
    assert rows[0]["shortage_quantity"] == 2


def test_outgoing_subrental_requires_permission_and_covers_shortage(client, db_session, monkeypatch):
    from app.domain.jobs import router as jobs_router

    job, product = _shortage_fixture(db_session)
    peer = {
        "id": "partner-a",
        "enabled": True,
        "create_subrent_jobs": False,
        "api_url": "https://partner.example.com",
        "subrental_api_key": "shared-secret",
        "product_mappings": [{"local_product_id": product.id, "remote_product_sku": "REMOTE-MIC"}],
    }
    _stockwire_setting(db_session, peer)
    request_key = str(uuid4())
    body = {"request_key": request_key, "instance_id": "partner-a", "product_id": product.id, "quantity": 2}

    denied = client.post(f"/api/v1/jobs/{job.id}/subrentals", json=body)
    assert denied.status_code == 403

    db_session.query(AppSetting).filter_by(key="integrations.plugins").update(
        {"value_json": json.dumps({"stockwire_instances": [{**peer, "create_subrent_jobs": True}]})}
    )
    db_session.commit()
    monkeypatch.setattr(jobs_router, "_validate_stockwire_subrental_url", lambda url, key: url + "/api/v1/jobs/subrentals/incoming")
    monkeypatch.setattr(
        jobs_router,
        "_open_outbound_integration_request",
        lambda req, timeout, **kw: _FakeResponse({"request_key": request_key, "status": "accepted", "job_id": 77}),
    )

    too_many = client.post(f"/api/v1/jobs/{job.id}/subrentals", json={**body, "quantity": 3})
    assert too_many.status_code == 409

    accepted = client.post(f"/api/v1/jobs/{job.id}/subrentals", json=body)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["remote_job_id"] == "77"

    assert client.get("/api/v1/inventory/rental-shortages").json() == []
