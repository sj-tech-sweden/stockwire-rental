"""The ProductionPlanner connector: the project push sequence and its payload."""

import asyncio
from datetime import date

from app.domain.customers.models import Company
from app.domain.integrations.connectors.productionplanner import ProductionPlannerConnector
from app.domain.integrations.links import set_link
from app.domain.projects.models import Project
from app.domain.venues.models import Venue


class _RecordingClient:
    """Records every call the connector makes, in order."""

    def __init__(self, created_id="pp-new-1"):
        self.calls: list[tuple] = []
        self.created_id = created_id

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def create_project(self, name, description="", timezone="UTC"):
        self.calls.append(("create_project", name, description, timezone))
        return {"data": {"id": self.created_id}} if self.created_id else {"data": {}}

    async def update_project(self, project_id, **kwargs):
        self.calls.append(("update_project", project_id, kwargs))
        return {}

    async def sync_project_dates(self, project_id, entries):
        self.calls.append(("sync_project_dates", project_id, entries))

    async def add_date(self, project_id, date_str, label=""):
        self.calls.append(("add_date", project_id, date_str, label))

    async def add_location(self, project_id, name, kind, address):
        self.calls.append(("add_location", project_id, name, kind, address))

    async def add_task(self, project_id, label):
        self.calls.append(("add_task", project_id, label))


def _project(db, productionplanner_project_id=None, **extra):
    project = Project(name="Festival 2026", description="Main stage", start_date=date(2026, 8, 1), end_date=date(2026, 8, 3), **extra)
    db.add(project)
    db.commit()
    if productionplanner_project_id:
        set_link(db, "project", project.id, "productionplanner", productionplanner_project_id)
        db.commit()
        db.refresh(project)
    return project


def test_create_sends_the_project_dates_venue_and_no_tasks_without_jobs(db_session):
    venue = Venue(name="Arena", address="Main St 1", city="Stockholm", country="Sweden")
    db_session.add(venue)
    db_session.commit()
    project = _project(db_session, venue_id=venue.id)
    client = _RecordingClient()

    pp_id = asyncio.run(ProductionPlannerConnector(client).push(db_session, "project", project))

    assert pp_id == "pp-new-1"
    assert client.calls[0][0] == "create_project"
    assert ("add_date", "pp-new-1", "2026-08-01", "Project Start") in client.calls
    assert ("add_date", "pp-new-1", "2026-08-03", "Project End") in client.calls
    assert ("add_location", "pp-new-1", "Arena", "physical", "Main St 1, Stockholm, Sweden") in client.calls
    assert not any(call[0] == "add_task" for call in client.calls)


def test_create_without_an_id_in_the_response_returns_none(db_session):
    project = _project(db_session)
    client = _RecordingClient(created_id=None)

    assert asyncio.run(ProductionPlannerConnector(client).push(db_session, "project", project)) is None
    assert [call[0] for call in client.calls] == ["create_project"]


def test_an_existing_link_updates_instead_of_creating(db_session):
    project = _project(db_session, productionplanner_project_id="pp-existing")
    client = _RecordingClient()

    pp_id = asyncio.run(ProductionPlannerConnector(client).push(db_session, "project", project))

    assert pp_id == "pp-existing"
    assert [call[0] for call in client.calls] == ["update_project", "sync_project_dates"]
    assert client.calls[1] == (
        "sync_project_dates",
        "pp-existing",
        [("2026-08-01", "Project Start"), ("2026-08-03", "Project End")],
    )


def test_description_names_the_customer_and_the_dates(db_session):
    company = Company(name="Acme Events")
    db_session.add(company)
    db_session.commit()
    project = _project(db_session, company_id=company.id)

    payload = ProductionPlannerConnector(_RecordingClient()).payload("project", project)

    assert payload["name"] == "Festival 2026"
    assert "Customer: Acme Events" in payload["description"]
    assert "Project dates: 2026-08-01 to 2026-08-03" in payload["description"]
    assert payload["start_date"] == "2026-08-01"


def test_payload_is_stable_for_unchanged_data(db_session):
    from app.domain.integrations.links import payload_hash

    project = _project(db_session)
    connector = ProductionPlannerConnector(_RecordingClient())

    assert payload_hash(connector.payload("project", project)) == payload_hash(connector.payload("project", project))


