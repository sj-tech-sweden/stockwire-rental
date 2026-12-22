"""Sites (physical warehouses): list for everyone, manage as an administrator."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin, require_editor, require_profile
from app.domain.auth.models import User
from app.domain.inventory.models import Site, Zone
from app.domain.inventory.sites import default_site
from app.domain.realtime.events import emit_realtime_event
from app.domain.storage.models import AssetFile
from app.domain.storage.service import StorageService
from app.domain.warehouse_leds.topics import WAREHOUSE_ID_PATTERN

router = APIRouter(prefix="/sites", tags=["sites"], dependencies=[Depends(get_current_user)])


class SiteBase(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=255)
    is_active: bool = True
    mqtt_warehouse_id: str | None = Field(default=None, max_length=100)


class SiteCreate(SiteBase):
    is_default: bool = False


class FloorPlan(BaseModel):
    """The reference image: where its top-left corner sits in the plan, how wide it is in real life."""

    file_id: int
    x: float = 0
    y: float = 0
    width: float = Field(default=1000, gt=0, le=1_000_000)  # cm
    rotation: float = Field(default=0, ge=-360, le=360)
    opacity: float = Field(default=0.6, ge=0.05, le=1)
    locked: bool = False


class SiteUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None
    is_default: bool | None = None
    mqtt_warehouse_id: str | None = Field(default=None, max_length=100)


class SiteRead(SiteBase):
    id: int
    is_default: bool
    created_at: datetime | None = None
    zone_count: int = 0
    floor_plan: FloorPlan | None = None

    model_config = {"from_attributes": True}


class MySiteUpdate(BaseModel):
    site_id: int | None = None


class MySiteRead(BaseModel):
    site_id: int | None = None  # the user's own choice, None when they use the default
    effective_site_id: int | None = None


def _read(db: Session, site: Site) -> SiteRead:
    count = db.scalar(select(func.count()).select_from(Zone).where(Zone.site_id == site.id, Zone.parent_id.is_(None)))
    read = SiteRead.model_validate(site)
    read.zone_count = int(count or 0)
    return read


def _clear_other_defaults(db: Session, keep_id: int) -> None:
    db.execute(update(Site).where(Site.id != keep_id, Site.is_default.is_(True)).values(is_default=False))


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _clean_warehouse_id(value: str | None) -> str | None:
    """The id becomes one level of an MQTT topic, so it cannot hold a separator, wildcard or space."""
    value = _clean(value)
    if value is not None and not WAREHOUSE_ID_PATTERN.match(value):
        raise HTTPException(status_code=422, detail="The LED warehouse id can only contain letters, digits, - and _")
    return value


@router.get("", response_model=list[SiteRead])
def list_sites(db: Session = Depends(get_db)) -> list[SiteRead]:
    sites = db.scalars(select(Site).order_by(Site.is_default.desc(), Site.name, Site.id)).all()
    return [_read(db, site) for site in sites]


@router.post("", response_model=SiteRead, dependencies=[Depends(require_admin)])
def create_site(payload: SiteCreate, db: Session = Depends(get_db)) -> SiteRead:
    data = payload.model_dump()
    data["code"] = data["code"].strip()
    data["name"] = data["name"].strip()
    data["mqtt_warehouse_id"] = _clean_warehouse_id(data["mqtt_warehouse_id"])
    first = db.scalar(select(func.count()).select_from(Site)) == 0
    site = Site(**data)
    site.is_default = bool(payload.is_default) or first
    db.add(site)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A site with that code already exists") from None
    if site.is_default:
        _clear_other_defaults(db, site.id)
    db.commit()
    db.refresh(site)
    emit_realtime_event("inventory.updated", {"entity": "site", "action": "create", "id": site.id})
    return _read(db, site)


@router.put("/{site_id}", response_model=SiteRead, dependencies=[Depends(require_admin)])
def update_site(site_id: int, payload: SiteUpdate, db: Session = Depends(get_db)) -> SiteRead:
    site = db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    updates = payload.model_dump(exclude_unset=True)
    if "mqtt_warehouse_id" in updates:
        updates["mqtt_warehouse_id"] = _clean_warehouse_id(updates["mqtt_warehouse_id"])
    if updates.get("is_default") is False and site.is_default:
        raise HTTPException(status_code=400, detail="Make another site the default instead")
    if updates.get("is_active") is False and (site.is_default or updates.get("is_default")):
        raise HTTPException(status_code=400, detail="The default site cannot be inactive")
    for key in ("code", "name"):
        if key in updates:
            updates[key] = (updates[key] or "").strip()
            if not updates[key]:
                raise HTTPException(status_code=400, detail=f"{key} cannot be empty")
    for key, value in updates.items():
        setattr(site, key, value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A site with that code already exists") from None
    if site.is_default:
        _clear_other_defaults(db, site.id)
    db.commit()
    db.refresh(site)
    emit_realtime_event("inventory.updated", {"entity": "site", "action": "update", "id": site.id})
    return _read(db, site)


@router.put("/{site_id}/floor-plan", response_model=SiteRead)
def set_floor_plan(
    site_id: int,
    payload: FloorPlan | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> SiteRead:
    """Set, move or (with a null body) remove the site's reference image. Managers may do it, as they edit the layout."""
    site = db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    if payload is not None:
        file = db.get(AssetFile, payload.file_id)
        if file is None or file.is_deleted or file.entity_type != "site" or file.entity_id != site.id:
            raise HTTPException(status_code=400, detail="The image has to be uploaded for this site first")
    old_id = (site.floor_plan or {}).get("file_id")
    site.floor_plan = payload.model_dump() if payload is not None else None
    new_id = payload.file_id if payload is not None else None
    retired_key = None
    if old_id and old_id != new_id:
        old = db.get(AssetFile, old_id)
        if old is not None and not old.is_deleted:
            old.is_deleted = True
            retired_key = old.storage_key
    db.commit()
    if retired_key:  # the stored file goes only once the change is saved
        StorageService().delete(storage_key=retired_key)
    db.refresh(site)
    emit_realtime_event("inventory.updated", {"entity": "site", "action": "floor_plan", "id": site.id})
    return _read(db, site)


