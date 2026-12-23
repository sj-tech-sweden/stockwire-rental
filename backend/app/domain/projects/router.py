from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.domain.integrations import sync_log
from app.domain.integrations.connectors.base import SyncBusy
from app.domain.integrations.connectors.productionplanner import ProductionPlannerConnector
from app.domain.integrations.links import ExternalLinkConflict, payload_hash, record_sync, remember_link
from app.api.pagination import PaginationParams, PaginatedResponse, paginate_query
from app.db.session import get_db
from app.domain.audit.service import record_activity
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.customers.models import Company
from app.domain.jobs.models import Job, JobRequirement
from app.domain.projects.models import Project
from app.domain.shared_schemas import ProductionPlannerSyncResponse
from app.domain.venues.models import Venue
from app.domain.input_errors import check_date_order
from app.domain.projects.schemas import ProjectCreate, ProjectRead, ProjectUpdate
from app.domain.realtime.events import emit_realtime_event
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    record_change,
)
from app.services.metrics import created_total, deleted_total, entities_count
from app.services.productionplanner import (
    ProductionPlannerClient,
    ProductionPlannerError,
)
from app.domain.settings.store import DEFAULT_INTEGRATIONS, INTEGRATIONS_KEY, _get_or_create_setting, _parse_integrations
from app.config import settings

router = APIRouter(prefix="/projects", tags=["projects"], dependencies=[Depends(get_current_user)])


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, str]:
    return {"module": "projects", "status": "scaffolded"}


@router.get("", response_model=PaginatedResponse[ProjectRead])
def list_projects(
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
) -> PaginatedResponse[ProjectRead]:
    stmt = select(Project).order_by(Project.created_at.desc(), Project.id.desc())
    items, total = paginate_query(db, stmt, pagination.skip, pagination.limit)
    return PaginatedResponse(
        items=items,
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
        has_more=(pagination.skip + pagination.limit) < total,
    )


@router.post("", response_model=ProjectRead)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> Project:
    data = payload.model_dump()
    if data.get("company_id") is not None:
        company = db.get(Company, data["company_id"])
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")
    if data.get("venue_id") is not None:
        venue = db.get(Venue, data["venue_id"])
        if venue is None:
            raise HTTPException(status_code=404, detail="Venue not found")

    check_date_order(data)
    project = Project(**data)
    db.add(project)
    db.commit()
    db.refresh(project)
    emit_realtime_event("projects.updated", {"entity": "project", "action": "create", "id": project.id})
    created_total.labels(entity="project").inc()
    entities_count.labels(entity="project").inc()
    db.commit()
    return project


