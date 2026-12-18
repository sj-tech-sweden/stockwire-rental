"""The periodic-job runner: one worker at a time, backoff after failures, and the lock."""

import pytest

from app.domain.integrations import job_runner
from app.domain.integrations.job_runner import (
    BACKOFF_BASE_SECONDS,
    BACKOFF_MAX_SECONDS,
    backoff_seconds,
    job_lock,
    run_job,
)


@pytest.fixture()
def coordinated(valkey_fake):
    job_runner.reset_for_tests()
    yield valkey_fake
    job_runner.reset_for_tests()


def _boom():
    raise RuntimeError("provider down")


def test_a_job_runs_and_reports_ran(coordinated):
    calls: list[int] = []
    outcome = run_job("sync-a", lambda: calls.append(1))
    assert outcome == "ran"
    assert calls == [1]


def test_a_second_worker_is_skipped_while_the_job_is_running(coordinated):
    seen: list[str] = []

    def job():
        # Another worker (or a re-entrant call) tries the same job while it runs.
        seen.append(run_job("sync-b", lambda: None))

    outcome = run_job("sync-b", job)
    assert outcome == "ran"
    assert seen == ["skipped-locked"]
    again = run_job("sync-b", lambda: None)
    assert again == "ran"


def test_the_lock_is_released_even_when_the_job_fails(coordinated):
    outcome = run_job("sync-c", _boom, now=1000.0)
    assert outcome == "failed"
    assert coordinated.get("job-lock:sync-c") is None


def test_backoff_doubles_and_is_capped():
    assert backoff_seconds(1) == BACKOFF_BASE_SECONDS
    assert backoff_seconds(2) == BACKOFF_BASE_SECONDS * 2
    assert backoff_seconds(3) == BACKOFF_BASE_SECONDS * 4
    assert backoff_seconds(50) == BACKOFF_MAX_SECONDS


def test_a_failing_job_waits_before_its_next_try(coordinated):
    first = run_job("sync-d", _boom, now=1000.0)
    assert first == "failed"
    # Still inside the first backoff window: not tried again.
    early = run_job("sync-d", lambda: None, now=1000.0 + BACKOFF_BASE_SECONDS - 1)
    assert early == "skipped-backoff"
    # After the window it runs again.
    later = run_job("sync-d", lambda: None, now=1000.0 + BACKOFF_BASE_SECONDS + 1)
    assert later == "ran"


def test_success_resets_the_backoff(coordinated):
    run_job("sync-e", _boom, now=1000.0)
    second = run_job("sync-e", _boom, now=2000.0)  # second failure, longer wait
    assert second == "failed"
    recovered = run_job("sync-e", lambda: None, now=2000.0 + BACKOFF_MAX_SECONDS + 1)
    assert recovered == "ran"
    # After a success the next failure starts from the base wait again.
    fails_again = run_job("sync-e", _boom, now=10_000.0)
    assert fails_again == "failed"
    short_wait = run_job("sync-e", lambda: None, now=10_000.0 + BACKOFF_BASE_SECONDS + 1)
    assert short_wait == "ran"


def test_failure_state_is_shared_through_valkey(coordinated):
    run_job("sync-f", _boom, now=1000.0)
    # A second worker (same Valkey, fresh process state) sees the same backoff.
    job_runner._local_state.clear()
    outcome = run_job("sync-f", lambda: None, now=1001.0)
    assert outcome == "skipped-backoff"


def test_a_corrupt_backoff_value_is_ignored(coordinated):
    coordinated.set("job-state:sync-h", "not json")
    outcome = run_job("sync-h", lambda: None, now=1000.0)
    assert outcome == "ran"


def test_without_valkey_the_lock_still_holds_within_the_process(monkeypatch):
    monkeypatch.setattr(job_runner, "get_valkey", lambda: None)
    job_runner.reset_for_tests()
    seen: list[str] = []
    run_job("sync-g", lambda: seen.append(run_job("sync-g", lambda: None)))
    assert seen == ["skipped-locked"]
    job_runner.reset_for_tests()


def test_releasing_a_local_lock_frees_it_even_when_valkey_is_back(monkeypatch, valkey_fake):
    # Claimed while Valkey was down, released after it came back.
    monkeypatch.setattr(job_runner, "get_valkey", lambda: None)
    job_runner.reset_for_tests()
    with job_lock("sync-i") as first:
        assert first is True
        monkeypatch.setattr(job_runner, "get_valkey", lambda: valkey_fake)
    with job_lock("sync-i") as second:
        assert second is True
    job_runner.reset_for_tests()


def test_a_held_lock_is_reported_to_a_manual_run(coordinated):
    with job_lock("twenty-sync") as holder:
        assert holder is True
        with job_lock("twenty-sync") as manual:
            assert manual is False


def test_renewal_extends_a_lock_we_still_own(coordinated):
    with job_lock("sync-j") as claimed:
        assert claimed is True
        job_runner._renew("sync-j", coordinated.get("job-lock:sync-j"))
        assert coordinated.get("job-lock:sync-j") is not None


def test_a_manual_twenty_sync_is_refused_while_a_scheduled_one_runs(coordinated):
    import asyncio

    from app.domain.integrations import router as integrations_router
    from app.domain.integrations.schemas import TwentySyncTrigger

    job_id = "manual-test-job"
    integrations_router.INTEGRATION_JOBS[job_id] = {"job_id": job_id, "status": "pending"}
    try:
        with job_lock("twenty-sync") as scheduled:
            assert scheduled is True
            asyncio.run(integrations_router._run_sync_job(job_id, TwentySyncTrigger()))
        assert integrations_router.INTEGRATION_JOBS[job_id]["status"] == "failed"
        assert "already running" in integrations_router.INTEGRATION_JOBS[job_id]["error"]
    finally:
        integrations_router.INTEGRATION_JOBS.pop(job_id, None)
