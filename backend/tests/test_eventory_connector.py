"""The Eventory connector: booking a job on an instance, updating it, and checking it exists."""

import asyncio
import json
from datetime import date
from urllib.error import HTTPError

import pytest

from app.domain.integrations.eventory.connector import EventoryConnector
from app.domain.integrations.links import get_link, set_link
from app.domain.inventory.models import Product
from app.domain.jobs.models import Job, JobRequirement
from app.domain.settings.models import AppSetting
from app.domain.settings.router import INTEGRATIONS_KEY

INSTANCE = {
    "id": "ev-1",
    "name": "Main Eventory",
    "enabled": True,
    "create_jobs": True,
    "rental_customer_id": "cust-7",
    "api_url": "https://api.eventory.example",
    "api_key": "secret",
    "username": "",
    "password": "",
    "token_endpoint": "",
}


class _Response:
    def __init__(self, body, status=200):
        self._body = json.dumps(body).encode()
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


class _FakeEventory:
    """Stands in for the Eventory API behind the package's request function."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.jobs_list = [{"id": "ev-job-1", "packLists": [{"id": "pl-1"}]}]
        self.pack_list_rentals: list[dict] = []
        self.job_lookup: dict | Exception = {"id": "ev-job-1"}
        self.fail: set[tuple[str, str]] = set()

    def __call__(self, req, timeout):
        path = req.full_url.split("api.eventory.example", 1)[1]
        self.calls.append((req.method, path))
        if (req.method, path) in self.fail:
            raise HTTPError(req.full_url, 500, "boom", {}, None)
        if (req.method, path) == ("POST", "/jobs"):
            return _Response({"id": "ev-job-1"})
        if (req.method, path) == ("POST", "/pack-lists"):
            return _Response({"id": "pl-1"})
        if (req.method, path) == ("POST", "/pack-list-rentals"):
            return _Response({"id": "plr-new"})
        if (req.method, path) == ("GET", "/jobs/list"):
            return _Response(self.jobs_list)
        if (req.method, path) == ("GET", "/pack-lists/details/pl-1"):
            return _Response({"rentals": self.pack_list_rentals})
        if (req.method, path) == ("GET", "/jobs/ev-job-1"):
            if isinstance(self.job_lookup, Exception):
                raise self.job_lookup
            return _Response(self.job_lookup)
        return _Response({})


@pytest.fixture
def eventory(monkeypatch):
    fake = _FakeEventory()
    monkeypatch.setattr("app.domain.integrations.eventory.protocol._open", fake)
    return fake


def _configure(db, instances):
    setting = db.query(AppSetting).filter_by(key=INTEGRATIONS_KEY).first()
    value = json.dumps({"eventory_instances": instances})
    if setting is None:
        db.add(AppSetting(key=INTEGRATIONS_KEY, value_json=value))
    else:
        setting.value_json = value
    db.commit()


def _job(db, code, *, dates=True, rental=True, **extra):
    job = Job(
        job_code=code,
        status="confirmed",
        start_date=date(2026, 12, 20) if dates else None,
        end_date=date(2026, 12, 21) if dates else None,
        **extra,
    )
    db.add(job)
    db.flush()
    if rental:
        product = Product(
            sku=f"{code}-RENT",
            name="Rented light",
            is_rental_product=True,
            external_source="eventory",
            external_reference="ev-1:rental-9",
        )
        db.add(product)
        db.flush()
        db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=4))
    db.commit()
    return job


@pytest.fixture(autouse=True)
def _instance(client, db_session):
    # After `client`: starting the app resets the settings table.
    _configure(db_session, [INSTANCE])


def test_create_books_the_job_and_records_the_link(client, db_session, eventory):
    job = _job(db_session, "EV-CREATE")

    response = client.post(f"/api/v1/jobs/{job.id}/create-eventory-rentals", json={"instance_id": "ev-1"})

    assert response.status_code == 200, response.text
    assert eventory.calls[:3] == [("POST", "/jobs"), ("POST", "/pack-lists"), ("POST", "/pack-list-rentals")]
    db_session.expire_all()
    stored = db_session.get(Job, job.id)
    assert json.loads(stored.eventory_job_ids) == {"ev-1": "ev-job-1"}
    link = get_link(db_session, "job", job.id, "eventory", "ev-1")
    assert link.external_id == "ev-job-1" and link.last_synced_at is not None
    listed = {(r["system"], r["instance_id"]): r for r in response.json()["linked_records"]}
    assert listed[("eventory", "ev-1")]["external_id"] == "ev-job-1"


@pytest.mark.parametrize(
    ("instances", "kwargs", "status", "message"),
    [
        ([], {}, 404, "Eventory instance not found"),
        ([{**INSTANCE, "create_jobs": False}], {}, 400, "Job creation is disabled"),
        ([{**INSTANCE, "rental_customer_id": ""}], {}, 400, "Rental customer ID is not configured"),
        ([INSTANCE], {"rental": False}, 400, "No Eventory rental products found"),
        ([INSTANCE], {"dates": False}, 400, "start and end dates"),
    ],
)
def test_create_checks_in_the_same_order_and_calls_nothing_when_one_fails(
    client, db_session, eventory, instances, kwargs, status, message
):
    _configure(db_session, instances)
    job = _job(db_session, f"EV-ERR-{status}-{len(instances)}-{len(kwargs)}", **kwargs)

    response = client.post(f"/api/v1/jobs/{job.id}/create-eventory-rentals", json={"instance_id": "ev-1"})

    assert response.status_code == status
    assert message in response.json()["detail"]
    assert eventory.calls == []


def test_create_refuses_an_eventory_id_already_linked_to_another_job(client, db_session, eventory):
    other = _job(db_session, "EV-OTHER", rental=False)
    set_link(db_session, "job", other.id, "eventory", "ev-job-1", instance_id="ev-1")
    db_session.commit()
    job = _job(db_session, "EV-CLASH")

    response = client.post(f"/api/v1/jobs/{job.id}/create-eventory-rentals", json={"instance_id": "ev-1"})

    assert response.status_code == 409
    assert "already linked" in response.json()["detail"]


def test_update_syncs_the_pack_list_rentals_of_an_existing_booking(client, db_session, eventory):
    job = _job(db_session, "EV-UPDATE", eventory_job_ids=json.dumps({"ev-1": "ev-job-1"}))
    eventory.pack_list_rentals = [{"id": "plr-old", "rental_id": "gone-rental"}]

    response = client.post(f"/api/v1/jobs/{job.id}/update-eventory-rentals", json={"instance_id": "ev-1"})

    assert response.status_code == 200, response.text
    methods = eventory.calls
    assert ("PUT", "/jobs/ev-job-1") in methods
    assert ("DELETE", "/pack-list-rentals/plr-old") in methods  # no longer wanted
    assert ("POST", "/pack-list-rentals") in methods  # the job's own rental is added
    db_session.expire_all()
    assert get_link(db_session, "job", job.id, "eventory", "ev-1").external_id == "ev-job-1"


def test_update_without_a_booking_or_dates_is_refused_before_any_call(client, db_session, eventory):
    no_booking = _job(db_session, "EV-NOBOOK")
    r = client.post(f"/api/v1/jobs/{no_booking.id}/update-eventory-rentals", json={"instance_id": "ev-1"})
    assert r.status_code == 400 and "No Eventory booking found" in r.json()["detail"]

    no_dates = _job(db_session, "EV-NODATES", dates=False, eventory_job_ids=json.dumps({"ev-1": "ev-job-1"}))
    r = client.post(f"/api/v1/jobs/{no_dates.id}/update-eventory-rentals", json={"instance_id": "ev-1"})
    assert r.status_code == 400 and "start and end dates" in r.json()["detail"]
    assert eventory.calls == []


def test_update_prefers_the_link_row_over_the_legacy_column(client, db_session, eventory):
    job = _job(db_session, "EV-LINKFIRST", eventory_job_ids=json.dumps({"ev-1": "stale-id"}))
    set_link(db_session, "job", job.id, "eventory", "ev-job-1", instance_id="ev-1")
    db_session.commit()

    client.post(f"/api/v1/jobs/{job.id}/update-eventory-rentals", json={"instance_id": "ev-1"})

    assert ("PUT", "/jobs/ev-job-1") in eventory.calls
    assert ("PUT", "/jobs/stale-id") not in eventory.calls


def test_verify_reports_whether_the_booking_exists(client, eventory):
    ok = client.post("/api/v1/jobs/verify-eventory-job", json={"instance_id": "ev-1", "eventory_job_id": "ev-job-1"})
    assert ok.json() == {"exists": True}

    eventory.job_lookup = {}
    assert client.post(
        "/api/v1/jobs/verify-eventory-job", json={"instance_id": "ev-1", "eventory_job_id": "ev-job-1"}
    ).json() == {"exists": False}

    eventory.job_lookup = RuntimeError("down")
    assert client.post(
        "/api/v1/jobs/verify-eventory-job", json={"instance_id": "ev-1", "eventory_job_id": "ev-job-1"}
    ).json() == {"exists": False}

    unknown = client.post("/api/v1/jobs/verify-eventory-job", json={"instance_id": "nope", "eventory_job_id": "x"})
    assert unknown.json() == {"exists": False}


def test_push_creates_then_updates(db_session, eventory):
    job = _job(db_session, "EV-PUSH")
    connector = EventoryConnector(db_session, "ev-1")

    created = asyncio.run(connector.push(db_session, "job", job))
    db_session.commit()
    assert created == "ev-job-1"
    assert ("POST", "/jobs") in eventory.calls

    eventory.calls.clear()
    updated = asyncio.run(connector.push(db_session, "job", job))
    assert updated == "ev-job-1"
    assert ("POST", "/jobs") not in eventory.calls and ("PUT", "/jobs/ev-job-1") in eventory.calls


def test_the_payload_covers_the_jobs_dates_and_this_instances_rentals(db_session):
    job = _job(db_session, "EV-PAYLOAD")
    payload = EventoryConnector(db_session, "ev-1").payload("job", job)
    assert payload == {
        "name": "EV-PAYLOAD",
        "start_date": "2026-12-20",
        "end_date": "2026-12-21",
        "rentals": [("rental-9", 4)],
    }
    assert EventoryConnector(db_session, "ev-2").payload("job", job)["rentals"] == []



def test_a_create_that_fails_after_the_job_keeps_its_id_and_the_next_update_finishes_it(
    client, db_session, eventory
):
    job = _job(db_session, "EV-PARTIAL")
    eventory.fail = {("POST", "/pack-lists")}

    failed = client.post(f"/api/v1/jobs/{job.id}/create-eventory-rentals", json={"instance_id": "ev-1"})

    assert failed.status_code == 502
    db_session.expire_all()
    assert json.loads(db_session.get(Job, job.id).eventory_job_ids) == {"ev-1": "ev-job-1"}
    assert get_link(db_session, "job", job.id, "eventory", "ev-1").external_id == "ev-job-1"

    # Eventory has the job but no pack list yet: the update adds the pack list and the rental.
    eventory.fail = set()
    eventory.jobs_list = [{"id": "ev-job-1", "packLists": []}]
    eventory.calls.clear()
    finished = client.post(f"/api/v1/jobs/{job.id}/update-eventory-rentals", json={"instance_id": "ev-1"})

    assert finished.status_code == 200, finished.text
    assert ("POST", "/jobs") not in eventory.calls  # no second Eventory job
    assert ("POST", "/pack-lists") in eventory.calls
    assert ("POST", "/pack-list-rentals") in eventory.calls


def test_an_update_refuses_a_booking_linked_to_another_job_before_calling_eventory(client, db_session, eventory):
    other = _job(db_session, "EV-OWNER", rental=False)
    set_link(db_session, "job", other.id, "eventory", "ev-job-9", instance_id="ev-1")
    db_session.commit()
    job = _job(db_session, "EV-CLAIM", eventory_job_ids=json.dumps({"ev-1": "ev-job-9"}))

    response = client.post(f"/api/v1/jobs/{job.id}/update-eventory-rentals", json={"instance_id": "ev-1"})

    assert response.status_code == 409
    assert eventory.calls == []


@pytest.mark.parametrize("raw", ["not json", "[]", '"text"', "null"])
def test_an_unreadable_legacy_column_means_no_booking_instead_of_an_error(client, db_session, eventory, raw):
    job = _job(db_session, f"EV-BADJSON-{abs(hash(raw)) % 1000}", eventory_job_ids=raw)

    response = client.post(f"/api/v1/jobs/{job.id}/update-eventory-rentals", json={"instance_id": "ev-1"})

    assert response.status_code == 400
    assert "No Eventory booking found" in response.json()["detail"]


def test_push_is_refused_while_the_same_job_is_being_synced(db_session, eventory):
    from app.domain.integrations.connectors.base import SyncBusy
    from app.domain.integrations.job_runner import job_lock

    job = _job(db_session, "EV-LOCK")
    connector = EventoryConnector(db_session, "ev-1")

    with job_lock(f"eventory-job-{job.id}-ev-1") as claimed:
        assert claimed
        with pytest.raises(SyncBusy):
            asyncio.run(connector.push(db_session, "job", job))
    assert eventory.calls == []


def test_the_payload_sums_a_rental_added_twice_and_skips_lines_without_an_eventory_id(db_session):
    job = _job(db_session, "EV-SUM")
    product = db_session.query(Product).filter_by(sku="EV-SUM-RENT").one()
    db_session.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=2))
    no_id = Product(sku="EV-SUM-NOID", name="Odd", is_rental_product=True, external_reference="ev-1:")
    db_session.add(no_id)
    db_session.flush()
    db_session.add(JobRequirement(job_id=job.id, product_id=no_id.id, quantity_required=5))
    db_session.commit()

    assert EventoryConnector(db_session, "ev-1").payload("job", job)["rentals"] == [("rental-9", 6)]
