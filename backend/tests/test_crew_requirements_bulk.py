"""Bulk crew requirement save must upsert in place and never drop assignments (#943)."""
from app.domain.crew.models import CrewMember, CrewRole, CrewSkill, JobCrewAssignment
from app.domain.customers.models import Person
from app.domain.jobs.models import Job


def _setup(db_session, code):
    role = CrewRole(name=f"Role {code}", default_hourly_rate=700)
    job = Job(job_code=code, status="planning")
    other_job = Job(job_code=f"{code}-OTHER", status="planning")
    person = Person(first_name="Ada", last_name=code)
    db_session.add_all([role, job, other_job, person])
    db_session.commit()
    member = CrewMember(person_id=person.id)
    db_session.add(member)
    db_session.commit()
    return role, job, other_job, member


def _create_req(client, job_id, role_id, **extra):
    resp = client.post(
        f"/api/v1/crew/jobs/{job_id}/crew-requirements",
        json={"job_id": job_id, "crew_role_id": role_id, "quantity": 1, **extra},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _bulk(client, job_id, items):
    return client.put(f"/api/v1/crew/jobs/{job_id}/crew-requirements/bulk", json={"items": items})


def test_bulk_updates_existing_rows_in_place_and_keeps_assignments(client, db_session):
    role, job, _, member = _setup(db_session, "J-BULK-KEEP")
    req = _create_req(client, job.id, role.id)
    assign = client.post(
        "/api/v1/crew/assignments",
        json={"job_crew_requirement_id": req["id"], "crew_member_id": member.id},
    )
    assert assign.status_code == 201, assign.text

    resp = _bulk(client, job.id, [
        {"id": req["id"], "crew_role_id": role.id, "quantity": 3, "notes": "updated"},
        {"custom_role_name": "Runner", "quantity": 2},
    ])

    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert len(rows) == 2
    kept = next(r for r in rows if r["id"] == req["id"])
    assert kept["quantity"] == 3
    assert kept["notes"] == "updated"
    added = next(r for r in rows if r["id"] != req["id"])
    assert added["custom_role_name"] == "Runner"
    db_session.expire_all()
    assert db_session.query(JobCrewAssignment).filter_by(job_crew_requirement_id=req["id"]).count() == 1


def test_bulk_replaces_skills_on_existing_row(client, db_session):
    role, job, _, _ = _setup(db_session, "J-BULK-SKILL")
    skill_a, skill_b = CrewSkill(name="Rigging J-BULK"), CrewSkill(name="Audio J-BULK")
    db_session.add_all([skill_a, skill_b])
    db_session.commit()
    req = _create_req(client, job.id, role.id, skill_ids=[skill_a.id])

    resp = _bulk(client, job.id, [{"id": req["id"], "crew_role_id": role.id, "skill_ids": [skill_b.id]}])

    assert resp.status_code == 200, resp.text
    assert [s["id"] for s in resp.json()[0]["skills"]] == [skill_b.id]


def test_bulk_deletes_missing_rows_without_assignments(client, db_session):
    role, job, _, _ = _setup(db_session, "J-BULK-DEL")
    keep = _create_req(client, job.id, role.id)
    drop = _create_req(client, job.id, role.id)

    resp = _bulk(client, job.id, [{"id": keep["id"], "crew_role_id": role.id}])

    assert resp.status_code == 200, resp.text
    assert [r["id"] for r in resp.json()] == [keep["id"]]
    assert drop["id"] not in [r["id"] for r in client.get(f"/api/v1/crew/jobs/{job.id}/crew-requirements").json()]


def test_bulk_refuses_to_delete_a_row_with_assignments(client, db_session):
    role, job, _, member = _setup(db_session, "J-BULK-409")
    keep = _create_req(client, job.id, role.id)
    assigned = _create_req(client, job.id, role.id)
    client.post(
        "/api/v1/crew/assignments",
        json={"job_crew_requirement_id": assigned["id"], "crew_member_id": member.id},
    )

    resp = _bulk(client, job.id, [{"id": keep["id"], "crew_role_id": role.id, "quantity": 5}])

    assert resp.status_code == 409, resp.text
    # Nothing is applied when the save is refused.
    rows = {r["id"]: r for r in client.get(f"/api/v1/crew/jobs/{job.id}/crew-requirements").json()}
    assert set(rows) == {keep["id"], assigned["id"]}
    assert rows[keep["id"]]["quantity"] == 1


def test_bulk_rejects_ids_from_another_job(client, db_session):
    role, job, other_job, _ = _setup(db_session, "J-BULK-FOREIGN")
    foreign = _create_req(client, other_job.id, role.id)

    resp = _bulk(client, job.id, [{"id": foreign["id"], "crew_role_id": role.id}])

    assert resp.status_code == 404, resp.text


def test_bulk_new_rows_seed_role_default_rate(client, db_session):
    role, job, _, _ = _setup(db_session, "J-BULK-RATE")

    resp = _bulk(client, job.id, [{"crew_role_id": role.id}])

    assert resp.status_code == 200, resp.text
    assert float(resp.json()[0]["hourly_rate"]) == 700.0
