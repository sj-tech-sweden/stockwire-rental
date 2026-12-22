"""Lists must not run more queries the more rows they have."""

from datetime import date, timedelta

import pytest
from sqlalchemy import event

from app.domain.crew.models import CrewMember
from app.domain.customers.models import Person
from app.domain.inventory.availability import JobNeed, available_for_jobs, calculate_product_availability
from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import Job, JobRequirement

START = date(2027, 5, 1)
BUFFERS = {"pre_days": 1, "post_days": 2}


@pytest.fixture()
def count_queries(test_engine):
    statements = []

    def record(_conn, _cursor, statement, *_):
        statements.append(statement)

    event.listen(test_engine, "before_cursor_execute", record)

    def count(call):
        statements.clear()
        call()
        return len(statements)

    yield count
    event.remove(test_engine, "before_cursor_execute", record)


def _add_stock_and_jobs(db, name, count):
    """``count`` owned products with two devices each, and ``count`` jobs that need too many of them."""
    products = []
    for n in range(count):
        person = Person(first_name=f"{name}{n}", last_name="Owner")
        db.add(person)
        db.flush()
        owner = CrewMember(person_id=person.id)
        db.add(owner)
        db.flush()
        product = Product(sku=f"{name}-{n}", name=f"{name} {n}", owner_crew_id=owner.id)
        db.add(product)
        db.flush()
        products.append(product)
        db.add_all(
            Device(product_id=product.id, serial_number=f"{name}-{n}-{i}", asset_tag=f"{name}-{n}-{i}", status="available")
            for i in range(2)
        )
    jobs = []
    for n in range(count):
        first = START + timedelta(days=2 * n)
        job = Job(job_code=f"{name}-{n}", status="confirmed", start_date=first, end_date=first + timedelta(days=n % 4))
        db.add(job)
        db.flush()
        jobs.append(job)
        db.add_all(JobRequirement(job_id=job.id, product_id=p.id, quantity_required=1 + n % 3) for p in products)
    db.commit()
    return jobs, [product.id for product in products]


@pytest.mark.parametrize("url", ["/api/v1/inventory/devices?limit=500", "/api/v1/inventory/rental-shortages"])
def test_more_rows_take_no_more_queries(client, db_session, count_queries, url):
    _add_stock_and_jobs(db_session, "A", 2)
    few = count_queries(lambda: client.get(url))
    _add_stock_and_jobs(db_session, "B", 8)
    response = None

    def call():
        nonlocal response
        response = client.get(url)

    assert count_queries(call) <= few
    assert response.status_code == 200 and response.json()


def test_a_job_with_its_dates_reversed_still_competes_for_gear(client, db_session):
    [first, *_], [product_id, *_] = _add_stock_and_jobs(db_session, "D", 2)
    need = JobNeed(0, [product_id], first.start_date + timedelta(days=1), first.start_date)
    assert available_for_jobs(db_session, [need])[0][product_id] == 1


def test_many_jobs_at_once_get_the_same_figures_as_one_by_one(client, db_session):
    jobs, product_ids = _add_stock_and_jobs(db_session, "C", 9)
    together = available_for_jobs(
        db_session, [JobNeed(job.id, product_ids, job.start_date, job.end_date) for job in jobs], BUFFERS
    )
    for job in jobs:
        rows = calculate_product_availability(
            db_session, product_ids, job.start_date, job.end_date, buffers=BUFFERS, exclude_job_id=job.id
        )
        assert together[job.id] == {row["product_id"]: row["available_quantity"] for row in rows}
    assert len({quantity for by_product in together.values() for quantity in by_product.values()}) > 1
