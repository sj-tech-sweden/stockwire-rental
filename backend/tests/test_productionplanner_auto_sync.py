"""The periodic ProductionPlanner push: only opted-in projects, only when changed."""

import asyncio
from datetime import date

import pytest

from app.domain.integrations import auto_sync
from app.domain.integrations.links import get_link
from app.domain.integrations.models import IntegrationSyncLog
from app.domain.projects.models import Project


@pytest.fixture(autouse=True)
def _no_leftover_opted_in_projects(db_session):
    """The test database is shared: projects an earlier test left opted in would be pushed too."""
    db_session.query(Project).update({Project.productionplanner_auto_sync: False})
    db_session.commit()


class _Client:
    def __init__(self):
        self.created: list[str] = []
        self.updated: list[str] = []
        self.fail_on: str | None = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def create_project(self, name, description="", timezone="UTC"):
        if name == self.fail_on:
            raise RuntimeError("boom")
        self.created.append(name)
        return {"data": {"id": f"pp-{name}"}}

    async def update_project(self, project_id, **kwargs):
        self.updated.append(project_id)

    async def sync_project_dates(self, *args):
        return None

    async def add_date(self, *args):
        return None

    async def add_location(self, *args):
        return None

    async def add_task(self, *args):
        return None


def _project(db, name, auto_sync):
    project = Project(name=name, start_date=date(2026, 8, 1), productionplanner_auto_sync=auto_sync)
    db.add(project)
    db.commit()
    return project


@pytest.fixture(autouse=True)
def _no_sweep():
    """These tests are about what the outbox queues; the daily sweep has its own test."""
    import time

    saved = auto_sync._productionplanner_state["last_sweep"]
    auto_sync._productionplanner_state["last_sweep"] = time.monotonic()
    yield
    auto_sync._productionplanner_state["last_sweep"] = saved


def _run(db, client):
    return asyncio.run(auto_sync._push_productionplanner_projects(db, client))


def test_only_projects_with_auto_sync_on_are_pushed(db_session):
    on = _project(db_session, "auto-on-1", True)
    off = _project(db_session, "auto-off-1", False)
    client = _Client()

    pushed, failed = _run(db_session, client)

    assert (pushed, failed) == (1, 0)
    assert "auto-on-1" in client.created and "auto-off-1" not in client.created
    assert get_link(db_session, "project", on.id, "productionplanner").external_id == "pp-auto-on-1"
    assert get_link(db_session, "project", off.id, "productionplanner") is None


def test_an_unchanged_project_is_not_pushed_again_but_a_changed_one_is(db_session):
    project = _project(db_session, "auto-change-1", True)
    first = _Client()
    _run(db_session, first)
    assert "auto-change-1" in first.created

    second = _Client()
    assert _run(db_session, second) == (0, 0)
    assert second.created == [] and second.updated == []

    project.name = "auto-change-1b"
    db_session.commit()
    third = _Client()
    assert _run(db_session, third) == (1, 0)
    assert third.updated == ["pp-auto-change-1"]


def test_updated_at_moves_when_a_project_changes(db_session):
    project = _project(db_session, "auto-stamp-1", False)
    before = project.updated_at
    project.name = "auto-stamp-1b"
    db_session.commit()
    db_session.refresh(project)
    assert project.updated_at > before


def test_a_failure_is_logged_and_does_not_stop_the_other_projects(db_session):
    _project(db_session, "auto-fail-1", True)
    good = _project(db_session, "auto-fail-2", True)
    client = _Client()
    client.fail_on = "auto-fail-1"

    pushed, failed = _run(db_session, client)

    assert failed == 1 and pushed >= 1
    rows = db_session.query(IntegrationSyncLog).filter_by(system="productionplanner", entity_type="project").all()
    assert any(row.status == "failed" and row.operation == "create" and "boom" in row.error_message for row in rows)
    assert any(row.status == "success" and row.entity_id == good.id for row in rows)


def test_a_push_without_an_id_is_a_failure_not_a_push(db_session):
    class _NoId(_Client):
        async def create_project(self, name, description="", timezone="UTC"):
            return {"data": {}}

    project = _project(db_session, "auto-noid-1", True)

    pushed, failed = _run(db_session, _NoId())

    assert (pushed, failed) == (0, 1)
    assert get_link(db_session, "project", project.id, "productionplanner") is None


def test_a_repeating_failure_is_logged_once(db_session):
    project = _project(db_session, "auto-repeat-1", True)
    client = _Client()
    client.fail_on = "auto-repeat-1"

    _run(db_session, client)
    _run(db_session, client)

    rows = db_session.query(IntegrationSyncLog).filter_by(system="productionplanner", entity_id=project.id).all()
    assert len(rows) == 1


def test_a_null_auto_sync_on_update_keeps_the_value(client):
    project = client.post(
        "/api/v1/projects", json={"name": "Null Switch", "status": "active", "productionplanner_auto_sync": True}
    ).json()
    assert project["productionplanner_auto_sync"] is True

    result = client.put(f"/api/v1/projects/{project['id']}", json={"productionplanner_auto_sync": None})

    assert result.status_code == 200
    assert result.json()["productionplanner_auto_sync"] is True


