"""Fields both Stockwire and Twenty edit are merged against what both last agreed on."""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.customers.models import Company, Person
from app.domain.integrations import merge
from app.domain.integrations.links import get_link, set_link
from app.domain.integrations.models import IntegrationSyncLog
from app.domain.integrations.sync_engine import (
    sync_company_inbound,
    sync_company_outbound,
    sync_job_inbound,
    sync_job_outbound,
    sync_person_inbound,
    sync_person_outbound,
)
from app.domain.jobs.models import Job


def _tw() -> str:
    return f"tw-{uuid.uuid4().hex[:10]}"


def _client():
    client = MagicMock()
    client.update_object = AsyncMock()
    client.create_object = AsyncMock()
    return client


def _company(db, origin="stockwire", **fields):
    ref = _tw()
    company = Company(
        name=fields.pop("name", f"Merge {uuid.uuid4().hex[:6]}"),
        external_origin=origin,
        **fields,
    )
    db.add(company)
    db.commit()
    set_link(db, "company", company.id, "twenty", ref)
    db.commit()
    return company, ref


def _remote(ref, **fields):
    return {"id": ref, **fields}


# -- companies ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_link_without_a_base_takes_twenty_values_once_and_keeps_a_base_from_then_on(db_session):
    company, ref = _company(db_session, name="Old name", city="Oslo")

    await sync_company_inbound(db_session, _client(), _remote(ref, name="Twenty name", address={"addressCity": "Bergen"}))

    db_session.refresh(company)
    assert (company.name, company.city) == ("Twenty name", "Bergen")
    base = merge.load_base(db_session, "company", company.id)
    assert base["name"] == "Twenty name"


@pytest.mark.asyncio
async def test_a_local_edit_not_yet_pushed_survives_a_pull_that_did_not_change_the_field(db_session):
    company, ref = _company(db_session, name="Base name")
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Base name"))  # makes the base

    company.name = "Edited here"
    db_session.commit()
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Base name"))  # Twenty unchanged

    db_session.refresh(company)
    assert company.name == "Edited here"


@pytest.mark.asyncio
async def test_a_change_made_only_in_twenty_is_taken_and_other_local_fields_are_kept(db_session):
    company, ref = _company(db_session, name="Same", notes="note")
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Same", stockwireNotes="note"))

    company.notes = "local note"
    db_session.commit()
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Renamed in Twenty", stockwireNotes="note"))

    db_session.refresh(company)
    assert company.name == "Renamed in Twenty"
    assert company.notes == "local note"


@pytest.mark.asyncio
async def test_a_field_changed_on_both_sides_goes_to_the_side_that_created_the_record_and_is_logged(db_session):
    mine, my_ref = _company(db_session, origin="stockwire", name="Base")
    theirs, their_ref = _company(db_session, origin="twenty", name="Base")
    for company, ref in ((mine, my_ref), (theirs, their_ref)):
        await sync_company_inbound(db_session, _client(), _remote(ref, name="Base"))
        company.name = "Local edit"
        db_session.commit()
        await sync_company_inbound(db_session, _client(), _remote(ref, name="Twenty edit"))
        db_session.refresh(company)

    assert mine.name == "Local edit"  # created here: stays, and the next push sends it
    assert theirs.name == "Twenty edit"  # created in Twenty: Twenty wins
    notes = [
        row.payload
        for row in db_session.query(IntegrationSyncLog).filter_by(system="twenty", entity_type="company").all()
        if row.payload and "both sides" in row.payload
    ]
    assert any("stockwire wins" in note for note in notes) and any("twenty wins" in note for note in notes)


@pytest.mark.asyncio
async def test_both_sides_changing_a_field_to_the_same_value_is_not_a_conflict(db_session):
    company, ref = _company(db_session, name="Base")
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Base"))
    company.name = "Agreed"
    db_session.commit()

    await sync_company_inbound(db_session, _client(), _remote(ref, name="Agreed"))

    db_session.refresh(company)
    assert company.name == "Agreed" and merge.load_base(db_session, "company", company.id)["name"] == "Agreed"


