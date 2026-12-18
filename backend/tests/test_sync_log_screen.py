"""The sync log of every integration in one place: vendor catalog and FX runs are logged, and one
endpoint reads them all."""

import uuid

import pytest

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.integrations import sync_log
from app.domain.integrations.models import IntegrationSyncLog
from app.domain.purchasing import fx_sync
from app.main import app


def _rows(db, system):
    db.expire_all()
    return db.query(IntegrationSyncLog).filter_by(system=system).order_by(IntegrationSyncLog.id).all()


def test_an_fx_refresh_is_logged_when_it_works_and_when_the_provider_does_not_answer(db_session, monkeypatch):
    before = len(_rows(db_session, "fx"))
    monkeypatch.setattr(fx_sync, "fetch_fx_rates", lambda base="EUR": {"base": base, "rates": {"EUR": 11.0, "USD": 10.0}})
    assert fx_sync.refresh_fx_rates(db_session) is not None

    monkeypatch.setattr(fx_sync, "fetch_fx_rates", lambda base="EUR": None)
    assert fx_sync.refresh_fx_rates(db_session) is None

    ok, failed = _rows(db_session, "fx")[before:]
    assert (ok.status, ok.entity_type, ok.direction) == ("success", "rates", "inbound")
    assert "currencies" in ok.payload
    assert failed.status == "failed" and "provider" in failed.error_message


def test_a_vendor_catalog_run_is_logged_with_its_counts(client, db_session):
    from app.domain.inventory.vendor_router import _update_source_synced_at, _write_sources

    token = uuid.uuid4().hex[:6]
    _write_sources(db_session, [{"id": f"src-{token}", "name": "Thomann", "plugin_id": "thomann"}])
    _update_source_synced_at(db_session, f"src-{token}", records={"created": 3, "updated": 2})
    _update_source_synced_at(db_session, "no-such-source", records={"created": 1})  # unknown: not logged

    rows = [r for r in _rows(db_session, "vendor_catalog") if r.external_id == f"src-{token}"]
    assert len(rows) == 1 and rows[0].status == "success"
    assert '"created": 3' in rows[0].payload and "Thomann" in rows[0].payload
    assert not [r for r in _rows(db_session, "vendor_catalog") if r.external_id == "no-such-source"]


def test_a_failed_vendor_run_is_logged_by_the_scheduler(db_session):
    from app.domain.integrations import auto_sync

    token = uuid.uuid4().hex[:6]
    auto_sync._notify_vendor_sync_failure(db_session, {"id": f"src-{token}", "name": "Catalog"}, RuntimeError("boom"))

    row = _rows(db_session, "vendor_catalog")[-1]
    assert (row.status, row.external_id, row.error_message) == ("failed", f"src-{token}", "boom")


def test_the_endpoint_lists_every_system_newest_first_and_filters(client, db_session):
    for system, status in (("twenty", "success"), ("eventory", "failed"), ("fx", "success"), ("twenty", "failed")):
        sync_log.record(
            db_session, system, direction="inbound", entity_type="x", operation="update", status=status,
            error_message="bad" if status == "failed" else None,
        )
    db_session.commit()

    body = client.get("/api/v1/integrations/sync-log").json()
    assert body["total"] == 4
    assert [(r["system"], r["status"]) for r in body["items"]] == [
        ("twenty", "failed"), ("fx", "success"), ("eventory", "failed"), ("twenty", "success"),
    ]

    twenty = client.get("/api/v1/integrations/sync-log", params={"system": "twenty"}).json()
    assert twenty["total"] == 2
    failed = client.get("/api/v1/integrations/sync-log", params={"status": "failed", "limit": 1}).json()
    assert failed["total"] == 2 and len(failed["items"]) == 1 and failed["has_more"] is True
    assert client.get("/api/v1/integrations/sync-log", params={"status": "nonsense"}).status_code == 422


def test_the_summary_counts_runs_per_system(client, db_session):
    for system, status in (("twenty", "success"), ("twenty", "success"), ("twenty", "failed"), ("fx", "success")):
        sync_log.record(db_session, system, direction="inbound", entity_type="x", operation="update", status=status)
    db_session.commit()

    summary = {item["system"]: item for item in client.get("/api/v1/integrations/sync-log/systems").json()}

    assert (summary["twenty"]["success"], summary["twenty"]["failed"]) == (2, 1)
    assert summary["twenty"]["last_success_at"] and summary["twenty"]["last_failure_at"]
    assert (summary["fx"]["success"], summary["fx"]["failed"], summary["fx"]["last_failure_at"]) == (1, 0, None)


@pytest.mark.parametrize("role", ["viewer", "manager"])
def test_only_an_admin_can_read_the_log(client, role):
    user = User(id=991, email=f"{role}@example.com", password_hash="x", full_name=role, role=role,
                is_active=True, is_admin=False, auth_source="local")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides.pop(require_admin, None)

    assert client.get("/api/v1/integrations/sync-log").status_code in (401, 403)


def test_old_catalog_and_rate_runs_are_pruned_but_other_systems_are_kept(db_session):
    from datetime import UTC, datetime, timedelta

    old = datetime.now(UTC) - timedelta(days=sync_log.RUN_LOG_KEEP_DAYS + 5)
    for system in ("fx", "twenty"):
        db_session.add(
            IntegrationSyncLog(system=system, direction="inbound", entity_type="old", operation="update", status="success", created_at=old)
        )
    db_session.commit()

    sync_log.record_run("fx", "rates", ok=True)

    assert not [r for r in _rows(db_session, "fx") if r.entity_type == "old"]
    assert [r for r in _rows(db_session, "twenty") if r.entity_type == "old"]


def test_a_manual_vendor_import_that_fails_after_syncing_is_logged_once_as_a_success(client, db_session, monkeypatch):
    from app.domain.inventory import vendor_router

    token = uuid.uuid4().hex[:6]
    source_id = f"src-{token}"
    source = {"id": source_id, "name": "Catalog", "plugin_id": "p", "vendor_id": None}
    vendor_router._write_sources(db_session, [source])

    class Plugin:
        def run(self):
            return []

    monkeypatch.setattr(vendor_router, "get_plugin", lambda *args, **kwargs: Plugin())
    monkeypatch.setattr(vendor_router, "upsert_vendor_products", lambda *args, **kwargs: {"created": 0, "updated": 0})

    def boom(*args, **kwargs):
        raise RuntimeError("realtime down")

    monkeypatch.setattr(vendor_router, "emit_realtime_event", boom)
    vendor_router.IMPORT_JOBS[f"job-{token}"] = {}
    vendor_router._run_vendor_import_job(f"job-{token}", source_id, source)

    rows = [r for r in _rows(db_session, "vendor_catalog") if r.external_id == source_id]
    assert [r.status for r in rows] == ["success"]
