import json
from datetime import date
from uuid import uuid4

import pytest

from app.domain.integrations.links import set_product_link
from app.domain.customers.models import Company
from app.domain.inventory.models import Device, Product
from app.domain.jobs import router as jobs_router
from app.domain.jobs.models import Job, JobRequirement, PartnerSubrentalItem, PartnerSubrentalRequest
from app.domain.partners.service import PartnerRequestError
from app.domain.settings.models import AppSetting


def _seed_settings(db, **partner):
    db.query(AppSetting).filter_by(key="integrations.plugins").delete()
    db.add(
        AppSetting(
            key="integrations.plugins",
            value_json=json.dumps(
                {
                    "stockwire_instances": [
                        {
                            "id": "p1",
                            "name": "Partner",
                            "enabled": True,
                            "api_url": "https://a.example.com",
                            "api_key": "k" * 30,
                            "create_subrent_jobs": True,
                            "accept_subrent_jobs": True,
                            **partner,
                        }
                    ]
                }
            ),
        )
    )
    db.commit()


# ---- receiving side ------------------------------------------------------------


@pytest.fixture()
def inbound(client, db_session):
    company = Company(name="Partner", is_rental_supplier=True)
    product = Product(sku="LOCAL-MIC", name="Mic", is_rental_product=True)
    db_session.add_all([company, product])
    db_session.flush()
    db_session.add_all([Device(product_id=product.id, asset_tag=f"MIC-{i}", status="available") for i in range(6)])
    _seed_settings(db_session, supplier_company_id=company.id)

    def create(quantity=3):
        key = str(uuid4())
        response = client.post(
            "/api/v1/jobs/subrentals/incoming",
            json={
                "request_key": key,
                "source_job_code": "SRC-1",
                "start_date": "2026-09-10",
                "end_date": "2026-09-11",
                "items": [{"product_sku": "LOCAL-MIC", "quantity": quantity}],
            },
        )
        assert response.status_code == 200, response.text
        return key, response.json()["job_id"]

    return create


def test_incoming_update_reduces_then_cancels(client, db_session, inbound):
    key, job_id = inbound(3)
    url = f"/api/v1/jobs/subrentals/incoming/{key}"

    reduced = client.patch(url, json={"items": [{"product_sku": "local-mic", "quantity": 2}]})
    assert reduced.status_code == 200, reduced.text
    assert db_session.query(JobRequirement).filter_by(job_id=job_id).one().quantity_required == 2
    assert db_session.query(PartnerSubrentalItem).one().quantity == 2

    increase = client.patch(url, json={"items": [{"product_sku": "LOCAL-MIC", "quantity": 4}]})
    assert increase.status_code == 409
    unknown = client.patch(url, json={"items": [{"product_sku": "NOPE", "quantity": 1}]})
    assert unknown.status_code == 422

    emptied = client.patch(url, json={"items": [{"product_sku": "LOCAL-MIC", "quantity": 0}]})
    assert emptied.status_code == 200
    assert emptied.json()["status"] == "cancelled"
    db_session.expire_all()
    assert db_session.get(Job, job_id).status == "cancelled"
    assert db_session.query(JobRequirement).filter_by(job_id=job_id).count() == 0
    assert client.patch(url, json={"items": [{"product_sku": "LOCAL-MIC", "quantity": 0}]}).status_code == 409


def test_incoming_update_refuses_to_go_below_picked(client, db_session, inbound):
    key, job_id = inbound(3)
    requirement = db_session.query(JobRequirement).filter_by(job_id=job_id).one()
    requirement.quantity_picked = 2
    db_session.commit()
    url = f"/api/v1/jobs/subrentals/incoming/{key}"
    refused = client.patch(url, json={"items": [{"product_sku": "LOCAL-MIC", "quantity": 1}]})
    assert refused.status_code == 409
    assert "already picked" in refused.text
    assert client.patch(url, json={"items": [{"product_sku": "LOCAL-MIC", "quantity": 2}]}).status_code == 200
    assert client.post(f"{url}/cancel").status_code == 409  # equipment is picked