def _endpoint_client(**overrides):
    from unittest.mock import AsyncMock

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.api_key = "test-api-key"
    mock_client.create_project = AsyncMock(return_value={"data": {"id": "pp-log-1"}})
    for name, value in overrides.items():
        setattr(mock_client, name, value)
    return mock_client


def test_endpoint_logs_success_and_stores_the_link_hash(client, db_session):
    from unittest.mock import patch

    from app.domain.integrations.links import get_link
    from app.domain.integrations.models import IntegrationSyncLog

    project_id = client.post("/api/v1/projects", json={"name": "PP Log Success", "status": "active"}).json()["id"]
    with patch("app.domain.projects.router._get_productionplanner_client", return_value=_endpoint_client()):
        result = client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")
    assert result.json()["success"] is True

    db_session.expire_all()
    row = (
        db_session.query(IntegrationSyncLog)
        .filter_by(system="productionplanner", entity_id=project_id)
        .one()
    )
    assert (row.status, row.operation, row.external_id) == ("success", "create", "pp-log-1")
    link = get_link(db_session, "project", project_id, "productionplanner")
    assert link.external_id == "pp-log-1"
    assert link.last_hash


def test_endpoint_logs_a_failure_and_keeps_no_link(client, db_session):
    from unittest.mock import AsyncMock, patch

    from app.domain.integrations.links import get_link
    from app.domain.integrations.models import IntegrationSyncLog
    from app.services.productionplanner import ProductionPlannerError

    project_id = client.post("/api/v1/projects", json={"name": "PP Log Failure", "status": "active"}).json()["id"]
    failing = _endpoint_client(create_project=AsyncMock(side_effect=ProductionPlannerError("boom")))
    with patch("app.domain.projects.router._get_productionplanner_client", return_value=failing):
        result = client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")
    assert result.json()["success"] is False

    db_session.expire_all()
    row = (
        db_session.query(IntegrationSyncLog)
        .filter_by(system="productionplanner", entity_id=project_id)
        .one()
    )
    assert (row.status, row.operation) == ("failed", "create")
    assert get_link(db_session, "project", project_id, "productionplanner") is None


def test_a_failure_after_create_keeps_the_new_id_so_a_retry_updates(client, db_session):
    from unittest.mock import AsyncMock, patch

    from app.domain.projects.models import Project
    from app.services.productionplanner import ProductionPlannerError

    project_id = client.post(
        "/api/v1/projects", json={"name": "PP Retry", "status": "active", "start_date": "2026-09-01"}
    ).json()["id"]
    failing = _endpoint_client(add_date=AsyncMock(side_effect=ProductionPlannerError("rate limited")))
    with patch("app.domain.projects.router._get_productionplanner_client", return_value=failing):
        assert client.post(f"/api/v1/projects/{project_id}/sync-productionplanner").json()["success"] is False

    db_session.expire_all()
    assert db_session.get(Project, project_id).productionplanner_project_id == "pp-log-1"

    retry = _endpoint_client(update_project=AsyncMock(return_value={}), sync_project_dates=AsyncMock())
    with patch("app.domain.projects.router._get_productionplanner_client", return_value=retry):
        assert client.post(f"/api/v1/projects/{project_id}/sync-productionplanner").json()["success"] is True
    retry.create_project.assert_not_called()
    retry.update_project.assert_called_once()


def test_the_stored_hash_covers_exactly_what_later_updates_send(client, db_session):
    from unittest.mock import patch

    from app.domain.integrations.links import get_link, payload_hash
    from app.domain.projects.models import Project

    project_id = client.post("/api/v1/projects", json={"name": "PP Hash", "status": "active"}).json()["id"]
    with patch("app.domain.projects.router._get_productionplanner_client", return_value=_endpoint_client()):
        client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")
    db_session.expire_all()
    project = db_session.get(Project, project_id)
    link = get_link(db_session, "project", project_id, "productionplanner")

    # Linked projects hash the update-shaped payload, so venue and tasks never make the
    # hash claim something an update does not send.
    assert link.last_hash == payload_hash(ProductionPlannerConnector(_RecordingClient()).payload("project", project))


def test_a_linked_projects_payload_leaves_out_venue_and_tasks(db_session):
    unlinked = ProductionPlannerConnector(_RecordingClient()).payload("project", _project(db_session))
    linked = ProductionPlannerConnector(_RecordingClient()).payload(
        "project", _project(db_session, productionplanner_project_id="pp-1")
    )
    assert {"venue", "tasks"} <= set(unlinked)
    assert not ({"venue", "tasks"} & set(linked))
