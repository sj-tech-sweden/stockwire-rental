"""Every record type the syncs read by ``updated_at`` bumps it when it is edited."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.customers.models import Company, Person
from app.domain.inventory.models import Product
from app.domain.jobs.models import Job
from app.domain.projects.models import Project


def _make(model):
    return {
        Job: lambda: Job(job_code="UPD-1", company_name="C", status="confirmed"),
        Company: lambda: Company(name="Updated at AB"),
        Person: lambda: Person(first_name="Ada", last_name="Updated"),
        Product: lambda: Product(sku="UPD-SKU-1", name="Updated product"),
        Project: lambda: Project(name="Updated project"),
    }[model]()


@pytest.mark.parametrize(
    ("model", "field"),
    [(Job, "description"), (Company, "notes"), (Person, "last_name"), (Product, "name"), (Project, "name")],
)
def test_editing_a_record_bumps_updated_at(db_session, model, field):
    record = _make(model)
    # Unique per run: the test database is shared.
    unique = f"{datetime.now(UTC).timestamp()}"
    if model is Job:
        record.job_code = f"UPD-{unique}"[:30]
    if model is Product:
        record.sku = f"UPD-{unique}"[:60]
    db_session.add(record)
    db_session.commit()
    assert record.updated_at is not None

    old = datetime.now(UTC) - timedelta(days=1)
    db_session.query(model).filter(model.id == record.id).update({"updated_at": old}, synchronize_session=False)
    db_session.commit()
    db_session.expire_all()
    record = db_session.get(model, record.id)

    setattr(record, field, f"edited {unique}")
    db_session.commit()
    db_session.refresh(record)

    updated = record.updated_at if record.updated_at.tzinfo else record.updated_at.replace(tzinfo=UTC)
    assert updated > old + timedelta(hours=1)
