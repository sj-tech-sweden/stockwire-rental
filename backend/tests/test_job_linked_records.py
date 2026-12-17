"""The job page's one list of external ids: table links, legacy columns and app links."""

import json
from datetime import date

from app.domain.integrations.links import set_link, unified_job_links
from app.domain.jobs.models import Job, JobExternalLink


def _job(db, code, **extra):
    job = Job(job_code=code, status="confirmed", start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), **extra)
    db.add(job)
    db.commit()
    return job


def _by_key(items):
    return {(item["system"], item["instance_id"]): item for item in items}


def test_a_job_with_nothing_linked_has_an_empty_list(db_session):
    assert unified_job_links(_job(db_session, "LINKS-EMPTY")) == []


def test_legacy_columns_and_app_links_are_listed_together(db_session):
    job = _job(
        db_session,
        "LINKS-ALL",
        external_source="twenty",
        external_reference="opp-1",
        twenty_rental_job_id="rental-1",
        productionplanner_project_id="pp-1",
        eventory_job_ids=json.dumps({"inst-a": "ev-1", "inst-b": "ev-2"}),
    )
    job.external_links.append(JobExternalLink(source="stagewire", reference="sw-9"))
    db_session.commit()

    items = _by_key(unified_job_links(job))

    assert items[("twenty", "")]["external_id"] == "opp-1"
    assert items[("twenty", "rental")]["external_id"] == "rental-1"
    assert items[("productionplanner", "")]["external_id"] == "pp-1"
    assert items[("eventory", "inst-a")]["external_id"] == "ev-1"
    assert items[("eventory", "inst-b")]["external_id"] == "ev-2"
    assert items[("stagewire", "")]["origin"] == "app"
    assert items[("twenty", "")]["origin"] == "sync"


def test_a_table_link_wins_over_the_column_and_is_not_listed_twice(db_session):
    job = _job(db_session, "LINKS-DUP", productionplanner_project_id="pp-old")
    set_link(db_session, "job", job.id, "productionplanner", "pp-new")
    db_session.commit()
    db_session.refresh(job)

    pp = [item for item in unified_job_links(job) if item["system"] == "productionplanner"]

    assert [item["external_id"] for item in pp] == ["pp-new"]


def test_blank_ids_and_unreadable_eventory_json_are_ignored(db_session):
    job = _job(db_session, "LINKS-BAD", productionplanner_project_id="  ", eventory_job_ids="not json")
    assert unified_job_links(job) == []

    job.eventory_job_ids = json.dumps(["not", "a", "mapping"])
    assert unified_job_links(job) == []


def test_the_job_endpoint_returns_the_list(client, db_session):
    job = _job(db_session, "LINKS-API", productionplanner_project_id="pp-api", eventory_job_ids=json.dumps({"i1": "ev-api"}))

    body = client.get(f"/api/v1/jobs/{job.id}").json()

    by_key = _by_key(body["linked_records"])
    assert by_key[("productionplanner", "")]["external_id"] == "pp-api"
    assert by_key[("eventory", "i1")]["external_id"] == "ev-api"
