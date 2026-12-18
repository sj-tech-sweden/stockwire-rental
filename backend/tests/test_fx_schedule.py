"""The daily FX refresh runs as a job of the shared integration scheduler."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.integrations import auto_sync
from app.domain.purchasing import fx_sync
from app.domain.settings.models import AppSetting


def _set_rates(db, written_ago: timedelta | None):
    db.query(AppSetting).filter_by(key=fx_sync.FX_RATES_KEY).delete()
    if written_ago is not None:
        written = datetime.now(UTC) - written_ago
        db.add(
            AppSetting(
                key=fx_sync.FX_RATES_KEY,
                value_json=json.dumps({"base": "SEK", "rates": {"EUR": 11.0}}),
                updated_at=written,
            )
        )
    db.commit()


def test_the_rates_are_due_when_never_written_or_a_day_old(db_session):
    _set_rates(db_session, None)
    assert fx_sync.fx_refresh_due(db_session) is True
    _set_rates(db_session, timedelta(hours=2))
    assert fx_sync.fx_refresh_due(db_session) is False
    _set_rates(db_session, timedelta(hours=25))
    assert fx_sync.fx_refresh_due(db_session) is True


def test_the_job_refreshes_only_when_due_and_fails_loudly_when_the_provider_does_not_answer(db_session, monkeypatch):
    calls = []
    monkeypatch.setattr(fx_sync, "refresh_fx_rates", lambda db=None: calls.append("refresh") or {"base": "SEK", "rates": {}})

    _set_rates(db_session, timedelta(hours=1))
    fx_sync.run_fx_refresh_if_due()
    assert calls == []

    _set_rates(db_session, timedelta(hours=30))
    fx_sync.run_fx_refresh_if_due()
    assert calls == ["refresh"]

    monkeypatch.setattr(fx_sync, "refresh_fx_rates", lambda db=None: None)
    with pytest.raises(RuntimeError):  # the job runner backs off on this
        fx_sync.run_fx_refresh_if_due()


def test_fx_auto_sync_can_be_switched_off(db_session, monkeypatch):
    _set_rates(db_session, timedelta(hours=30))
    monkeypatch.setenv("FX_AUTO_SYNC", "false")
    monkeypatch.setattr(fx_sync, "refresh_fx_rates", lambda db=None: pytest.fail("must not refresh"))

    fx_sync.run_fx_refresh_if_due()


def test_the_fx_job_is_on_the_shared_scheduler(monkeypatch):
    names = []
    monkeypatch.setattr(auto_sync, "run_job", lambda name, job: names.append(name))
    monkeypatch.setattr(auto_sync._stop_event, "wait", lambda timeout=None: auto_sync._stop_event.set() or True)
    auto_sync._stop_event.clear()

    auto_sync._scheduler_loop()

    assert "fx-rates" in names
    auto_sync._stop_event.clear()
