"""External links and the incremental Twenty outbound sync."""

import asyncio
from datetime import UTC, datetime

import pytest

from app.domain.customers.models import Company, Person
from app.domain.integrations.auto_sync import _outbound_stage
from app.domain.integrations.links import (
    ExternalLinkConflict,
    get_link,
    links_for,
    payload_hash,
    record_sync,
    set_link,
)


def test_set_link_creates_then_updates_the_same_row(db_session):
    company = Company(name="Acme")
    db_session.add(company)
    db_session.commit()

    first = set_link(db_session, "company", company.id, "twenty", "tw-1")
    again = set_link(db_session, "company", company.id, "twenty", "tw-2")
    db_session.commit()

    assert first.id == again.id
    assert get_link(db_session, "company", company.id, "twenty").external_id == "tw-2"
    assert [link.system for link in links_for(db_session, "company", company.id)] == ["twenty"]


def test_instances_of_one_system_are_separate_links(db_session):
    company = Company(name="Acme")
    db_session.add(company)
    db_session.commit()

    set_link(db_session, "company", company.id, "eventory", "ev-a", instance_id="inst-a")
    set_link(db_session, "company", company.id, "eventory", "ev-b", instance_id="inst-b")
    db_session.commit()

    assert len(links_for(db_session, "company", company.id)) == 2


def test_external_id_cannot_point_at_two_records(db_session):
    first = Company(name="First")
    second = Company(name="Second")
    db_session.add_all([first, second])
    db_session.commit()

    set_link(db_session, "company", first.id, "twenty", "tw-shared")
    db_session.commit()
    with pytest.raises(ExternalLinkConflict):
        set_link(db_session, "company", second.id, "twenty", "tw-shared")


def test_payload_hash_is_stable_and_changes_with_content():
    assert payload_hash({"a": 1, "b": "x"}) == payload_hash({"b": "x", "a": 1})
    assert payload_hash({"a": 1}) != payload_hash({"a": 2})


def test_record_sync_stores_hash_and_time(db_session):
    company = Company(name="Acme")
    db_session.add(company)
    db_session.commit()
    link = set_link(db_session, "company", company.id, "twenty", "tw-1")

    record_sync(link, "abc")

    assert link.last_hash == "abc"
    assert link.last_synced_at is not None


class _FakeConnector:
    """Stands in for a connector: maps with payload_fn, pushes with push_fn."""

    system = "twenty"
    entity_types = ("company", "person")
    logs_itself = True  # like the real Twenty connector, so the stage writes no log rows

    def __init__(self, model, push_fn, payload_fn):
        self._model = model
        self._push = push_fn
        self._payload = payload_fn

    def model(self, entity_type):
        return self._model

    def payload(self, entity_type, record):
        return self._payload(record)

    async def push(self, db, entity_type, record):
        return await self._push(db, entity_type, record)


def _fake_push(calls):
    async def push(db, entity_type, record):
        calls.append(record.id)
        return f"push-{record.id}"

    return push


def test_outbound_stage_pushes_only_changed_companies(db_session):
    companies = [Company(name=f"Co {n}") for n in range(3)]
    db_session.add_all(companies)
    db_session.commit()
    def payload(company):
        return {"name": company.name}

    calls: list[int] = []
    push = _fake_push(calls)

    # First run: nothing is linked yet, so every company in the database is pushed.
    total = db_session.query(Company).count()
    pushed, failed = asyncio.run(_outbound_stage(db_session, _FakeConnector(Company, push, payload), "company", None))
    assert (pushed, failed) == (total, 0)
    assert {company.id for company in companies} <= set(calls)

    # Second run, nothing changed since the first: the hashes match, nothing is pushed.
    since = datetime.now(UTC)
    calls.clear()
    pushed, failed = asyncio.run(_outbound_stage(db_session, _FakeConnector(Company, push, payload), "company", since))
    assert (pushed, failed) == (0, 0)
    assert calls == []

    # One company changes: only that one is read and pushed.
    since = datetime.now(UTC)
    changed = companies[1]
    changed.name = "Renamed"
    db_session.commit()
    calls.clear()
    pushed, failed = asyncio.run(_outbound_stage(db_session, _FakeConnector(Company, push, payload), "company", since))
    assert (pushed, failed) == (1, 0)
    assert calls == [changed.id]