@pytest.mark.asyncio
async def test_a_push_sends_only_what_changed_here_since_the_base(db_session):
    company, ref = _company(db_session, name="Stable", city="Oslo", notes="n")
    await sync_company_inbound(
        db_session, _client(), _remote(ref, name="Stable", address={"addressCity": "Oslo"}, stockwireNotes="n")
    )

    company.notes = "new note"
    db_session.commit()
    client = _client()
    await sync_company_outbound(db_session, client, company)

    sent = client.update_object.await_args.args[2]
    assert sent["stockwireNotes"] == "new note"
    assert "name" not in sent and "address" not in sent  # unchanged here: not overwritten in Twenty
    assert sent["stockwireId"] == company.id  # the bookkeeping fields still go

    # What was sent is agreed now: the next pull of the same value changes nothing.
    await sync_company_inbound(
        db_session, _client(), _remote(ref, name="Stable", address={"addressCity": "Oslo"}, stockwireNotes="new note")
    )
    db_session.refresh(company)
    assert company.notes == "new note"


@pytest.mark.asyncio
async def test_a_first_push_without_a_base_sends_everything(db_session):
    company, ref = _company(db_session, name="No base", city="Oslo")
    client = _client()

    await sync_company_outbound(db_session, client, company)

    sent = client.update_object.await_args.args[2]
    assert sent["name"] == "No base" and sent["address"]["addressCity"] == "Oslo"
    assert merge.load_base(db_session, "company", company.id)["name"] == "No base"


@pytest.mark.asyncio
async def test_an_empty_value_in_twenty_does_not_clear_ours(db_session):
    company, ref = _company(db_session, name="Keep", notes="keep me")
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Keep", stockwireNotes="keep me"))

    await sync_company_inbound(db_session, _client(), _remote(ref, name="Keep", stockwireNotes=""))

    db_session.refresh(company)
    assert company.notes == "keep me"


# -- persons --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_phone_written_differently_here_is_not_seen_as_a_change_from_twenty(db_session):
    ref = _tw()
    person = Person(
        first_name="Ada", last_name="Merge", phone="070-123 45 67",
        external_origin="stockwire",
    )
    db_session.add(person)
    db_session.commit()
    set_link(db_session, "person", person.id, "twenty", ref)
    db_session.commit()
    await sync_person_outbound(db_session, _client(), person)  # makes the base

    await sync_person_inbound(
        db_session, _client(), {"id": ref, "name": {"firstName": "Ada", "lastName": "Merge"}, "phones": {"primaryPhoneNumber": "+46701234567"}}
    )

    db_session.refresh(person)
    assert person.phone == "070-123 45 67"  # left as typed


# -- jobs -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_job_status_is_compared_as_a_stage_and_a_local_edit_survives(db_session):
    ref = _tw()
    job = Job(
        job_code=f"MRG-{uuid.uuid4().hex[:6]}", company_name="Acme", status="cancelled",
        external_origin="stockwire",
    )
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", ref)
    db_session.commit()
    code = job.job_code
    # "cancelled" and "draft" are both the NEW stage: Twenty showing NEW is no change.
    await sync_job_inbound(db_session, _client(), {"id": ref, "name": f"{code} - Acme", "stage": "NEW"})
    db_session.refresh(job)
    assert job.status == "cancelled" and job.company_name == "Acme"

    job.sales_price = 5000
    db_session.commit()
    await sync_job_inbound(db_session, _client(), {"id": ref, "name": f"{code} - Acme", "stage": "NEW"})
    db_session.refresh(job)
    assert float(job.sales_price) == 5000  # not yet pushed, not overwritten by the pull

    await sync_job_inbound(
        db_session, _client(), {"id": ref, "name": f"{code} - Acme", "stage": "CUSTOMER", "amount": {"amountMicros": 7_000_000_000}}
    )
    db_session.refresh(job)
    assert job.status == "completed"  # Twenty changed the stage
    assert float(job.sales_price) == 5000  # both changed the amount: created here, so ours wins


