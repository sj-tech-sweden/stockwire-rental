"""Crew mutations require an editor (admin/manager) role (#944)."""
import pytest

from app.domain.auth.deps import get_current_user
from app.domain.auth.models import User
from app.domain.crew.models import CrewRole, CrewSkill, JobCrewRequirement
from app.domain.history.models import EntityEditHistory
from app.domain.jobs.models import Job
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


def test_viewer_can_still_create_skill_and_certification_types(as_viewer):
    # The profile page lets any signed-in user create these types inline.
    assert as_viewer.post("/api/v1/crew/skills", json={"name": "Viewer skill"}).status_code in (200, 201)
    assert as_viewer.post("/api/v1/crew/certifications", json={"name": "Viewer cert"}).status_code in (200, 201)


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
