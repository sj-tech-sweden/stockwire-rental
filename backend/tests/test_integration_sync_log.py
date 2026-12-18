"""One sync log for all integrations: writes, reads and the Twenty status endpoint."""

from datetime import UTC, datetime, timedelta

from app.domain.integrations import sync_log
from app.domain.integrations.models import IntegrationSyncLog, TwentyConfig
from app.domain.integrations.sync_engine import _log_sync


def _add(db, system, status, minutes_ago=0, **extra):
    row = sync_log.record(
        db,
        system,
        direction=extra.pop("direction", "outbound"),
        entity_type=extra.pop("entity_type", "company"),
        operation=extra.pop("operation", "update"),
        status=status,
        **extra,
    )
    db.flush()
    row.created_at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    db.commit()
    return row


def test_recent_and_counts_are_per_system(db_session):
    _add(db_session, "twenty", "success", minutes_ago=5)
    _add(db_session, "twenty", "failed", minutes_ago=2)
    _add(db_session, "productionplanner", "success", minutes_ago=1)

    assert [row.system for row in sync_log.recent(db_session, "twenty")] == ["twenty", "twenty"]
    assert sync_log.count(db_session, "twenty", sync_log.SUCCESS) >= 1
    assert sync_log.count(db_session, "twenty", sync_log.FAILED) >= 1


def test_last_success_ignores_other_systems_and_failures(db_session):
    # Newer rows than the one we want, but of the wrong kind: a failure and another system.
    # Negative minutes put them in the future, so they beat anything other tests left behind.
    _add(db_session, "twenty", "success", minutes_ago=0, external_id="tw-new")
    _add(db_session, "twenty", "failed", minutes_ago=-5, external_id="tw-failed")
    _add(db_session, "eventory", "success", minutes_ago=-10, external_id="ev-other")

    last = sync_log.last_success(db_session, "twenty")

    assert last is not None
    assert last.external_id == "tw-new"


def test_the_twenty_writer_logs_to_the_shared_table(db_session):
    _log_sync(db_session, "outbound", "company", 7, "tw-co-7", "update", "success")
    db_session.commit()

    row = db_session.query(IntegrationSyncLog).filter_by(system="twenty", entity_id=7).one()
    assert row.system == "twenty"
    assert row.external_id == "tw-co-7"
    assert row.status == "success"


def test_status_endpoint_returns_recent_entries_with_external_id(client, db_session):
    db_session.add(TwentyConfig(api_key="key", base_url="https://twenty.example", is_active=True, sync_interval_minutes=0))
    _add(db_session, "twenty", "success", minutes_ago=3, entity_id=11, external_id="tw-status-11")
    db_session.commit()

    response = client.get("/api/v1/integrations/twenty/status")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["is_configured"] is True
    assert body["total_synced"] >= 1
    entry = next(item for item in body["recent_logs"] if item["external_id"] == "tw-status-11")
    assert entry["system"] == "twenty"
    assert "twenty_id" not in entry