def _end_backoff(db):
    """Let the failed projects be tried again now (a failed push waits before its retry)."""
    from app.domain.integrations.models import IntegrationOutbox

    db.query(IntegrationOutbox).update({IntegrationOutbox.next_attempt_at: None})
    db.commit()


def test_a_retry_after_a_partial_create_adds_the_missing_venue(db_session):
    from app.domain.venues.models import Venue

    venue = Venue(name="Retry Arena", address="Road 1", city="Town", country="Sweden")
    db_session.add(venue)
    db_session.commit()
    project = Project(name="auto-partial-1", productionplanner_auto_sync=True, venue_id=venue.id)
    db_session.add(project)
    db_session.commit()

    class _FailsOnLocation(_Client):
        async def add_location(self, project_id, name, kind, address):
            raise RuntimeError("timeout")

    first = _FailsOnLocation()
    assert _run(db_session, first) == (0, 1)
    db_session.refresh(project)
    assert project.productionplanner_project_id == "pp-auto-partial-1"
    # The id is kept at once so the next push finishes the create; it is not "synced" yet.
    partial = get_link(db_session, "project", project.id, "productionplanner")
    assert partial.external_id == "pp-auto-partial-1" and partial.last_hash is None
    _end_backoff(db_session)

    added = []

    class _Recovers(_Client):
        async def add_location(self, project_id, name, kind, address):
            added.append((project_id, name, address))

    second = _Recovers()
    assert _run(db_session, second) == (1, 0)
    assert second.updated == ["pp-auto-partial-1"] and second.created == []
    assert added == [("pp-auto-partial-1", "Retry Arena", "Road 1, Town, Sweden")]
    assert get_link(db_session, "project", project.id, "productionplanner") is not None


def test_a_resumed_create_adds_only_the_steps_that_are_missing(db_session, monkeypatch):
    from app.domain.integrations.connectors import productionplanner as connector_module
    from app.domain.venues.models import Venue

    venue = Venue(name="Resume Arena", address="Road 2", city="Town", country="Sweden")
    db_session.add(venue)
    db_session.commit()
    project = Project(name="auto-resume-1", productionplanner_auto_sync=True, venue_id=venue.id)
    db_session.add(project)
    db_session.commit()
    # 25 short labels make three task batches.
    monkeypatch.setattr(connector_module, "_task_labels", lambda _project: [f"item {i}" for i in range(25)])

    class _Recorder(_Client):
        def __init__(self, fail_task_number=None):
            super().__init__()
            self.fail_task_number = fail_task_number
            self.locations: list[str] = []
            self.tasks: list[str] = []

        async def add_location(self, project_id, name, kind, address):
            self.locations.append(name)

        async def add_task(self, project_id, label):
            if self.fail_task_number == len(self.tasks) + 1:
                raise RuntimeError("timeout")
            self.tasks.append(label)

    first = _Recorder(fail_task_number=2)
    assert _run(db_session, first) == (0, 1)
    assert first.locations == ["Resume Arena"] and len(first.tasks) == 1
    _end_backoff(db_session)

    second = _Recorder()
    assert _run(db_session, second) == (1, 0)
    assert second.created == [] and second.updated == ["pp-auto-resume-1"]
    assert second.locations == []  # already added by the first attempt
    assert len(second.tasks) == 2  # the two batches the first attempt did not reach
    assert not set(first.tasks) & set(second.tasks)

    third = _Recorder()
    assert _run(db_session, third) == (0, 0)  # complete and unchanged: nothing is sent
    assert third.locations == [] and third.tasks == []


def test_a_project_being_synced_elsewhere_is_skipped_not_failed(db_session):
    from app.domain.integrations.job_runner import job_lock

    project = _project(db_session, "auto-busy-1", True)
    client = _Client()

    with job_lock(f"productionplanner-project-{project.id}") as claimed:
        assert claimed
        busy = _run(db_session, client)
    assert busy == (0, 0)
    assert client.created == []
    assert not db_session.query(IntegrationSyncLog).filter_by(system="productionplanner", entity_id=project.id).count()

    assert _run(db_session, client) == (1, 0)  # lock released: the next run syncs it


def test_the_manual_sync_says_so_when_the_project_is_already_syncing(client, db_session):
    from unittest.mock import AsyncMock, patch

    from app.domain.integrations.job_runner import job_lock

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.api_key = "test-api-key"

    project_id = client.post("/api/v1/projects", json={"name": "PP Busy", "status": "active"}).json()["id"]
    with (
        job_lock(f"productionplanner-project-{project_id}"),
        patch("app.domain.projects.router._get_productionplanner_client", return_value=mock_client),
    ):
        result = client.post(f"/api/v1/projects/{project_id}/sync-productionplanner").json()

    assert result["success"] is False
    assert "already running" in result["message"]
