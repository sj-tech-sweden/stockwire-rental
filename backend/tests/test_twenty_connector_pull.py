"""The pull side of the connector interface: Twenty's pages, applying a record, and the shared stage."""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.customers.models import Company
from app.domain.integrations import auto_sync, sync_engine
from app.domain.integrations.connectors.twenty import TwentyConnector, _page
from app.domain.integrations.links import get_link, set_link
from app.domain.jobs.models import Job


def _tw() -> str:
    return f"tw-{uuid.uuid4().hex[:10]}"


def _client(**pages):
    client = MagicMock()
    client.list_objects = AsyncMock(side_effect=lambda name, limit, offset: pages[name][offset // limit] if offset // limit < len(pages[name]) else {"data": []})
    client.update_object = AsyncMock()
    client.create_object = AsyncMock(return_value={"data": {}})
    return client


async def _collect(connector, entity_type):
    return [page async for page in connector.pull_changes(entity_type)]


def test_a_list_response_is_read_whichever_shape_it_has():
    assert _page({"data": [{"id": "1"}]}, "companies") == [{"id": "1"}]
    assert _page({"data": {"companies": [{"id": "1"}]}}, "companies") == [{"id": "1"}]
    assert _page({"data": {"companies": {"edges": [{"node": {"id": "1"}}]}}}, "companies") == [{"node": {"id": "1"}}]
    assert _page({"data": "nonsense"}, "companies") == []
    assert _page({}, "companies") == []


@pytest.mark.asyncio
async def test_pull_pages_through_a_type_until_a_short_page(monkeypatch):
    monkeypatch.setattr(sync_engine, "SYNC_PAGE_SIZE", 2)
    client = _client(companies=[
        {"data": {"companies": {"edges": [{"node": {"id": "a"}}, {"node": {"id": "b"}}]}}},
        {"data": [{"id": "c"}]},
    ])

    pages = await _collect(TwentyConnector(client), "company")

    assert [[r["id"] for r in page] for page in pages] == [["a", "b"], ["c"]]
    assert [call.args[0] for call in client.list_objects.call_args_list] == ["companies", "companies"]


@pytest.mark.asyncio
async def test_pull_reads_each_type_from_its_twenty_object():
    client = _client(people=[{"data": []}], opportunities=[{"data": []}])
    connector = TwentyConnector(client)

    assert await _collect(connector, "person") == []
    assert await _collect(connector, "job") == []
    assert [call.args[0] for call in client.list_objects.call_args_list] == ["people", "opportunities"]


@pytest.mark.asyncio
async def test_applying_a_new_company_creates_it_and_writes_our_fields_back(db_session):
    ref = _tw()
    client = _client()
    client.update_object = AsyncMock()

    result = await TwentyConnector(client).apply(db_session, "company", {"id": ref, "name": "Pulled Co"})

    assert result == "created"
    company = db_session.query(Company).filter_by(name="Pulled Co").one()
    assert get_link(db_session, "company", company.id, "twenty").external_id == ref
    client.update_object.assert_awaited()  # the write-back


@pytest.mark.asyncio
async def test_a_failed_write_back_does_not_undo_the_import(db_session, monkeypatch):
    monkeypatch.setattr(sync_engine, "sync_company_outbound", AsyncMock(side_effect=RuntimeError("down")))
    ref = _tw()

    result = await TwentyConnector(_client()).apply(db_session, "company", {"id": ref, "name": "Kept Co"})

    assert result == "created"
    assert db_session.query(Company).filter_by(name="Kept Co").count() == 1


@pytest.mark.asyncio
async def test_applying_a_known_company_updates_it_and_an_unknown_opportunity_is_ignored(db_session):
    ref = _tw()
    company = Company(name="Known", external_origin="twenty")
    db_session.add(company)
    db_session.commit()
    set_link(db_session, "company", company.id, "twenty", ref)
    db_session.commit()
    connector = TwentyConnector(_client())

    assert await connector.apply(db_session, "company", {"id": ref, "name": "Known"}) == "updated"
    assert await connector.apply(db_session, "job", {"id": _tw(), "name": "X"}) == "ignored"

    job = Job(job_code=f"PULL-{uuid.uuid4().hex[:6]}", status="confirmed")
    db_session.add(job)
    db_session.commit()
    opp = _tw()
    set_link(db_session, "job", job.id, "twenty", opp)
    db_session.commit()
    assert await connector.apply(db_session, "job", {"id": opp, "name": "Y", "stage": "CUSTOMER"}) == "updated"


class _Fake:
    system = "twenty"
    entity_types = ("company",)

    def __init__(self, records, fail=()):
        self.records, self.fail = records, set(fail)

    async def pull_changes(self, entity_type, since=None):
        yield self.records[:2]
        yield self.records[2:]

    async def apply(self, db, entity_type, remote):
        if remote["id"] in self.fail:
            raise RuntimeError("bad record")
        return "ignored" if remote["id"] == "skip" else "created"


@pytest.mark.asyncio
async def test_the_stage_isolates_a_failing_record_and_counts_each_outcome(db_session):
    seen = []
    records = [{"id": "a"}, {"id": "bad"}, {"id": "skip"}, {"id": "d"}]

    counts = await auto_sync.inbound_stage(
        db_session, _Fake(records, fail={"bad"}), "company", on_record=lambda c, remote, result: seen.append((remote["id"], result))
    )

    assert (counts.processed, counts.synced, counts.failed) == (4, 2, 1)
    assert seen == [("a", "created"), ("bad", None), ("skip", "ignored"), ("d", "created")]


@pytest.mark.asyncio
async def test_a_sync_run_pulls_every_type_through_the_connector(db_session, monkeypatch):
    ref = _tw()
    client = _client(
        companies=[{"data": [{"id": ref, "name": "Run Co"}]}],
        people=[{"data": []}],
        opportunities=[{"data": []}],
    )
    monkeypatch.setattr(auto_sync, "_outbox_stage", AsyncMock(return_value=(0, 0)))
    monkeypatch.setattr(sync_engine, "sync_quotes_to_twenty", AsyncMock(return_value=[]))

    await auto_sync._do_sync(db_session, client)

    assert db_session.query(Company).filter_by(name="Run Co").count() == 1
    assert [call.args[0] for call in client.list_objects.call_args_list] == ["companies", "people", "opportunities"]


@pytest.mark.asyncio
async def test_a_failed_write_back_clears_the_session_so_the_next_record_is_not_hit(db_session, monkeypatch):
    monkeypatch.setattr(sync_engine, "sync_company_outbound", AsyncMock(side_effect=RuntimeError("write-back failed")))
    rollbacks = []
    real_rollback = db_session.rollback
    monkeypatch.setattr(db_session, "rollback", lambda: (rollbacks.append(1), real_rollback())[1])

    result = await TwentyConnector(_client()).apply(db_session, "company", {"id": _tw(), "name": "Break A"})

    assert result == "created" and rollbacks == [1]
    assert db_session.query(Company).filter_by(name="Break A").count() == 1  # the import survived the rollback
