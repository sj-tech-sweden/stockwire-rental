"""Packing sessions, scan idempotency and paired displays."""
import re
from datetime import date

import pytest

from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import Job, JobRequirement


@pytest.fixture()
def valkey(valkey_fake):
    return valkey_fake


def _seed_job(db, qty=2, device_count=3):
    product = Product(sku="PK-CAB", name="Cable", product_type="equipment")
    db.add(product)
    db.flush()
    job = Job(job_code="PK-JOB", start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), status="confirmed")
    db.add(job)
    db.flush()
    db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=qty, quantity_picked=0, source="manual"))
    for index in range(device_count):
        db.add(Device(product_id=product.id, asset_tag=f"PK-{index}", status="available"))
    db.commit()
    return job


def _open(client, job_id):
    response = client.post(f"/api/v1/warehouse/packing/jobs/{job_id}/session")
    assert response.status_code == 200, response.text
    return response.json()


def _scan(client, session_id, scan_id, code, client_id="phone-a"):
    return client.post(
        f"/api/v1/warehouse/packing/sessions/{session_id}/scans",
        json={"scan_id": scan_id, "scan_code": code, "client_id": client_id},
    )


def test_open_session_is_reused_for_the_same_job(client, db_session, valkey):
    job = _seed_job(db_session)
    first = _open(client, job.id)
    second = _open(client, job.id)
    assert first["session"]["id"] == second["session"]["id"]
    assert first["session"]["status"] == "active"
    assert first["units_needed"] == 2
    assert first["units_packed"] == 0


