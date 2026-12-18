"""Other apps' links to a job (Stagewire) live apart from the Twenty/subrental link."""

from app.domain.integrations.links import set_link
from app.domain.jobs.models import Job, JobExternalLink

JOBS_URL = "/api/v1/jobs"


def _create(client, code, **extra):
    return client.post(JOBS_URL, json={"job_code": code, "status": "draft", **extra})


def _link(source="stagewire", reference="sw-1"):
    return {"external_source": source, "external_reference": reference}


def test_app_link_does_not_touch_the_twenty_link(client, db_session):
    job = Job(job_code="EL-TW", status="draft")
    db_session.add(job)
    db_session.commit()
    set_link(db_session, "job", job.id, "twenty", "opp-1")
    db_session.commit()

    response = client.put(f"{JOBS_URL}/{job.id}", json=_link())

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["external_source"], body["external_reference"]) == ("twenty", "opp-1")
    assert body["external_links"] == [{"source": "stagewire", "reference": "sw-1"}]
    db_session.expire_all()
    assert db_session.get(Job, job.id).external_reference == "opp-1"


def test_a_retried_create_returns_the_job_it_already_made(client, db_session):
    first = _create(client, "EL-RETRY", **_link(reference="sw-retry"))
    again = _create(client, "EL-RETRY", **_link(reference="sw-retry"))

    assert first.status_code == 200 and again.status_code == 200, again.text
    assert again.json()["id"] == first.json()["id"]
    assert db_session.query(Job).filter_by(job_code="EL-RETRY").count() == 1


def test_a_different_job_with_a_linked_reference_is_refused(client, db_session):
    _create(client, "EL-FIRST", **_link(reference="sw-same"))

    response = _create(client, "EL-SECOND", **_link(reference="sw-same"))

    assert response.status_code == 409
    assert "EL-FIRST" in response.json()["detail"]
    assert db_session.query(Job).filter_by(job_code="EL-SECOND").count() == 0


def test_linking_a_reference_to_another_job_moves_it(client, db_session):
    # Stagewire relinks its job to another rental job: the link moves, and the
    # title/notes sent in the same update are saved.
    first = _create(client, "EL-A", **_link(reference="sw-moved")).json()
    other = _create(client, "EL-B").json()

    response = client.put(f"{JOBS_URL}/{other['id']}", json={**_link(reference="sw-moved"), "notes": "relinked"})

    assert response.status_code == 200, response.text
    assert response.json()["notes"] == "relinked"
    assert response.json()["external_links"] == [{"source": "stagewire", "reference": "sw-moved"}]
    assert client.get(f"{JOBS_URL}/{first['id']}").json()["external_links"] == []
    assert db_session.query(JobExternalLink).filter_by(reference="sw-moved").count() == 1


def test_relinking_replaces_the_link_for_that_source(client, db_session):
    job = _create(client, "EL-RE", **_link(reference="sw-old")).json()

    client.put(f"{JOBS_URL}/{job['id']}", json=_link(reference="sw-new"))
    client.put(f"{JOBS_URL}/{job['id']}", json=_link(source="other-app", reference="x-1"))

    links = client.get(f"{JOBS_URL}/{job['id']}").json()["external_links"]
    assert links == [{"source": "other-app", "reference": "x-1"}, {"source": "stagewire", "reference": "sw-new"}]


def test_built_in_sources_and_half_links_are_refused(client):
    assert _create(client, "EL-SYS", **_link(source="twenty", reference="opp-x")).status_code == 422
    assert _create(client, "EL-SUB", **_link(source="stockwire_subrental", reference="p:1")).status_code == 422
    assert _create(client, "EL-HALF", external_source="stagewire").status_code == 422
    job = _create(client, "EL-OK").json()
    assert client.put(f"{JOBS_URL}/{job['id']}", json={"external_reference": "sw-9"}).status_code == 422


def test_list_jobs_finds_a_job_by_its_link(client, db_session):
    linked = _create(client, "EL-FIND", **_link(reference="sw-find")).json()
    _create(client, "EL-NOISE")
    twenty = Job(job_code="EL-TW2", status="draft")
    db_session.add(twenty)
    db_session.commit()
    set_link(db_session, "job", twenty.id, "twenty", "opp-2")
    db_session.commit()

    found = client.get(JOBS_URL, params=_link(reference="sw-find")).json()
    by_twenty = client.get(JOBS_URL, params=_link(source="twenty", reference="opp-2")).json()

    assert [job["id"] for job in found["items"]] == [linked["id"]]
    assert [job["job_code"] for job in by_twenty["items"]] == ["EL-TW2"]
    assert client.get(JOBS_URL, params={"external_source": "stagewire"}).status_code == 422


def test_deleting_a_job_drops_its_links(client, db_session):
    job = _create(client, "EL-DEL", **_link(reference="sw-del")).json()

    assert client.delete(f"{JOBS_URL}/{job['id']}").status_code == 204

    assert db_session.query(JobExternalLink).filter_by(reference="sw-del").count() == 0
    # the reference is free again
    assert _create(client, "EL-DEL2", **_link(reference="sw-del")).status_code == 200
