"""The integration outbox: changes are queued with the change, and the stage reads the queue."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.customers.models import Company
from app.domain.integrations.auto_sync import _outbox_stage
from app.domain.integrations.connectors.base import SyncBusy
from app.domain.integrations.models import IntegrationOutbox
from app.domain.projects.models import Project
from app.domain.venues.models import Venue


@pytest.fixture(autouse=True)
def twenty_on(db_session):
    """Companies, persons and jobs are queued for Twenty only while it is set up and active."""
    from app.domain.integrations.models import TwentyConfig

    config = db_session.query(TwentyConfig).first()
    created = config is None
    saved = None
    if created:
        config = TwentyConfig(api_key="key", is_active=True)
        db_session.add(config)
    else:
        saved = (config.api_key, config.is_active)
        config.api_key, config.is_active = "key", True
    db_session.commit()
    yield config
    db_session.expire_all()
    config = db_session.query(TwentyConfig).first()
    if created:
        db_session.delete(config)
    elif saved is not None:
        config.api_key, config.is_active = saved
    db_session.commit()


def _rows(db, system, entity_type, entity_id):
    db.expire_all()
    return (
        db.query(IntegrationOutbox)
        .filter_by(system=system, entity_type=entity_type, entity_id=entity_id)
        .all()
    )


def _one(db, system, entity_type, entity_id):
    rows = _rows(db, system, entity_type, entity_id)
    return rows[0] if rows else None


def _name() -> str:
    return f"outbox-{uuid.uuid4().hex[:8]}"


# -- writing ------------------------------------------------------------------


def test_a_new_record_is_queued_in_the_same_transaction(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.flush()

    # Not committed yet: rolling back leaves neither the record nor its queue row.
    company_id = company.id
    db_session.rollback()
    assert _rows(db_session, "twenty", "company", company_id) == []

    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    assert _one(db_session, "twenty", "company", company.id).version == 1


def test_nothing_is_queued_for_twenty_while_it_is_off(db_session, twenty_on):
    twenty_on.is_active = False
    db_session.commit()

    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()

    assert _rows(db_session, "twenty", "company", company.id) == []


def test_what_a_push_or_inbound_sync_writes_back_to_a_company_does_not_queue_it_again(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    db_session.query(IntegrationOutbox).filter_by(entity_id=company.id, entity_type="company").delete()
    db_session.commit()

    from app.domain.integrations.links import remember_link

    remember_link(db_session, "company", company, "twenty", f"tw-{company.id}")
    company.external_origin = "twenty"
    db_session.commit()

    assert _rows(db_session, "twenty", "company", company.id) == []


def test_changing_a_queued_record_bumps_its_version_instead_of_adding_a_row(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()

    company.name = _name()
    db_session.commit()
    company.notes = "changed"
    db_session.commit()

    rows = _rows(db_session, "twenty", "company", company.id)
    assert len(rows) == 1 and rows[0].version == 3


def test_a_change_that_only_touches_the_timestamp_is_not_queued(db_session):
    from datetime import UTC, datetime

    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    db_session.query(IntegrationOutbox).filter_by(entity_id=company.id, entity_type="company").delete()
    db_session.commit()

    company.updated_at = datetime.now(UTC)
    db_session.commit()

    assert _rows(db_session, "twenty", "company", company.id) == []


def test_deleting_a_record_removes_its_queue_row(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    company_id = company.id
    assert _one(db_session, "twenty", "company", company_id) is not None

    db_session.delete(company)
    db_session.commit()

    assert _rows(db_session, "twenty", "company", company_id) == []


def test_a_project_is_queued_only_while_productionplanner_auto_sync_is_on(db_session):
    project = Project(name=_name(), productionplanner_auto_sync=False)
    db_session.add(project)
    db_session.commit()
    assert _rows(db_session, "productionplanner", "project", project.id) == []

    project.productionplanner_auto_sync = True
    db_session.commit()
    assert _one(db_session, "productionplanner", "project", project.id) is not None

    project.productionplanner_auto_sync = False
    db_session.commit()
    assert _rows(db_session, "productionplanner", "project", project.id) == []


def test_what_a_push_writes_back_to_a_project_does_not_queue_it_again(db_session):
    project = Project(name=_name(), productionplanner_auto_sync=True)
    db_session.add(project)
    db_session.commit()
    db_session.query(IntegrationOutbox).filter_by(entity_id=project.id, entity_type="project").delete()
    db_session.commit()

    from app.domain.integrations.links import set_link

    set_link(db_session, "project", project.id, "productionplanner", f"pp-{project.id}")
    project.productionplanner_create_progress = "[]"
    db_session.commit()

    assert _rows(db_session, "productionplanner", "project", project.id) == []


def test_a_new_customer_or_venue_name_queues_the_projects_that_show_it(db_session):
    company = Company(name=_name())
    venue = Venue(name=_name())
    db_session.add_all([company, venue])
    db_session.commit()
    shown = Project(name=_name(), productionplanner_auto_sync=True, company_id=company.id, venue_id=venue.id)
    other_company = Project(name=_name(), productionplanner_auto_sync=True)
    opted_out = Project(name=_name(), productionplanner_auto_sync=False, company_id=company.id, venue_id=venue.id)
    db_session.add_all([shown, other_company, opted_out])
    db_session.commit()
    db_session.query(IntegrationOutbox).filter(IntegrationOutbox.entity_type == "project").delete()
    db_session.commit()

    company.name = _name()
    db_session.commit()
    assert _one(db_session, "productionplanner", "project", shown.id).version == 1
    assert _rows(db_session, "productionplanner", "project", other_company.id) == []
    assert _rows(db_session, "productionplanner", "project", opted_out.id) == []

    venue.address = "New street 1"
    db_session.commit()
    assert _one(db_session, "productionplanner", "project", shown.id).version == 2

    # Fields a payload does not show are no reason to queue.
    company.notes = "internal note"
    db_session.commit()
    assert _one(db_session, "productionplanner", "project", shown.id).version == 2


# -- reading ------------------------------------------------------------------


class _Connector:
    system = "twenty"
    entity_types = ("company",)
    logs_itself = True

    def __init__(self, push, scope=None):
        self._push = push
        if scope is not None:
            self.scope = scope

    def model(self, entity_type):
        return Company

    def payload(self, entity_type, record):
        return {"name": record.name}

    async def push(self, db, entity_type, record):
        return await self._push(db, entity_type, record)


def _run(db, connector):
    return asyncio.run(_outbox_stage(db, connector, "company"))


def _queue_only(db, *companies):
    """Leave exactly these companies queued for twenty (the shared test DB keeps others)."""
    db.query(IntegrationOutbox).filter_by(system="twenty", entity_type="company").delete()
    db.commit()
    for company in companies:
        db.add(IntegrationOutbox(system="twenty", entity_type="company", entity_id=company.id))
    db.commit()


def test_the_stage_pushes_only_queued_records_and_clears_their_rows(db_session):
    queued = Company(name=_name())
    untouched = Company(name=_name())
    db_session.add_all([queued, untouched])
    db_session.commit()
    _queue_only(db_session, queued)
    pushed_ids = []

    async def push(db, entity_type, record):
        pushed_ids.append(record.id)
        return f"tw-{uuid.uuid4().hex}"

    assert _run(db_session, _Connector(push)) == (1, 0)

    assert pushed_ids == [queued.id]
    assert _rows(db_session, "twenty", "company", queued.id) == []


def test_a_queued_record_that_did_not_change_is_cleared_without_a_push(db_session):
    from app.domain.integrations.links import payload_hash, record_sync, set_link

    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    link = set_link(db_session, "company", company.id, "twenty", f"tw-{uuid.uuid4().hex}")
    record_sync(link, payload_hash({"name": company.name}))
    db_session.commit()
    _queue_only(db_session, company)
    calls = []

    async def push(db, entity_type, record):
        calls.append(record.id)
        return "x"

    assert _run(db_session, _Connector(push)) == (0, 0)
    assert calls == [] and _rows(db_session, "twenty", "company", company.id) == []


def test_a_failed_push_keeps_its_row_with_the_error_and_the_next_run_retries_it(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    _queue_only(db_session, company)

    async def failing(db, entity_type, record):
        raise RuntimeError("Twenty rejected it")

    assert _run(db_session, _Connector(failing)) == (0, 1)
    row = _one(db_session, "twenty", "company", company.id)
    assert row.attempts == 1 and "Twenty rejected it" in row.last_error
    assert row.next_attempt_at is not None

    # Still backing off: the next run leaves it alone.
    assert _run(db_session, _Connector(failing)) == (0, 0)
    assert _one(db_session, "twenty", "company", company.id).attempts == 1

    # Its time has come.
    row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    async def working(db, entity_type, record):
        return f"tw-{uuid.uuid4().hex}"

    assert _run(db_session, _Connector(working)) == (1, 0)
    assert _rows(db_session, "twenty", "company", company.id) == []


def test_a_change_made_during_a_push_is_kept_for_the_next_run(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    _queue_only(db_session, company)
    company_id = company.id

    async def push(db, entity_type, record):
        # Someone else saves the record while it is being pushed.
        from app.db import session as session_module

        other = session_module.SessionLocal()
        try:
            other.get(Company, company_id).notes = "edited meanwhile"
            other.commit()
        finally:
            other.close()
        return f"tw-{uuid.uuid4().hex}"

    assert _run(db_session, _Connector(push)) == (1, 0)

    row = _one(db_session, "twenty", "company", company_id)
    assert row is not None and row.version == 2


def test_a_busy_record_keeps_its_row_and_is_not_a_failure(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    _queue_only(db_session, company)

    async def busy(db, entity_type, record):
        raise SyncBusy("already syncing")

    assert _run(db_session, _Connector(busy)) == (0, 0)
    row = _one(db_session, "twenty", "company", company.id)
    assert row is not None and row.attempts == 0


def test_a_row_for_a_missing_or_out_of_scope_record_is_cleared(db_session):
    kept_out = Company(name=_name())
    db_session.add(kept_out)
    db_session.commit()
    _queue_only(db_session, kept_out)
    db_session.add(IntegrationOutbox(system="twenty", entity_type="company", entity_id=987654321))
    db_session.commit()
    calls = []

    async def push(db, entity_type, record):
        calls.append(record.id)
        return "x"

    connector = _Connector(push, scope=lambda entity_type, query: query.filter(Company.id < 0))
    assert _run(db_session, connector) == (0, 0)

    assert calls == []
    assert _rows(db_session, "twenty", "company", kept_out.id) == []
    assert _rows(db_session, "twenty", "company", 987654321) == []


def test_productionplanner_reads_the_outbox_every_run_and_sweeps_once_a_day(monkeypatch):
    from app.domain.integrations import auto_sync

    calls = []

    async def outbox(db, connector, entity_type):
        calls.append("outbox")
        return 0, 0

    async def sweep(db, connector, entity_type, since, **kwargs):
        calls.append(("sweep", since))
        return 0, 0

    monkeypatch.setattr(auto_sync, "_outbox_stage", outbox)
    monkeypatch.setattr(auto_sync, "_outbound_stage", sweep)
    monkeypatch.setitem(auto_sync._productionplanner_state, "last_sweep", None)

    asyncio.run(auto_sync._push_productionplanner_projects(None, object()))
    asyncio.run(auto_sync._push_productionplanner_projects(None, object()))

    assert calls == ["outbox", ("sweep", None), "outbox"]  # the second run only drains the outbox


def test_a_failing_queue_write_does_not_stop_the_users_own_save(db_session, monkeypatch):
    from app.domain.integrations import outbox

    def broken(*args, **kwargs):
        raise RuntimeError("outbox table is missing")

    monkeypatch.setattr(outbox, "_upsert", broken)
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()

    db_session.expire_all()
    assert db_session.get(Company, company.id) is not None


def test_the_wait_between_retries_doubles_up_to_six_hours():
    from app.domain.integrations.outbox import retry_delay

    assert [retry_delay(n) for n in (1, 2, 3, 4)] == [timedelta(minutes=m) for m in (1, 2, 4, 8)]
    assert retry_delay(50) == timedelta(hours=6)


def test_a_new_change_to_a_backing_off_record_is_sent_at_once(db_session):
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    row = _one(db_session, "twenty", "company", company.id)
    row.attempts, row.last_error = 5, "boom"
    row.next_attempt_at = datetime.now(UTC) + timedelta(hours=5)
    db_session.commit()

    company.notes = "fixed it"
    db_session.commit()

    row = _one(db_session, "twenty", "company", company.id)
    assert row.attempts == 0 and row.next_attempt_at is None and row.last_error is None


def test_a_record_that_fails_in_a_sweep_goes_to_the_outbox_with_a_backoff_and_is_not_retried_by_the_next_sweep(db_session):
    from app.domain.integrations.auto_sync import _outbound_stage

    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    _queue_only(db_session)  # nothing queued: the sweep finds the company by itself
    calls = []

    async def failing(db, entity_type, record):
        calls.append(record.id)
        raise RuntimeError("Twenty is down")

    connector = _Connector(failing, scope=lambda entity_type, query: query.filter(Company.id == company.id))
    assert asyncio.run(_outbound_stage(db_session, connector, "company", None, queue_failures=True)) == (0, 1)
    row = _one(db_session, "twenty", "company", company.id)
    assert row.attempts == 1 and "Twenty is down" in row.last_error and row.next_attempt_at is not None

    # A second sweep and a drain both leave it alone until its backoff is over.
    assert asyncio.run(_outbound_stage(db_session, connector, "company", None, queue_failures=True)) == (0, 0)
    assert _run(db_session, connector) == (0, 0)
    assert calls == [company.id]


# -- the job that sends the queue ---------------------------------------------


def test_the_twenty_outbox_job_pushes_queued_changes_even_with_no_sync_interval(db_session, twenty_on, monkeypatch):
    from app.domain.integrations import auto_sync

    twenty_on.sync_interval_minutes = 0
    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    company_id = company.id
    assert _one(db_session, "twenty", "company", company_id) is not None

    seen = []

    async def fake_drain(db, client):
        seen.append(client)
        db.query(IntegrationOutbox).filter_by(system="twenty", entity_type="company", entity_id=company_id).delete()
        db.commit()
        return 1, 0

    monkeypatch.setattr(auto_sync, "_drain_twenty_outbox", fake_drain)
    auto_sync._run_twenty_outbox()

    assert len(seen) == 1
    assert _rows(db_session, "twenty", "company", company_id) == []


def test_the_twenty_outbox_job_does_nothing_while_twenty_is_off(db_session, twenty_on, monkeypatch):
    from app.domain.integrations import auto_sync

    twenty_on.is_active = False
    db_session.commit()

    async def boom(db, client):
        raise AssertionError("must not drain")

    monkeypatch.setattr(auto_sync, "_drain_twenty_outbox", boom)
    auto_sync._run_twenty_outbox()


def test_the_twenty_outbox_job_raises_when_a_push_failed_so_the_runner_backs_off(db_session, twenty_on, monkeypatch):
    from app.domain.integrations import auto_sync

    db_session.add(Company(name=_name()))
    db_session.commit()

    async def failing(db, client):
        return 0, 2

    monkeypatch.setattr(auto_sync, "_drain_twenty_outbox", failing)
    with pytest.raises(RuntimeError):
        auto_sync._run_twenty_outbox()


def test_deleting_a_record_removes_its_external_links(db_session):
    from app.domain.integrations.links import get_link, set_link

    company = Company(name=_name())
    db_session.add(company)
    db_session.commit()
    company_id = company.id
    set_link(db_session, "company", company_id, "twenty", f"tw-del-{company_id}")
    db_session.commit()

    db_session.delete(company)
    db_session.commit()

    assert get_link(db_session, "company", company_id, "twenty") is None
    # The same Twenty id can be linked to a new record.
    other = Company(name=_name())
    db_session.add(other)
    db_session.commit()
    set_link(db_session, "company", other.id, "twenty", f"tw-del-{company_id}")