def test_scan_packs_a_device_and_updates_remaining_quantities(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    response = _scan(client, session_id, "scan-0001-aaaa", "PK-0")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"] == "packed"
    assert body["duplicate"] is False
    assert body["snapshot"]["units_packed"] == 1
    assert body["snapshot"]["lines"][0]["remaining"] == 1
    assert body["snapshot"]["session"]["version"] == 1


def test_packing_scans_tell_other_clients_the_job_progress_changed(client, db_session, valkey, monkeypatch):
    # The scan page reads packed counts from the jobs store, which only refreshes on jobs.* events.
    from app.domain.inventory import router as inventory_router

    events = []
    monkeypatch.setattr(inventory_router, "emit_realtime_event", lambda topic, payload=None, rooms=None: events.append((topic, payload)))
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    assert _scan(client, session_id, "scan-evt-0001", "PK-0").json()["result"] == "packed"
    assert _scan(client, session_id, "scan-evt-0002", "PK-1").json()["result"] == "packed"

    job_events = [payload for topic, payload in events if topic == "jobs.updated"]
    scan_out = {"entity": "job_requirement", "action": "scan_out", "id": job.id}
    # The first scan out also starts the job (confirmed -> in progress).
    assert job_events == [scan_out, {"entity": "job", "action": "update", "id": job.id}, scan_out]
    db_session.expire_all()
    requirement = db_session.query(JobRequirement).filter_by(job_id=job.id).one()
    assert requirement.quantity_picked == 2


def test_job_scan_in_emits_jobs_updated(client, db_session, monkeypatch):
    from app.domain.inventory import router as inventory_router

    events = []
    monkeypatch.setattr(inventory_router, "emit_realtime_event", lambda topic, payload=None, rooms=None: events.append((topic, payload)))
    job = _seed_job(db_session)
    out = client.post("/api/v1/inventory/scan/process", json={"scan_code": "PK-0", "action": "job_out", "job_code": job.job_code})
    assert out.status_code == 200 and out.json()["success"], out.text
    back = client.post("/api/v1/inventory/scan/process", json={"scan_code": "PK-0", "action": "job_in", "job_code": job.job_code})
    assert back.status_code == 200 and back.json()["success"], back.text

    actions = [payload["action"] for topic, payload in events if topic == "jobs.updated"]
    assert actions == ["scan_out", "update", "scan_in"]  # update: the job started


def test_same_scan_id_is_an_idempotent_no_op(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    first = _scan(client, session_id, "scan-dup-0001", "PK-0").json()
    again = _scan(client, session_id, "scan-dup-0001", "PK-0").json()

    assert again["duplicate"] is True
    assert again["result"] == first["result"]
    assert again["snapshot"]["units_packed"] == 1


def test_already_packed_device_from_a_second_scan_is_a_warning_not_an_error(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    _scan(client, session_id, "scan-first-0001", "PK-0")
    response = _scan(client, session_id, "scan-second-01", "PK-0")

    assert response.status_code == 200
    body = response.json()
    assert body["result"] == "already_packed"
    assert "already_packed" in body["warnings"]
    assert body["snapshot"]["units_packed"] == 1


def test_different_devices_from_different_clients_both_pack(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    _scan(client, session_id, "scan-phone-a1", "PK-0", client_id="phone-a")
    response = _scan(client, session_id, "scan-tablet-b1", "PK-1", client_id="tablet-b")

    snapshot = response.json()["snapshot"]
    assert snapshot["units_packed"] == 2
    assert snapshot["lines_complete"] == 1


def test_over_packing_is_accepted_with_a_warning(client, db_session, valkey):
    job = _seed_job(db_session, qty=1, device_count=2)
    session_id = _open(client, job.id)["session"]["id"]

    _scan(client, session_id, "scan-over-0001", "PK-0")
    response = _scan(client, session_id, "scan-over-0002", "PK-1")

    body = response.json()
    assert body["result"] == "packed"
    assert "over_pack" in body["warnings"]
    assert body["snapshot"]["lines"][0]["over"] == 1
    assert body["snapshot"]["lines"][0]["remaining"] == 0


def test_unknown_code_is_rejected_without_breaking_the_queue(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    response = _scan(client, session_id, "scan-unknown-1", "NOPE-999")
    assert response.status_code == 200
    assert response.json()["result"] == "rejected"
    assert response.json()["message_code"] == "device_not_found"


def test_closed_session_refuses_new_scans(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    closed = client.post(f"/api/v1/warehouse/packing/sessions/{session_id}/close")
    assert closed.json()["session"]["status"] == "closed"

    response = _scan(client, session_id, "scan-closed-01", "PK-0")
    assert response.status_code == 409
    assert response.json()["detail"] == "Packing session is closed"
    assert response.json()["message_code"] == "packing_session_closed"


def test_presence_lists_clients_that_recently_checked_in(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]

    client.post(f"/api/v1/warehouse/packing/sessions/{session_id}/presence", json={"client_id": "phone-a"})
    response = client.post(f"/api/v1/warehouse/packing/sessions/{session_id}/presence", json={"client_id": "tv-1"})
    assert response.json() == ["phone-a", "tv-1"]


def test_scan_in_flight_elsewhere_returns_conflict_until_it_settles(client, db_session, valkey):
    job = _seed_job(db_session)
    session_id = _open(client, job.id)["session"]["id"]
    valkey.set("packing:scan:scan-busy-0001", "1", nx=True)

    response = _scan(client, session_id, "scan-busy-0001", "PK-0")
    assert response.status_code == 409


def test_active_sessions_list_only_open_sessions(client, db_session, valkey):
    job = _seed_job(db_session)
    _open(client, job.id)
    listed = client.get("/api/v1/warehouse/packing/active")
    assert listed.status_code == 200
    assert [item["job_code"] for item in listed.json()] == ["PK-JOB"]


def test_display_pairing_claim_and_revoke(client, db_session, valkey):
    job = _seed_job(db_session)

    created = client.post("/api/v1/displays/pairings")
    assert created.status_code == 200, created.text
    pairing = created.json()
    assert re.fullmatch(r"\d{6}", pairing["code"])

    waiting = client.get(f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]})
    assert waiting.json()["status"] == "open"

    claimed = client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": "Lager TV"})
    assert claimed.status_code == 201, claimed.text
    display_id = claimed.json()["id"]

    # The display collects its token once; a second poll finds nothing.
    token_response = client.get(
        f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
    ).json()
    assert token_response["status"] == "claimed"
    token = token_response["token"]
    assert token.startswith("dsp_")
    assert client.get(
        f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
    ).json()["status"] == "expired"

    # A code cannot be claimed twice.
    assert client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": "Again"}).status_code == 404

    state = client.get("/api/v1/displays/me", headers={"X-Display-Token": token})
    assert state.status_code == 200, state.text
    assert state.json()["display"]["mode"] == "general"

    updated = client.put(
        f"/api/v1/displays/{display_id}",
        json={"mode": "packing", "job_id": job.id, "options": {"high_contrast": True}},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["options"]["high_contrast"] is True
    assert updated.json()["job_id"] == job.id

    # No packing session yet, so the display has nothing to show.
    assert client.get("/api/v1/displays/me/packing", headers={"X-Display-Token": token}).json() is None

    dashboard = client.get("/api/v1/displays/me/dashboard", headers={"X-Display-Token": token})
    assert dashboard.status_code == 200, dashboard.text
    assert "packing_today" in dashboard.json()

    assert client.delete(f"/api/v1/displays/{display_id}").status_code == 204
    assert client.get("/api/v1/displays/me", headers={"X-Display-Token": token}).status_code == 401


def test_display_packing_view_follows_an_open_session(client, db_session, valkey):
    job = _seed_job(db_session)
    pairing = client.post("/api/v1/displays/pairings").json()
    client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": "Pack TV"})
    token = client.get(
        f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
    ).json()["token"]
    display_id = client.get("/api/v1/displays", headers={}).json()[0]["id"]
    client.put(f"/api/v1/displays/{display_id}", json={"mode": "packing", "job_id": job.id})

    session_id = _open(client, job.id)["session"]["id"]
    _scan(client, session_id, "scan-tv-00001", "PK-0")

    packing = client.get("/api/v1/displays/me/packing", headers={"X-Display-Token": token}).json()
    assert packing["session"]["id"] == session_id
    assert packing["units_packed"] == 1


def test_display_pairing_needs_valkey(client, monkeypatch):
    monkeypatch.setattr("app.domain.warehouse.displays.get_valkey", lambda: None)
    response = client.post("/api/v1/displays/pairings")
    assert response.status_code == 503
