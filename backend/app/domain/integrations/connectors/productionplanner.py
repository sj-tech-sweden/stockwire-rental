"""ProductionPlanner connector: a project and its jobs' lines as a ProductionPlanner project."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.domain.integrations.connectors.base import SyncBusy
from app.domain.integrations.job_runner import job_lock
from app.domain.integrations.links import remember_link
from app.domain.projects.models import Project
from app.services.productionplanner import ProductionPlannerClient, batch_task_labels


class ProductionPlannerConnector:
    system = "productionplanner"
    entity_types = ("project",)

    def __init__(self, client: ProductionPlannerClient) -> None:
        self.client = client

    def model(self, entity_type: str) -> type:
        return {"project": Project}[entity_type]

    def scope(self, entity_type: str, query: Any) -> Any:
        """Only projects a user switched ProductionPlanner auto-sync on for."""
        return query.filter(Project.productionplanner_auto_sync.is_(True))

    def payload(self, entity_type: str, record: Any) -> dict[str, Any]:
        """The fields a push sends to ProductionPlanner. Reads relationships, so no session
        is needed.

        A first push sends everything. An update of an already linked project sends only
        name, description and dates (venue and tasks are not changed after creation), so
        the payload, and the hash stored from it, cover exactly what is kept in sync.
        """
        if entity_type != "project":
            raise KeyError(entity_type)
        payload = {
            "name": record.name,
            "description": _description(record),
            "start_date": record.start_date.isoformat() if record.start_date else None,
            "end_date": record.end_date.isoformat() if record.end_date else None,
        }
        if not record.productionplanner_project_id:
            payload["venue"] = _venue_fields(record)
            payload["tasks"] = _task_labels(record)
        return payload

    async def push(self, db: Session, entity_type: str, record: Any) -> str | None:
        """Create or update the ProductionPlanner project. Returns its id, or None if
        ProductionPlanner did not return one on create.

        Only one sync of a project runs at a time: a second one raises SyncBusy. A create
        that fails part way is finished by the next push: it adds only the venue and task
        steps that are missing, so nothing is added twice.
        """
        if entity_type != "project":
            raise KeyError(entity_type)
        with job_lock(f"productionplanner-project-{record.id}") as claimed:
            if not claimed:
                raise SyncBusy(f"project {record.id} is already being synced")
            return await self._push_project(db, record)

    async def _push_project(self, db: Session, project: Any) -> str | None:
        description = _description(project)

        async with self.client:
            if project.productionplanner_project_id:
                await self.client.update_project(
                    project.productionplanner_project_id,
                    name=project.name,
                    description=description,
                )
                pp_project_id = project.productionplanner_project_id
                date_entries: list[tuple[str, str]] = []
                if project.start_date:
                    date_entries.append((project.start_date.isoformat(), "Project Start"))
                if project.end_date and project.end_date != project.start_date:
                    date_entries.append((project.end_date.isoformat(), "Project End"))
                await self.client.sync_project_dates(pp_project_id, date_entries)
                if _create_unfinished(project):
                    await self._finish_create(db, pp_project_id, project)
                return pp_project_id

            pp_project = await self.client.create_project(
                name=project.name,
                description=description,
                timezone="UTC",
            )
            pp_project_id = pp_project.get("data", {}).get("id")
            if not pp_project_id:
                return None
            # Keep the id now, with an empty progress: if a later call fails, the next
            # push updates this project and finishes the create instead of duplicating it.
            remember_link(db, "project", project, "productionplanner", pp_project_id)
            project.productionplanner_create_progress = "[]"
            db.commit()

            if project.start_date:
                await self.client.add_date(pp_project_id, project.start_date.isoformat(), "Project Start")
            if project.end_date and project.end_date != project.start_date:
                await self.client.add_date(pp_project_id, project.end_date.isoformat(), "Project End")
            await self._finish_create(db, pp_project_id, project)
            return pp_project_id

    async def _finish_create(self, db: Session, pp_project_id: str, project: Any) -> None:
        """Add the venue and the task batches that earlier attempts did not, saving each
        step as it succeeds, and mark the create done."""
        done = set(_load_progress(project))

        def save() -> None:
            project.productionplanner_create_progress = json.dumps(sorted(done))
            db.commit()

        venue = _venue_fields(project)
        if venue and "location" not in done:
            await self.client.add_location(pp_project_id, venue["name"], "physical", venue["address"])
            done.add("location")
            save()
        for batch in batch_task_labels(_task_labels(project)):
            key = "task:" + hashlib.sha1(batch.encode()).hexdigest()[:16]
            if key in done:
                continue
            await self.client.add_task(pp_project_id, batch)
            done.add(key)
            save()
        done.add(DONE)
        save()


DONE = "done"


def _load_progress(project: Any) -> list[str]:
    raw = project.productionplanner_create_progress
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except ValueError:
        return []
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _create_unfinished(project: Any) -> bool:
    """True for a project whose create stored an id but did not reach its last step.
    NULL progress (every project synced before the column existed) counts as finished."""
    return project.productionplanner_create_progress is not None and DONE not in _load_progress(project)


def _description(project: Any) -> str:
    parts = []
    if project.description:
        parts.append(project.description)
    if project.start_date:
        parts.append(f"Project dates: {project.start_date} to {project.end_date or project.start_date}")
    if project.company_id and project.company:
        parts.append(f"Customer: {project.company.name}")
    if project.venue_id and project.venue:
        parts.append(f"Venue: {project.venue.name}")
    return "\n\n".join(parts) if parts else ""


def _venue_fields(project: Any) -> dict[str, str] | None:
    """Venue name and its address line, or None when the project has no venue."""
    venue = project.venue if project.venue_id else None
    if venue is None:
        return None
    details = [part for part in (venue.address, venue.city, venue.country) if part]
    return {"name": venue.name, "address": ", ".join(details)}


def _task_labels(project: Any) -> list[str]:
    return [
        f"[{job.job_code}] {req.product.name} x{req.quantity_required}"
        for job in project.jobs
        for req in job.requirements
        if req.quantity_required > 0 and req.product
    ]
