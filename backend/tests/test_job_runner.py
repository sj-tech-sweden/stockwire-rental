"""The periodic-job runner: one worker at a time, and backoff after failures."""

import pytest

from app.domain.integrations import job_runner
from app.domain.integrations.job_runner import (
    BACKOFF_BASE_SECONDS,
    BACKOFF_MAX_SECONDS,
    backoff_seconds,
    run_job,
)


@pytest.fixture()
def coordinated(valkey_fake):
    job_runner.reset_for_tests()
    yield valkey_fake
    job_runner.reset_for_tests()


def test_a_job_runs_and_reports_ran(coordinated):
    calls: list[int] = []
    assert run_job("sync-a", lambda: calls.append(1)) == "ran"
    assert calls == [1]


def test_a_second_worker_is_skipped_while_the_job_is_running(coordinated):
    seen: list[str] = []

    def job():
        # Another worker (or a re-entrant call) tries the same job while it runs.
        seen.append(run_job("sync-b", lambda: None))

    assert run_job("sync-b", job) == "ran"
    assert seen == ["skipped-locked"]
    # The lock is released afterwards, so the next run goes ahead.
    assert run_job("sync-b", lambda: None) == "ran"


def test_the_lock_is_released_even_when_the_job_fails(coordinated):
    def boom():
        raise RuntimeError("provider down")

    assert run_job("sync-c", boom, now=1000.0) == "failed"
    assert coordinated.get("job-lock:sync-c") is None


def test_backoff_doubles_and_is_capped():
    assert backoff_seconds(1) == BACKOFF_BASE_SECONDS
    assert backoff_seconds(2) == BACKOFF_BASE_SECONDS * 2
    assert backoff_seconds(3) == BACKOFF_BASE_SECONDS * 4
    assert backoff_seconds(50) == BACKOFF_MAX_SECONDS


def test_a_failing_job_waits_before_its_next_try(coordinated):
    def boom():
        raise RuntimeError("provider down")

    assert run_job("sync-d", boom, now=1000.0) == "failed"
    # Still inside the first backoff window: not tried again.
    assert run_job("sync-d", lambda: None, now=1000.0 + BACKOFF_BASE_SECONDS - 1) == "skipped-backoff"
    # After the window it runs again.
    assert run_job("sync-d", lambda: None, now=1000.0 + BACKOFF_BASE_SECONDS + 1) == "ran"


def test_success_resets_the_backoff(coordinated):
    def boom():
        raise RuntimeError("provider down")

    run_job("sync-e", boom, now=1000.0)
    run_job("sync-e", boom, now=2000.0)  # second failure, longer wait
    assert run_job("sync-e", lambda: None, now=2000.0 + BACKOFF_MAX_SECONDS + 1) == "ran"
    # After a success the next failure starts from the base wait again.
    assert run_job("sync-e", boom, now=10_000.0) == "failed"
    assert run_job("sync-e", lambda: None, now=10_000.0 + BACKOFF_BASE_SECONDS + 1) == "ran"


def test_failure_state_is_shared_through_valkey(coordinated):
    def boom():
        raise RuntimeError("provider down")

    run_job("sync-f", boom, now=1000.0)
    # A second worker (same Valkey, fresh process state) sees the same backoff.
    job_runner._local_state.clear()
    assert run_job("sync-f", lambda: None, now=1001.0) == "skipped-backoff"


def test_without_valkey_the_lock_still_holds_within_the_process(monkeypatch):
    monkeypatch.setattr(job_runner, "get_valkey", lambda: None)
    job_runner.reset_for_tests()
    seen: list[str] = []
    run_job("sync-g", lambda: seen.append(run_job("sync-g", lambda: None)))
    assert seen == ["skipped-locked"]
    job_runner.reset_for_tests()
