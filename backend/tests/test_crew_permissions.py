"""Crew mutations require an editor (admin/manager) role (#944)."""
import pytest

from app.domain.auth.deps import get_current_user
from app.domain.auth.models import User
from app.domain.crew.models import (
    CrewCertification,
    CrewMember,
    CrewMemberCertification,
    CrewRole,
    CrewSkill,
    JobCrewRequirement,
)
from app.domain.customers.models import Person
from app.domain.history.models import EntityEditHistory
from app.domain.jobs.models import Job
from app.domain.storage.models import AssetFile
from app.main import app

EDITOR_ONLY = [
    ("post", "/api/v1/crew/roles", {"name": "X"}),
    ("put", "/api/v1/crew/roles/{role}", {"name": "X"}),
    ("delete", "/api/v1/crew/roles/{role}", None),
    ("delete", "/api/v1/crew/skills/{skill}", None),
    ("delete", "/api/v1/crew/certifications/1", None),
    ("post", "/api/v1/crew/members", {}),
    ("put", "/api/v1/crew/members/1", {}),
    ("delete", "/api/v1/crew/members/1", None),
    ("post", "/api/v1/crew/jobs/{job}/crew-requirements", {"job_id": 0, "quantity": 1}),
    ("put", "/api/v1/crew/jobs/{job}/crew-requirements/bulk", {"items": [{"quantity": 1}]}),
    ("put", "/api/v1/crew/jobs/{job}/crew-requirements/{req}", {"quantity": 2}),
    ("delete", "/api/v1/crew/jobs/{job}/crew-requirements/{req}", None),
    ("post", "/api/v1/crew/assignments", {"job_crew_requirement_id": 1, "crew_member_id": 1}),
    ("put", "/api/v1/crew/assignments/1", {}),
    ("delete", "/api/v1/crew/assignments/1", None),
    ("put", "/api/v1/crew/equipment/1/required-certifications", {"certification_ids": []}),
    ("put", "/api/v1/crew/roles/{role}/required-certifications", {"certification_ids": []}),
]


@pytest.fixture
def ids(db_session):
    role = CrewRole(name="Perm role")
    skill = CrewSkill(name="Perm skill")
    job = Job(job_code="J-PERM", status="planning")
    db_session.add_all([role, skill, job])
    db_session.commit()
    req = JobCrewRequirement(job_id=job.id, crew_role_id=role.id, quantity=1)
    db_session.add(req)
    db_session.commit()
    return {"role": role.id, "skill": skill.id, "job": job.id, "req": req.id}


@pytest.fixture
def as_viewer(client):
    viewer = User(
        id=999,
        email="viewer@example.com",
        password_hash="irrelevant",
        full_name="Test Viewer",
        role="viewer",
        is_active=True,
        is_admin=False,
        auth_source="local",
    )
    app.dependency_overrides[get_current_user] = lambda: viewer
    return client