@pytest.mark.asyncio
async def test_a_job_push_leaves_out_fields_that_did_not_change_here(db_session):
    ref = _tw()
    job = Job(
        job_code=f"MRP-{uuid.uuid4().hex[:6]}", company_name="Acme", status="confirmed",
        external_origin="stockwire",
    )
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", ref)
    db_session.commit()
    await sync_job_outbound(db_session, _client(), job)  # full push: makes the base

    job.sales_price = 1200
    db_session.commit()
    client = _client()
    await sync_job_outbound(db_session, client, job)

    sent = client.update_object.await_args.args[2]
    assert sent["amount"] == {"amountMicros": 1_200_000_000}
    assert "stage" not in sent and "name" not in sent
    assert get_link(db_session, "job", job.id, "twenty").last_snapshot


@pytest.mark.asyncio
async def test_twentys_description_is_always_taken_it_is_never_sent_back(db_session):
    ref = _tw()
    job = Job(
        job_code=f"MRD-{uuid.uuid4().hex[:6]}", company_name="Acme", status="confirmed", description="Local text",
        external_origin="stockwire",
    )
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", ref)
    db_session.commit()
    await sync_job_inbound(db_session, _client(), {"id": ref, "name": f"{job.job_code} - Acme", "stage": "SCREENING", "description": "From Twenty"})
    await sync_job_inbound(db_session, _client(), {"id": ref, "name": f"{job.job_code} - Acme", "stage": "SCREENING", "description": "From Twenty"})

    db_session.refresh(job)
    assert job.description == "From Twenty"
    assert not [
        row for row in db_session.query(IntegrationSyncLog).filter_by(system="twenty", entity_type="job", entity_id=job.id).all()
        if row.payload and "both sides" in row.payload
    ]


@pytest.mark.asyncio
async def test_a_new_job_code_sends_the_opportunity_name_and_the_pull_does_not_grow_the_company_name(db_session):
    ref = _tw()
    job = Job(
        job_code=f"MRC-{uuid.uuid4().hex[:6]}", company_name="Acme", status="confirmed",
        external_origin="stockwire",
    )
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", ref)
    db_session.commit()
    await sync_job_outbound(db_session, _client(), job)

    job.job_code = job.job_code + "X"
    db_session.commit()
    client = _client()
    await sync_job_outbound(db_session, client, job)

    sent = client.update_object.await_args.args[2]
    assert sent["name"] == f"{job.job_code} - Acme"
    await sync_job_inbound(db_session, _client(), {"id": ref, "name": sent["name"], "stage": "SCREENING"})
    db_session.refresh(job)
    assert job.company_name == "Acme"


@pytest.mark.asyncio
async def test_a_status_change_within_one_stage_is_still_sent(db_session):
    ref = _tw()
    job = Job(
        job_code=f"MRS-{uuid.uuid4().hex[:6]}", company_name="Acme", status="draft",
        external_origin="stockwire",
    )
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", ref)
    db_session.commit()
    await sync_job_outbound(db_session, _client(), job)

    job.status = "cancelled"  # the same stage (NEW) as draft
    db_session.commit()
    client = _client()
    await sync_job_outbound(db_session, client, job)

    assert client.update_object.await_args.args[2]["stockwireStatus"] == "cancelled"


@pytest.mark.asyncio
async def test_a_field_emptied_here_is_not_restored_from_twenty(db_session):
    company, ref = _company(db_session, name="Clear", notes="old note")
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Clear", stockwireNotes="old note"))

    company.notes = None
    db_session.commit()
    await sync_company_outbound(db_session, _client(), company)  # the payload leaves empty fields out
    await sync_company_inbound(db_session, _client(), _remote(ref, name="Clear", stockwireNotes="old note"))

    db_session.refresh(company)
    assert company.notes is None
