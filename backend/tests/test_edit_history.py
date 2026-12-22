"""Tests for persisted edit history, coalescing and undo/redo."""
import json

from app.domain.history.models import EntityEditHistory
from app.domain.inventory.models import Product
from app.domain.jobs.models import Job, JobRequirement


def _meta(**kwargs):
    return {"X-Auto-Save-Meta": json.dumps(kwargs)}


def _create_job(db_session, code="HIST-1"):
    job = Job(job_code=code, description="original", status="draft")
    db_session.add(job)
    db_session.commit()
    return job


def test_update_records_history_and_state(client, db_session):
    job = _create_job(db_session)

    resp = client.put(
        f"/api/v1/jobs/{job.id}",
        json={"status": "confirmed", "notes": "hello"},
        headers=_meta(clientEditId="edit-1", coalesceKey=None, summary="Changed status and notes"),
    )
    assert resp.status_code == 200, resp.text

    rows = db_session.query(EntityEditHistory).filter_by(entity_type="job", entity_id=job.id).all()
    assert len(rows) == 1
    assert rows[0].summary == "Changed status and notes"
    assert rows[0].changes_json["status"] == {"before": "draft", "after": "confirmed"}
    assert rows[0].actor_name == "Test Admin"

    state = client.get(
        "/api/v1/history/state", params={"entity_type": "job", "entity_id": job.id}
    )
    assert state.status_code == 200
    assert state.json()["revision"] == 1

    entries = client.get(
        "/api/v1/history/entries", params={"entity_type": "job", "entity_id": job.id}
    )
    assert entries.status_code == 200
    assert len(entries.json()) == 1
    assert entries.json()[0]["can_undo"] is True


def test_rapid_edits_coalesce(client, db_session):
    job = _create_job(db_session, "HIST-COALESCE")
    first = client.put(
        f"/api/v1/jobs/{job.id}", json={"notes": "dra"}, headers=_meta(clientEditId="edit-2a", coalesceKey="job:notes")
    )
    second = client.put(
        f"/api/v1/jobs/{job.id}", json={"notes": "drafting"}, headers=_meta(clientEditId="edit-2b", coalesceKey="job:notes")
    )
    assert first.status_code == second.status_code == 200

    rows = db_session.query(EntityEditHistory).filter_by(entity_type="job", entity_id=job.id).all()
    assert len(rows) == 1
    assert rows[0].changes_json["notes"]["before"] in (None, "dra")
    assert rows[0].changes_json["notes"]["after"] == "drafting"


def test_client_edit_id_is_idempotent(client, db_session):
    job = _create_job(db_session, "HIST-IDEMPOTENT")
    headers = _meta(clientEditId="edit-once")
    client.put(f"/api/v1/jobs/{job.id}", json={"notes": "one"}, headers=headers)
    client.put(f"/api/v1/jobs/{job.id}", json={"notes": "two"}, headers=headers)
    rows = db_session.query(EntityEditHistory).filter_by(entity_type="job", entity_id=job.id).all()
    assert len(rows) == 1
    assert rows[0].changes_json["notes"]["after"] == "one"


def test_undo_and_redo_go_through_the_update_endpoint(client, db_session):
    job = _create_job(db_session, "HIST-UNDO")
    client.put(
        f"/api/v1/jobs/{job.id}",
        json={"status": "confirmed"},
        headers=_meta(clientEditId="edit-undo"),
    )
    entry = db_session.query(EntityEditHistory).filter_by(entity_type="job", entity_id=job.id).one()
    entry_id = entry.id

    undo = client.post(
        f"/api/v1/history/entries/{entry_id}/undo",
        json={"expected_revision": 1},
    )
    assert undo.status_code == 200, undo.text
    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "draft"

    redo = client.post(
        f"/api/v1/history/entries/{entry_id}/redo",
        json={"expected_revision": undo.json()["revision"]},
    )
    assert redo.status_code == 200, redo.text
    db_session.expire_all()
    assert db_session.get(Job, job.id).status == "confirmed"


def test_undo_rejects_stale_revision(client, db_session):
    job = _create_job(db_session, "HIST-STALE")
    client.put(f"/api/v1/jobs/{job.id}", json={"notes": "first"}, headers=_meta())
    entry = db_session.query(EntityEditHistory).filter_by(entity_type="job", entity_id=job.id).one()

    resp = client.post(
        f"/api/v1/history/entries/{entry.id}/undo", json={"expected_revision": 99}
    )
    assert resp.status_code == 409
    assert resp.json()["detail"]["current_revision"] == 1
    db_session.expire_all()
    assert db_session.get(Job, job.id).notes == "first"