def test_incoming_cancel_is_idempotent_and_scoped(client, db_session, inbound, staff_notifications):
    key, job_id = inbound(2)
    staff_notifications.clear()
    cancelled = client.post(f"/api/v1/jobs/subrentals/incoming/{key}/cancel")
    assert len(staff_notifications) == 1  # the job changed
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    db_session.expire_all()
    assert db_session.get(Job, job_id).status == "cancelled"
    assert client.post(f"/api/v1/jobs/subrentals/incoming/{key}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/v1/jobs/subrentals/incoming/{uuid4()}/cancel").status_code == 404

    # An outbound record (ours, not the partner's) cannot be touched through the incoming API.
    outbound_key = str(uuid4())
    db_session.add(
        PartnerSubrentalRequest(
            request_key=outbound_key, direction="outbound", partner_instance_id="p1", job_id=job_id,
            status="accepted", payload_json="{}",
        )
    )
    db_session.commit()
    assert client.post(f"/api/v1/jobs/subrentals/incoming/{outbound_key}/cancel").status_code == 404


# ---- sending side --------------------------------------------------------------


class _Partner:
    """Records calls and answers like a partner instance (or fails on demand)."""

    def __init__(self):
        self.calls = []
        self.fail = None

    def __call__(self, method, url, key, body=None):
        if self.fail:
            raise self.fail
        self.calls.append((method, url, body))
        if method == "PATCH" and all(item["quantity"] == 0 for item in body["items"]):
            return {"status": "cancelled"}
        return {"status": "accepted"}


@pytest.fixture()
def partner(monkeypatch):
    fake = _Partner()
    monkeypatch.setattr(jobs_router, "partner_json_request", fake)
    monkeypatch.setattr(jobs_router, "_validate_stockwire_subrental_url", lambda url, key: url + "/api/v1/jobs/subrentals/incoming")
    return fake


@pytest.fixture()
def outbound(client, db_session):
    synced = Product(sku="SWP-P1-R-1", name="Synced", is_rental_product=True)
    db_session.add(synced)
    db_session.flush()
    set_product_link(db_session, synced, "stockwire", "p1:R-1")
    db_session.flush()
    job = Job(job_code="J1", company_name="C", status="confirmed", start_date=date(2026, 9, 10), end_date=date(2026, 9, 11))
    db_session.add(job)
    db_session.flush()
    requirement = JobRequirement(job_id=job.id, product_id=synced.id, quantity_required=5)
    db_session.add(requirement)
    _seed_settings(db_session)

    def add_request(quantity):
        record = PartnerSubrentalRequest(
            request_key=str(uuid4()), direction="outbound", partner_instance_id="p1", job_id=job.id,
            status="accepted", payload_json="{}",
        )
        db_session.add(record)
        db_session.flush()
        db_session.add(PartnerSubrentalItem(request_id=record.id, product_id=synced.id, remote_product_sku="R-1", quantity=quantity))
        db_session.commit()
        return record.request_key

    first, second = add_request(3), add_request(2)
    return job, requirement, first, second


def _statuses(db):
    db.expire_all()
    return {
        r.request_key: (r.status, sorted(item.quantity for item in r.items))
        for r in db.query(PartnerSubrentalRequest).all()
    }


def test_sync_reduces_newest_requests_first(client, db_session, partner, outbound):
    job, requirement, first, second = outbound
    url = f"/api/v1/jobs/{job.id}/sync-stockwire-subrentals"

    assert client.post(url, json={"instance_id": "p1"}).json() == {"reduced": 0, "cancelled": 0}
    assert partner.calls == []  # requested 5, required 5: nothing to do

    requirement.quantity_required = 4
    db_session.commit()
    assert client.post(url, json={"instance_id": "p1"}).json() == {"reduced": 1, "cancelled": 0}
    method, called_url, body = partner.calls[-1]
    assert method == "PATCH" and called_url.endswith(f"/incoming/{second}")
    assert body == {"items": [{"product_sku": "R-1", "quantity": 1}]}
    assert _statuses(db_session)[second] == ("accepted", [1])

    requirement.quantity_required = 1
    db_session.commit()
    assert client.post(url, json={"instance_id": "p1"}).json() == {"reduced": 2, "cancelled": 0}
    statuses = _statuses(db_session)
    assert statuses[second] == ("cancelled", [])
    assert statuses[first] == ("accepted", [1])

    # A removed requirement releases everything that is left.
    db_session.delete(db_session.get(JobRequirement, requirement.id))
    db_session.commit()
    assert client.post(url, json={"instance_id": "p1"}).json()["reduced"] == 1
    assert _statuses(db_session)[first] == ("cancelled", [])


