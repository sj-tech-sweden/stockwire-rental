"""ProductionPlanner connector: a project and its jobs' lines as a ProductionPlanner project."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.domain.integrations.links import get_link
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
        ProductionPlanner did not return one on create."""
        if entity_type != "project":
            raise KeyError(entity_type)
        project = record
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
                if get_link(db, "project", project.id, "productionplanner") is None:
                    # The id is stored but the link is not: an earlier create failed after
                    # create_project, so venue and tasks were never completed. Add them now.
                    await self._add_location_and_tasks(pp_project_id, project)
                return pp_project_id

            pp_project = await self.client.create_project(
                name=project.name,
                description=description,
                timezone="UTC",
            )
            pp_project_id = pp_project.get("data", {}).get("id")
            if not pp_project_id:
                return None
            # Keep the id now: if a later call fails, a retry updates this project
            # instead of creating a duplicate.
            project.productionplanner_project_id = pp_project_id
            db.commit()

            if project.start_date:
                await self.client.add_date(pp_project_id, project.start_date.isoformat(), "Project Start")
            if project.end_date and project.end_date != project.start_date:
                await self.client.add_date(pp_project_id, project.end_date.isoformat(), "Project End")

            await self._add_location_and_tasks(pp_project_id, project)
            return pp_project_id

    async def _add_location_and_tasks(self, pp_project_id: str, project: Any) -> None:
        venue = _venue_fields(project)
        if venue:
            await self.client.add_location(pp_project_id, venue["name"], "physical", venue["address"])
        for task_label in batch_task_labels(_task_labels(project)):
            await self.client.add_task(pp_project_id, task_label)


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