@pytest.mark.parametrize(("method", "path", "body"), EDITOR_ONLY)
def test_viewer_cannot_mutate_crew(as_viewer, ids, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    resp = getattr(as_viewer, method)(path.format(**ids), **kwargs)
    assert resp.status_code == 403, f"{method.upper()} {path}: {resp.status_code} {resp.text}"


def test_people_change_only_their_own_skills_and_certifications(as_viewer, db_session, ids):
    viewer_row = User(id=999, email="viewer@example.com", password_hash="x", full_name="V", role="viewer")
    if db_session.get(User, 999) is None:
        db_session.add(viewer_row)
    kind = CrewCertification(name="Truck licence")
    person = Person(first_name="Other", last_name="One")
    db_session.add_all([kind, person])
    db_session.flush()
    mine, other = CrewMember(user_id=999), CrewMember(person_id=person.id)
    db_session.add_all([mine, other])
    db_session.flush()
    theirs = CrewMemberCertification(crew_member_id=other.id, certification_id=kind.id)
    db_session.add(theirs)
    db_session.flush()
    hidden = AssetFile(
        entity_type="crew_certification", entity_id=theirs.id, original_filename="licence.pdf", stored_filename="a.pdf",
        size_bytes=1, storage_backend="local", storage_key="a.pdf",
    )
    db_session.add(hidden)
    db_session.commit()

    assert as_viewer.post("/api/v1/crew/users/me/skills", json={"skill_id": ids["skill"]}).status_code == 200
    added = as_viewer.post("/api/v1/crew/users/me/certifications", json={"certification_type_id": kind.id})
    assert added.status_code == 201, added.text

    def upload(cert_id):
        return as_viewer.post(
            "/api/v1/storage/files",
            files={"file": ("proof.pdf", b"%PDF-", "application/pdf")},
            data={"entity_type": "crew_certification", "entity_id": str(cert_id), "category": "proof"},
        )

    def attach(cert_id, url):
        return as_viewer.patch(f"/api/v1/crew/users/me/certifications/{cert_id}", json={"document_url": url})

    proof = upload(added.json()["id"])
    assert proof.status_code == 201, proof.text
    assert attach(added.json()["id"], proof.json()["download_url"]).status_code == 200
    assert attach(added.json()["id"], "javascript:alert(1)").status_code == 422
    assert upload(theirs.id).status_code == 403
    listed = as_viewer.get("/api/v1/storage/files?entity_type=crew_certification").json()
    assert [row["id"] for row in listed] == [proof.json()["id"]]
    assert as_viewer.get(f"/api/v1/storage/files/{hidden.id}/download").status_code == 404
    assert attach(theirs.id, proof.json()["download_url"]).status_code == 404
    removed = as_viewer.delete(f"/api/v1/crew/users/me/certifications/{theirs.id}")
    assert removed.status_code == 404


def test_editing_a_member_keeps_what_they_entered_themselves(client, db_session):
    kinds = [CrewCertification(name=f"Kept {n}") for n in range(3)]
    person = Person(first_name="Kept", last_name="One")
    db_session.add_all([*kinds, person])
    db_session.flush()
    member = CrewMember(person_id=person.id)
    db_session.add(member)
    db_session.flush()
    for kind in kinds[:2]:
        db_session.add(
            CrewMemberCertification(
                crew_member_id=member.id, certification_id=kind.id, certificate_number="A-1", document_url="https://x.se/a"
            )
        )
    db_session.commit()

    items = [{"certification_id": kinds[0].id, "expiry_date": "2028-01-01"}, {"certification_id": kinds[2].id}]
    saved = client.put(f"/api/v1/crew/members/{member.id}", json={"certification_items": items})
    assert saved.status_code == 200, saved.text
    db_session.expire_all()
    rows = {c.certification_id: c for c in db_session.query(CrewMemberCertification).filter_by(crew_member_id=member.id)}
    assert set(rows) == {kinds[0].id, kinds[2].id}
    kept = rows[kinds[0].id]
    assert (kept.certificate_number, kept.document_url, str(kept.expiry_date)) == ("A-1", "https://x.se/a", "2028-01-01")

    # An editor may attach a document for someone else.
    patch = client.patch(f"/api/v1/crew/users/me/certifications/{kept.id}", json={"document_url": "https://x.se/b"})
    assert patch.status_code == 200, patch.text


def test_viewer_can_still_read_crew(as_viewer, ids):
    assert as_viewer.get(f"/api/v1/crew/jobs/{ids['job']}/crew-requirements").status_code == 200


def test_crew_requirement_create_and_delete_are_recorded_in_history(client, db_session, ids):
    created = client.post(
        f"/api/v1/crew/jobs/{ids['job']}/crew-requirements",
        json={"job_id": ids["job"], "custom_role_name": "Runner", "quantity": 1},
    )
    assert created.status_code == 201, created.text
    req_id = created.json()["id"]
    assert client.delete(f"/api/v1/crew/jobs/{ids['job']}/crew-requirements/{req_id}").status_code == 204

    actions = {
        row.action
        for row in db_session.query(EntityEditHistory).filter_by(entity_type="job_crew_requirement", entity_id=req_id)
    }
    assert {"create", "delete"} <= actions