@router.put("/{project_id}", response_model=ProjectRead)
def update_project(project_id: int, payload: ProjectUpdate, db: Session = Depends(get_db), current_user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    data = payload.model_dump(exclude_unset=True)
    if data.get("productionplanner_auto_sync", True) is None:
        # The column is NOT NULL: a null means "leave it", not "clear it".
        del data["productionplanner_auto_sync"]
    if "company_id" in data and data["company_id"] is not None:
        company = db.get(Company, data["company_id"])
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")
    if "venue_id" in data and data["venue_id"] is not None:
        venue = db.get(Venue, data["venue_id"])
        if venue is None:
            raise HTTPException(status_code=404, detail="Venue not found")

    check_date_order(data, project.start_date, project.end_date)
    before = capture_before(project, data)
    for key, value in data.items():
        setattr(project, key, value)
    db.commit()
    db.refresh(project)
    record_change(
        db,
        entity_type="project",
        entity_id=project.id,
        before=before,
        after=capture_before(project, list(before)),
        actor=current_user,
        meta=meta,
    )
    emit_realtime_event("projects.updated", {"entity": "project", "action": "update", "id": project.id})
    db.commit()
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> None:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    jobs = list(db.scalars(select(Job).where(Job.project_id == project_id)).all())
    for job in jobs:
        job.project_id = None

    db.delete(project)
    db.commit()
    emit_realtime_event("projects.updated", {"entity": "project", "action": "delete", "id": project_id})
    deleted_total.labels(entity="project").inc()
    entities_count.labels(entity="project").dec()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _get_productionplanner_client(db: Session) -> ProductionPlannerClient | None:
    """Get ProductionPlanner client configured from database settings."""
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    parsed = _parse_integrations(setting.value_json)
    pp_config = parsed.get("productionplanner", {}) if isinstance(parsed, dict) else {}
    if not pp_config.get("enabled"):
        return None
    api_key = pp_config.get("api_key") or settings.productionplanner_api_key
    base_url = pp_config.get("base_url") or settings.productionplanner_base_url
    return ProductionPlannerClient(api_key=api_key, base_url=base_url)


def _log_productionplanner_sync(
    db: Session,
    project: Project,
    operation: str,
    status: str,
    *,
    external_id: str | None = None,
    error_message: str | None = None,
) -> None:
    """Write one outbound ProductionPlanner row to the shared sync log and commit it
    together with whatever the caller has pending."""
    sync_log.record(
        db,
        "productionplanner",
        direction="outbound",
        entity_type="project",
        entity_id=project.id,
        external_id=external_id,
        operation=operation,
        status=status,
        error_message=error_message,
    )
    db.commit()


async def _sync_project_to_productionplanner(project: Project, db: Session) -> ProductionPlannerSyncResponse:
    """Sync a project to ProductionPlanner as a project."""
    client = await _get_productionplanner_client(db)
    if client is None:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner integration is disabled",
        )
    if not client.api_key:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner API key not configured",
        )

    operation = "update" if project.productionplanner_project_id else "create"
    connector = ProductionPlannerConnector(client)
    try:
        pp_project_id = await connector.push(db, "project", project)
    except SyncBusy:
        return ProductionPlannerSyncResponse(
            success=False,
            message="A sync of this project is already running. Try again in a moment.",
        )
    except Exception as exc:
        # Clear a failed transaction first so the log write cannot mask the real error.
        db.rollback()
        _log_productionplanner_sync(
            db,
            project,
            operation,
            sync_log.FAILED,
            external_id=project.productionplanner_project_id,
            error_message=getattr(exc, "message", str(exc))[:500],
        )
        raise
    if not pp_project_id:
        _log_productionplanner_sync(
            db, project, operation, sync_log.FAILED, error_message="ProductionPlanner returned no project id"
        )
        return ProductionPlannerSyncResponse(
            success=False,
            message="Failed to create project in ProductionPlanner",
        )

    try:
        link = remember_link(db, "project", project, "productionplanner", pp_project_id)
    except ExternalLinkConflict as exc:
        db.rollback()
        _log_productionplanner_sync(db, project, operation, sync_log.FAILED, error_message=str(exc)[:500])
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_sync(link, payload_hash(connector.payload("project", project)))
    _log_productionplanner_sync(db, project, operation, sync_log.SUCCESS, external_id=pp_project_id)

    return ProductionPlannerSyncResponse(
        success=True,
        message="Successfully synced to ProductionPlanner",
        productionplanner_project_id=pp_project_id,
        productionplanner_url=f"https://app.productionplanner.io/projects/{pp_project_id}",
    )


@router.post("/{project_id}/sync-productionplanner", response_model=ProductionPlannerSyncResponse)
async def sync_project_to_productionplanner(
    project_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_editor)
) -> ProductionPlannerSyncResponse:
    """Create or update a ProductionPlanner project from this project."""
    project = db.get(
        Project,
        project_id,
        options=[
            selectinload(Project.company),
            selectinload(Project.venue),
            selectinload(Project.jobs).selectinload(Job.requirements).selectinload(JobRequirement.product),
        ],
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        result = await _sync_project_to_productionplanner(project, db)
        if result.success:
            record_activity(
                db,
                user_id=current_user.id,
                entity_type="project",
                entity_id=project.id,
                action="sync_productionplanner",
                message_format="project_synced_productionplanner",
                message_params={"projectName": project.name},
                details={"productionplanner_project_id": result.productionplanner_project_id},
            )
            db.commit()
        return result
    except ProductionPlannerError as e:
        return ProductionPlannerSyncResponse(success=False, message=e.message)
    except Exception:
        raise


@router.get("/{project_id}/productionplanner", response_model=ProductionPlannerSyncResponse)
async def get_project_productionplanner_info(
    project_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
) -> ProductionPlannerSyncResponse:
    """Get ProductionPlanner project info for this project (overview at a glance)."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if not project.productionplanner_project_id:
        return ProductionPlannerSyncResponse(
            success=False,
            message="Project not yet synced to ProductionPlanner",
        )

    pp_project_id = project.productionplanner_project_id
    pp_project_url = f"https://app.productionplanner.io/projects/{pp_project_id}" if pp_project_id else None

    client = await _get_productionplanner_client(db)
    if client is None:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner integration is disabled",
            productionplanner_project_id=pp_project_id,
            productionplanner_url=pp_project_url,
        )
    if not client.api_key:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner API key not configured",
            productionplanner_project_id=pp_project_id,
            productionplanner_url=pp_project_url,
        )

    async with client:
        try:
            pp_project = await client.get_project(project.productionplanner_project_id)
            data = pp_project.get("data", {})
            return ProductionPlannerSyncResponse(
                success=True,
                message=f"Project: {data.get('name', 'Unknown')}",
                productionplanner_project_id=pp_project_id,
                productionplanner_url=pp_project_url,
            )
        except ProductionPlannerError as e:
            return ProductionPlannerSyncResponse(
                success=False,
                message=f"Failed to fetch project: {e.message}",
                productionplanner_project_id=pp_project_id,
                productionplanner_url=pp_project_url,
            )