def test_sync_reports_partner_refusal_and_keeps_local_state(client, db_session, partner, outbound):
    job, requirement, first, second = outbound
    requirement.quantity_required = 4
    db_session.commit()
    partner.fail = PartnerRequestError("Partner returned HTTP 409: already picked", 409)
    response = client.post(f"/api/v1/jobs/{job.id}/sync-stockwire-subrentals", json={"instance_id": "p1"})
    assert response.status_code == 502
    assert "already picked" in response.text
    assert _statuses(db_session)[second] == ("accepted", [2])
    assert client.post(f"/api/v1/jobs/{job.id}/sync-stockwire-subrentals", json={"instance_id": "nope"}).status_code == 422


def test_cancelling_the_job_cancels_partner_requests(client, db_session, partner, outbound):
    job, _, first, second = outbound
    response = client.put(f"/api/v1/jobs/{job.id}", json={"status": "cancelled"})
    assert response.status_code == 200, response.text
    assert [call[0] for call in partner.calls] == ["POST", "POST"]
    assert all(call[1].endswith("/cancel") for call in partner.calls)
    assert {status for status, _ in _statuses(db_session).values()} == {"cancelled"}


def test_cancel_failure_does_not_block_and_can_be_retried(client, db_session, partner, outbound):
    job, *_ = outbound
    partner.fail = PartnerRequestError("Partner could not be reached")
    response = client.put(f"/api/v1/jobs/{job.id}", json={"status": "cancelled"})
    assert response.status_code == 200
    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "cancelled"
    records = db_session.query(PartnerSubrentalRequest).all()
    assert {r.status for r in records} == {"accepted"}
    assert all("Could not cancel at partner" in (r.error_message or "") for r in records)

    partner.fail = None
    retry = client.post(f"/api/v1/jobs/{job.id}/sync-stockwire-subrentals", json={"instance_id": "p1"})
    assert retry.json() == {"reduced": 0, "cancelled": 2}
    assert {status for status, _ in _statuses(db_session).values()} == {"cancelled"}


def test_cancel_treats_partner_404_as_already_cancelled(client, db_session, partner, outbound):
    job, *_ = outbound
    partner.fail = PartnerRequestError("Partner returned HTTP 404", 404)
    assert client.put(f"/api/v1/jobs/{job.id}", json={"status": "cancelled"}).status_code == 200
    assert {status for status, _ in _statuses(db_session).values()} == {"cancelled"}


def test_deleting_a_job_requires_the_partner_to_cancel(client, db_session, partner, outbound):
    job_id = outbound[0].id
    partner.fail = PartnerRequestError("Partner could not be reached")
    blocked = client.delete(f"/api/v1/jobs/{job_id}")
    assert blocked.status_code == 409
    assert "could not be cancelled" in blocked.text
    db_session.expire_all()
    assert db_session.get(Job, job_id) is not None

    partner.fail = None
    assert client.delete(f"/api/v1/jobs/{job_id}").status_code == 204
    assert [call[0] for call in partner.calls] == ["POST", "POST"]
    db_session.expire_all()
    assert db_session.get(Job, job_id) is None


def test_deleting_a_job_without_partner_requests_does_not_call_out(client, db_session, partner):
    job = Job(job_code="J2", company_name="C", status="confirmed")
    db_session.add(job)
    db_session.commit()
    assert client.delete(f"/api/v1/jobs/{job.id}").status_code == 204
    assert partner.calls == []