def test_undo_redo_of_requirement_line_create_and_delete(client, db_session):
    job = _create_job(db_session, "HIST-LINE")
    product = Product(sku="HIST-LINE", name="Speaker")
    db_session.add(product)
    db_session.commit()
    created = client.post(
        "/api/v1/jobs/requirements",
        json={"job_id": job.id, "product_id": product.id, "quantity_required": 2},
        headers=_meta(clientEditId="line-create", action="create"),
    )
    assert created.status_code == 200, created.text
    line_id = created.json()["id"]

    entry = db_session.query(EntityEditHistory).filter_by(
        entity_type="job_requirement", entity_id=line_id
    ).one()
    undone = client.post(f"/api/v1/history/entries/{entry.id}/undo", json={})
    assert undone.status_code == 200, undone.text
    db_session.expire_all()
    assert db_session.get(JobRequirement, line_id) is None

    redone = client.post(f"/api/v1/history/entries/{entry.id}/redo", json={})
    assert redone.status_code == 200, redone.text
    db_session.expire_all()
    assert db_session.get(JobRequirement, line_id) is not None

    deleted = client.delete(
        f"/api/v1/jobs/requirements/{line_id}",
        headers=_meta(clientEditId="line-delete", action="delete"),
    )
    assert deleted.status_code == 204
    delete_entry = db_session.query(EntityEditHistory).filter_by(
        entity_type="job_requirement", entity_id=line_id, client_edit_id="line-delete"
    ).one()
    restored = client.post(f"/api/v1/history/entries/{delete_entry.id}/undo", json={})
    assert restored.status_code == 200, restored.text
    db_session.expire_all()
    assert db_session.get(JobRequirement, line_id) is not None


def test_quote_settings_are_history_tracked_and_undoable(client, db_session):
    resp = client.put(
        "/api/v1/quotes/settings",
        json={"default_markup_pct": 40},
        headers=_meta(clientEditId="quote-1"),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["default_markup_pct"] == 40

    entry = db_session.query(EntityEditHistory).filter_by(
        entity_type="quote_settings", entity_id=1
    ).one()
    assert entry.changes_json["default_markup_pct"]["before"] == 30.0

    undone = client.post(f"/api/v1/history/entries/{entry.id}/undo", json={})
    assert undone.status_code == 200, undone.text
    assert client.get("/api/v1/quotes/settings").json()["default_markup_pct"] == 30.0


def test_flush_pending_applies_patches(client, db_session):
    job = _create_job(db_session, "HIST-FLUSH")
    resp = client.post(
        "/api/v1/history/flush-pending",
        json={
            "edits": [
                {
                    "entity_type": "job",
                    "entity_id": job.id,
                    "patch": {"notes": "saved on unload"},
                    "meta": {"clientEditId": "flush-1"},
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["applied"] == 1
    db_session.expire_all()
    assert db_session.get(Job, job.id).notes == "saved on unload"


def test_an_api_key_edit_is_recorded_without_a_user_id(client, db_session):
    """An API key (e.g. Stagewire's sync) acts as a stand-in user without an id that is not in ``users``.
    Its history row must carry no user id, or Postgres rejects the foreign key and the update is a
    500 (regression: Stagewire could add requirements but every quantity update failed)."""
    from types import SimpleNamespace

    from app.domain.auth.deps import _api_key_user, get_current_user
    from app.domain.auth.models import APIKey
    from app.main import app

    job = _create_job(db_session, code="HIST-KEY")
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "HIST-DI", "name": "Pro D2", "category": "audio", "daily_rate": "20.00"},
    ).json()
    req = JobRequirement(job_id=job.id, product_id=product["id"], quantity_required=1, notes="Pro D2")
    db_session.add(req)
    db_session.commit()

    key_user = _api_key_user(
        APIKey(name="stagewire-2", scope="full"), SimpleNamespace(url=SimpleNamespace(path="/api/v1/jobs"))
    )
    assert key_user.id is None
    previous = app.dependency_overrides[get_current_user]
    app.dependency_overrides[get_current_user] = lambda: key_user
    try:
        for quantity in (2, 3):
            resp = client.put(
                f"/api/v1/jobs/requirements/{req.id}",
                json={"quantity_required": quantity, "notes": "Ch 1, Ch 2", "label": "Pro D2"},
                headers=_meta(coalesceKey="sync"),
            )
            assert resp.status_code == 200, resp.text
    finally:
        app.dependency_overrides[get_current_user] = previous

    rows = db_session.query(EntityEditHistory).filter_by(entity_type="job_requirement", entity_id=req.id).all()
    # one row: the second edit coalesced into it by the key's name, as a user's would by id
    assert len(rows) == 1
    assert rows[0].actor_user_id is None
    assert rows[0].actor_name == "stagewire-2"
    assert rows[0].source == "external"
    assert rows[0].changes_json["quantity_required"] == {"before": 1, "after": 3}
