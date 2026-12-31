"""The reference image to trace over in the 3D layout editor, kept on a site or a top-level location."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.domain.inventory.models import Site, Zone
from app.domain.inventory.schemas import FloorPlan
from app.domain.storage.models import AssetFile


class FloorPlanError(Exception):
    pass


def retire_file(db: Session, plan: dict | None) -> str | None:
    """Mark a plan's file as deleted. Returns its storage key, to delete once the change is saved."""
    file = db.get(AssetFile, plan["file_id"]) if plan and plan.get("file_id") else None
    if file is None or file.is_deleted:
        return None
    file.is_deleted = True
    return file.storage_key


def replace_floor_plan(db: Session, owner: Site | Zone, payload: FloorPlan | None, *, site_id: int | None) -> str | None:
    """Set, move or remove the plan. Returns the storage key of an image that is no longer used."""
    old = owner.floor_plan
    old_id = (old or {}).get("file_id")
    if payload is not None:
        file = db.get(AssetFile, payload.file_id)
        # The image a location already has stays valid when the location moves to another site.
        uploaded_here = file is not None and file.entity_type == "site" and (file.entity_id == site_id or file.id == old_id)
        if file is None or file.is_deleted or not uploaded_here:
            raise FloorPlanError("The image has to be uploaded for this site first")
    owner.floor_plan = payload.model_dump() if payload is not None else None
    return retire_file(db, old) if old_id and (payload is None or payload.file_id != old_id) else None