@router.delete("/{site_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_site(site_id: int, db: Session = Depends(get_db)) -> None:
    site = db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    if site.is_default:
        raise HTTPException(status_code=400, detail="The default site cannot be deleted")
    if db.scalar(select(func.count()).select_from(Zone).where(Zone.site_id == site.id)):
        raise HTTPException(status_code=409, detail="Move the site's locations to another site first")
    db.execute(update(User).where(User.default_site_id == site.id).values(default_site_id=None))
    # The site's floor-plan pictures go with it.
    files = list(db.scalars(select(AssetFile).where(AssetFile.entity_type == "site", AssetFile.entity_id == site.id, AssetFile.is_deleted.is_(False))).all())
    keys = [file.storage_key for file in files]
    for file in files:
        file.is_deleted = True
    db.delete(site)
    db.commit()
    storage = StorageService()
    for key in keys:
        storage.delete(storage_key=key)
    emit_realtime_event("inventory.updated", {"entity": "site", "action": "delete", "id": site_id})


@router.get("/me/default", response_model=MySiteRead)
def my_site(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> MySiteRead:
    fallback = default_site(db)
    return MySiteRead(
        site_id=current_user.default_site_id,
        effective_site_id=current_user.default_site_id or (fallback.id if fallback else None),
    )


@router.put("/me/default", response_model=MySiteRead)
def set_my_site(
    payload: MySiteUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MySiteRead:
    require_profile(current_user)
    if payload.site_id is not None and db.get(Site, payload.site_id) is None:
        raise HTTPException(status_code=404, detail="Site not found")
    user = db.get(User, current_user.id)
    user.default_site_id = payload.site_id
    db.commit()
    return my_site(db, user)
