"""What people type in is refused with a reason instead of a server error."""

from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.domain.input_errors import taken_input
from app.domain.inventory.models import Device, Product, Zone
from app.domain.jobs.models import Job


@pytest.fixture()
def product(db_session):
    row = Product(sku="IC-1", name="Speaker")
    db_session.add(row)
    db_session.commit()
    return row


def refused(response, status, code, **params):
    assert response.status_code == status, response.text
    body = response.json()
    assert (body["message_code"], body["message_params"]) == (code, params)


def test_taken_codes_are_refused_by_name(client, db_session, product):
    db_session.add_all([
        Job(job_code="IC-JOB"), Job(job_code="IC-OTHER"),
        Zone(code="IC-ZONE", name="Shelf"), Device(product_id=product.id, asset_tag="IC-TAG"),
    ])
    db_session.commit()
    other = db_session.query(Job).filter_by(job_code="IC-OTHER").one().id
    refused(client.post("/api/v1/jobs", json={"job_code": "IC-JOB"}), 409, "value_taken", field="job_code")
    refused(client.put(f"/api/v1/jobs/{other}", json={"job_code": "IC-JOB"}), 409, "value_taken", field="job_code")
    refused(
        client.post("/api/v1/inventory/products", json={"sku": "IC-1", "name": "Copy"}), 409, "value_taken", field="sku",
    )
    refused(
        client.post("/api/v1/inventory/devices", json={"product_id": product.id, "asset_tag": "IC-TAG"}),
        409, "value_taken", field="asset_tag",
    )
    refused(
        client.post("/api/v1/inventory/zones", json={"code": "IC-ZONE", "name": "Shelf"}),
        409, "value_taken", field="code",
    )


def test_only_typed_in_columns_count_as_taken():
    """A lost race on a stock row must stay a server error, so that a queued scan is retried."""

    def postgres(table, detail, sqlstate="23505"):
        diag = SimpleNamespace(table_name=table, message_detail=detail, sqlstate=sqlstate)
        return IntegrityError("", {}, SimpleNamespace(diag=diag))

    assert taken_input(postgres("jobs", "Key (job_code)=(JOB-1) already exists.")) == "job_code"
    assert taken_input(postgres("zones", "Nyckeln (code)=(A) existerar redan.")) == "code"
    assert taken_input(postgres("sites", "Key (code)=(A) already exists.")) is None
    assert taken_input(postgres("stock_levels", "Key (product_id, zone_id)=(1, 2) already exists.")) is None
    assert taken_input(postgres("devices", 'Key (asset_tag)=(1) is not present in table "x".', "23503")) is None


def test_job_status_must_be_known(client, db_session):
    refused(client.post("/api/v1/jobs", json={"job_code": "IC-S", "status": "maybe"}), 422, "invalid_status")
    job = Job(job_code="IC-S", status="legacy")
    db_session.add(job)
    db_session.commit()
    url = f"/api/v1/jobs/{job.id}"
    refused(client.put(url, json={"status": "maybe"}), 422, "invalid_status")
    refused(client.put(url, json={"status": None}), 422, "invalid_status")
    # A status from before this check does not lock the job.
    assert client.put(url, json={"status": "legacy", "notes": "x"}).status_code == 200
    # Undo has to be able to set the status that making a quote gives a job.
    for status in ("quotation", "confirmed"):
        assert client.put(url, json={"status": status}).status_code == 200


@pytest.mark.parametrize("path,name", [("/api/v1/jobs", "job_code"), ("/api/v1/projects", "name")])
def test_end_date_cannot_come_before_the_start(client, path, name):
    dates = {"start_date": "2026-05-02", "end_date": "2026-05-01"}
    refused(client.post(path, json={name: "IC-D", **dates}), 422, "dates_reversed")
    row = client.post(path, json={name: "IC-D", "start_date": "2026-05-02", "end_date": "2026-05-03"}).json()
    url = f"{path}/{row['id']}"
    refused(client.put(url, json={"start_date": "2026-05-04"}), 422, "dates_reversed")
    refused(client.put(url, json={"end_date": "2026-05-01"}), 422, "dates_reversed")
    assert client.put(url, json={"start_date": "2026-05-04", "end_date": "2026-05-04"}).status_code == 200
    assert client.put(url, json={"end_date": None}).status_code == 200


def test_old_reversed_dates_do_not_lock_a_job(client, db_session):
    from datetime import date

    job = Job(job_code="IC-OLD", start_date=date(2026, 5, 2), end_date=date(2026, 5, 1))
    db_session.add(job)
    db_session.commit()
    same = {"start_date": "2026-05-02", "end_date": "2026-05-01", "notes": "x"}
    assert client.put(f"/api/v1/jobs/{job.id}", json=same).status_code == 200


def test_negative_prices_are_refused(client, db_session, product):
    products = "/api/v1/inventory/products"
    assert client.post(products, json={"sku": "IC-N", "name": "N", "daily_rate": -1}).status_code == 422
    for field in ("daily_rate", "rental_price", "replace_cost"):
        assert client.put(f"{products}/{product.id}", json={field: -1}).status_code == 422
    device = {"product_id": product.id, "purchase_price": -1}
    assert client.post("/api/v1/inventory/devices", json=device).status_code == 422
    assert client.post("/api/v1/crew/roles", json={"name": "IC", "default_daily_rate": -1}).status_code == 422
    # One stored before this check still loads.
    product.daily_rate = -5
    db_session.commit()
    assert client.get(f"{products}/{product.id}").json()["daily_rate"].startswith("-5")


def test_undo_to_a_value_that_is_no_longer_allowed(client, db_session, product):
    product.daily_rate = -5
    db_session.commit()
    assert client.put(f"/api/v1/inventory/products/{product.id}", json={"daily_rate": 5}).status_code == 200
    entries = client.get(f"/api/v1/history/entries?entity_type=product&entity_id={product.id}").json()
    response = client.post(f"/api/v1/history/entries/{entries[0]['id']}/undo", json={})
    assert response.status_code == 422, response.text