def test_failed_push_is_counted_and_retried(db_session):
    company = Company(name="Flaky")
    db_session.add(company)
    db_session.commit()

    async def broken(db, entity_type, record):
        raise RuntimeError("Twenty is down")

    def payload(record):
        return {"name": record.name}

    pushed, failed = asyncio.run(_outbound_stage(db_session, _FakeConnector(Company, broken, payload), "company", None))
    assert (pushed, failed) == (0, 1)
    assert get_link(db_session, "company", company.id, "twenty") is None

    calls: list[int] = []
    pushed, failed = asyncio.run(
        _outbound_stage(db_session, _FakeConnector(Company, _fake_push(calls), payload), "company", None)
    )
    assert (pushed, failed) == (1, 0)
    assert calls == [company.id]


def test_person_outbound_uses_the_same_stage(db_session):
    person = Person(first_name="Ada", last_name="Lovelace")
    db_session.add(person)
    db_session.commit()
    calls: list[int] = []
    def payload(record):
        return {"name": record.first_name}


    pushed, _ = asyncio.run(_outbound_stage(db_session, _FakeConnector(Person, _fake_push(calls), payload), "person", None))

    assert pushed == 1
    assert get_link(db_session, "person", person.id, "twenty").external_id == f"push-{person.id}"


def test_job_read_lists_all_its_external_links(db_session):
    from datetime import date

    from app.domain.jobs.models import Job
    from app.domain.jobs.schemas import JobRead

    job = Job(job_code="LINK-1", status="confirmed", start_date=date(2026, 12, 20), end_date=date(2026, 12, 21))
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", "tw-opp-7")
    set_link(db_session, "job", job.id, "productionplanner", "pp-job-7")
    set_link(db_session, "job", job.id, "eventory", "ev-7", instance_id="inst-a")
    db_session.commit()
    db_session.refresh(job)

    read = JobRead.model_validate(job)

    assert sorted((link.system, link.instance_id, link.external_id) for link in read.links) == [
        ("eventory", "inst-a", "ev-7"),
        ("productionplanner", "", "pp-job-7"),
        ("twenty", "", "tw-opp-7"),
    ]


def test_failed_push_rolls_back_its_own_writes_and_keeps_the_others(db_session):
    keep = Company(name="Keep")
    broken = Company(name="Broken")
    db_session.add_all([keep, broken])
    db_session.commit()

    async def half_done(db, entity_type, record):
        if record.name == "Broken":
            record.name = "Half written"
            db.flush()
            raise RuntimeError("Twenty rejected it")
        return f"push-{record.id}"

    def payload(record):
        return {"name": record.name}

    pushed, failed = asyncio.run(
        _outbound_stage(db_session, _FakeConnector(Company, half_done, payload), "company", None)
    )

    assert (pushed, failed) == (1, 1)
    db_session.expire_all()
    assert db_session.get(Company, broken.id).name == "Broken"
    assert get_link(db_session, "company", keep.id, "twenty").external_id == f"push-{keep.id}"
    assert get_link(db_session, "company", broken.id, "twenty") is None


def test_twenty_connector_maps_each_entity_type_to_its_model_and_payload(db_session):
    from app.domain.integrations.connectors.twenty import TwentyConnector
    from app.domain.integrations.sync_engine import _company_to_company_payload
    from app.domain.jobs.models import Job

    connector = TwentyConnector(client=None)
    company = Company(name="Mapped")
    db_session.add(company)
    db_session.commit()

    assert connector.system == "twenty"
    assert connector.entity_types == ("company", "person", "job")
    assert connector.model("job") is Job
    assert connector.model("company") is Company
    assert connector.payload("company", company) == _company_to_company_payload(company)


def test_twenty_connector_refuses_an_unknown_entity_type():
    import pytest

    from app.domain.integrations.connectors.twenty import TwentyConnector

    with pytest.raises(KeyError):
        TwentyConnector(client=None).model("invoice")


def test_every_connector_entity_type_has_a_log_label():
    from app.domain.integrations.auto_sync import STAGE_LABELS
    from app.domain.integrations.connectors.twenty import TwentyConnector

    assert set(STAGE_LABELS) == set(TwentyConnector.entity_types)
    assert STAGE_LABELS["company"] == "companies"
