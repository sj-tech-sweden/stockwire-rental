"""Zones (locations): tree, layout, moves, shelves and bulk edits."""

import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.inventory import bulk_stock
from app.domain.inventory.floor_plans import (
    FloorPlanError,
    PlanKeeper,
    hand_over,
    has_locations_left,
    owner_for_change,
    replace_floor_plan,
    retire_file,
    settle_site_plans,
    sharing,
)
from app.domain.inventory.inventory_rules import (
    ZONE_ORDER,
    _normalize_zone_sibling_sort_orders,
    _validate_zone_parent_assignment,
)
from app.domain.inventory.models import (
    Device,
    Site,
    Zone,
)
from app.domain.inventory.schemas import (
    BulkDeleteRequest,
    BulkOperationResult,
    FloorPlan,
    GenerateShelvesRequest,
    ZoneBulkUpdate,
    ZoneCreate,
    ZoneLayoutBatch,
    ZoneLayoutBatchResult,
    ZoneLayoutBulkUpdate,
    ZoneLayoutCreated,
    ZoneLayoutUpdate,
    ZoneMove,
    ZoneRead,
    ZoneTreeRead,
    ZoneUpdate,
)
from app.domain.inventory.serializers import _build_zone_tree
from app.domain.inventory.sites import SiteError, default_site, effective_site_id, settle_zone_site
from app.domain.realtime.events import emit_realtime_event
from app.domain.route_planner.routing import geocode
from app.domain.storage.service import StorageService

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])



@router.post("/locations/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_locations(payload: BulkDeleteRequest, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Zone).where(Zone.id.in_(ids))).all())
    rows_by_id = {row.id: row for row in rows}
    row_ids = [row.id for row in rows]

    linked_device_zone_ids = (
        set(
            db.scalars(
                select(Device.location_zone_id)
                .where(Device.location_zone_id.in_(row_ids))
                .group_by(Device.location_zone_id)
            ).all()
        )
        if row_ids
        else set()
    )
    child_parent_ids = (
        set(
            db.scalars(
                select(Zone.parent_id)
                .where(Zone.parent_id.in_(row_ids))
                .where(Zone.id.not_in(row_ids))
                .group_by(Zone.parent_id)
            ).all()
        )
        if row_ids
        else set()
    )

    def _depth(zone: Zone) -> int:
        depth = 0
        parent_id = zone.parent_id
        seen: set[int] = set()
        while parent_id is not None and parent_id in rows_by_id and parent_id not in seen:
            seen.add(parent_id)
            depth += 1
            parent_id = rows_by_id[parent_id].parent_id
        return depth

    rows.sort(key=_depth, reverse=True)

    # A location still holding bulk stock keeps it; count it out or move it first.
    linked_device_zone_ids |= bulk_stock.zone_holds_bulk_stock(db, row_ids)

    settled_sites = settle_site_plans(db)
    leaving = {row.id for row in rows if row.id not in linked_device_zone_ids and row.id not in child_parent_ids}
    deleted = 0
    retired_keys: list[str] = []
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        if row.id in linked_device_zone_ids:
            skipped += 1
            continue
        if row.id in child_parent_ids:
            skipped += 1
            continue
        if row.floor_plan:
            # The image belongs to the map (or floor): it stays when another location there does, or with the
            # site when this was its last location.
            site_id = effective_site_id(db, row)
            if not hand_over(row, [mate for mate in sharing(db, row) if mate.id not in leaving]) and row.parent_id is None:
                site = db.get(Site, site_id) if site_id is not None else None
                if site is not None and not site.floor_plan and not has_locations_left(db, site_id, leaving):
                    site.floor_plan, row.floor_plan = row.floor_plan, None
                    settled_sites.append(site_id)
        retired_key = retire_file(db, row.floor_plan)
        if retired_key:
            retired_keys.append(retired_key)
        db.delete(row)
        deleted += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to bulk delete locations due to linked records") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to bulk delete locations") from exc
    for key in retired_keys:  # the stored files go only once the change is saved
        StorageService().delete(storage_key=key)
    _announce_settled_plans(settled_sites)
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "bulk_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


def _announce_settled_plans(site_ids: list[int]) -> None:
    for site_id in site_ids:
        emit_realtime_event("inventory.updated", {"entity": "site", "action": "floor_plan", "id": site_id})


def _apply_effective_zone_coords(zone: Zone) -> None:
    """Resolve effective geocoordinates for a zone by walking up the parent chain.

    A zone without its own coordinates inherits them from the nearest ancestor
    that defines them. The resolved values are stored on the (non-column)
    ``effective_*`` attributes so they serialize through ``ZoneRead``/``ZoneTreeRead``.
    """
    cur: Zone | None = zone
    lat = lon = None
    al1 = al2 = pc = city = country = None
    while cur is not None:
        if cur.latitude is not None and cur.longitude is not None:
            lat, lon = cur.latitude, cur.longitude
            al1 = cur.address_line1
            al2 = cur.address_line2
            pc = cur.postal_code
            city = cur.city
            country = cur.country
            break
        cur = cur.parent
    zone.effective_latitude = lat
    zone.effective_longitude = lon
    zone.effective_address = ", ".join(p for p in (al1, al2, pc, city, country) if p) or None
    zone.effective_address_line1 = al1
    zone.effective_address_line2 = al2
    zone.effective_postal_code = pc
    zone.effective_city = city
    zone.effective_country = country
    zone.effective_site_id = _zone_site_id(zone)


def _zone_site_id(zone: Zone) -> int | None:
    """The site stored on the zone or its nearest ancestor (None: the default site)."""
    cur: Zone | None = zone
    while cur is not None:
        if cur.site_id is not None:
            return cur.site_id
        cur = cur.parent
    return None


def _settle_zone_site(db: Session, zone: Zone, *, inherited_site_id: int | None = None) -> None:
    try:
        settle_zone_site(db, zone, inherited_site_id=inherited_site_id)
    except SiteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def _apply_effective_zones(zones: list[Zone]) -> None:
    for z in zones:
        _apply_effective_zone_coords(z)


def _maybe_geocode_zone(zone: Zone) -> None:
    """Best-effort: fill missing coordinates by geocoding the zone address.

    Mirrors the venue behaviour: coordinates are only derived from the address
    when the zone has none, so a user-supplied latitude/longitude is never
    overwritten (the user can still edit them manually).
    """
    if zone.latitude is not None or zone.longitude is not None:
        return
    address = ", ".join(
        p for p in (zone.address_line1, zone.address_line2, zone.postal_code, zone.city, zone.country) if p
    )
    if not address:
        return
    try:
        coords = geocode(address)
        if coords:
            zone.latitude, zone.longitude = coords
    except Exception:
        # Best-effort geocoding; a failure must not abort the zone save.
        pass


@router.get("/zones", response_model=list[ZoneRead])
def list_zones(db: Session = Depends(get_db)) -> list[Zone]:
    zones = list(db.scalars(select(Zone).order_by(Zone.parent_id, *ZONE_ORDER)).all())
    _apply_effective_zones(zones)
    return zones


@router.get("/zones/tree", response_model=list[ZoneTreeRead])
def list_zones_tree(db: Session = Depends(get_db)) -> list[ZoneTreeRead]:
    zones = list(
        db.scalars(select(Zone).order_by(Zone.parent_id, *ZONE_ORDER)).all()
    )
    _apply_effective_zones(zones)
    return _build_zone_tree(zones)


@router.post("/zones", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def create_zone(payload: ZoneCreate, db: Session = Depends(get_db)) -> Zone:
    if payload.parent_id is not None:
        parent = db.get(Zone, payload.parent_id)
        if parent is None:
            raise HTTPException(status_code=404, detail="Parent location not found")

    data = payload.model_dump()
    if data.get("parent_id") is not None and data.get("site_id") is not None:
        raise HTTPException(status_code=400, detail="Only a top-level location belongs to a site")
    zone = Zone(**data)
    _settle_zone_site(db, zone)
    _maybe_geocode_zone(zone)
    db.add(zone)
    db.commit()
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "create", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.put("/zones/bulk", response_model=list[ZoneRead])
def bulk_update_zones(
    payload: ZoneBulkUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    if not payload.ids:
        return []
    rows = list(db.scalars(select(Zone).where(Zone.id.in_(payload.ids))).all())
    patch = payload.model_dump(exclude_unset=True, exclude={"ids"})
    plans = PlanKeeper(db, rows)
    for zone in rows:
        if "parent_id" in patch:
            _validate_zone_parent_assignment(db, zone, patch["parent_id"])
        before_site = effective_site_id(db, zone) if "parent_id" in patch else None
        if "parent_id" in patch:
            zone.site_id = None
        for key, value in patch.items():
            setattr(zone, key, value)
        _settle_zone_site(db, zone, inherited_site_id=before_site)
        _maybe_geocode_zone(zone)
    plans.settle()
    db.commit()
    _announce_settled_plans(plans.sites)
    for zone in rows:
        db.refresh(zone)
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "bulk_update", "count": len(rows)})
    _apply_effective_zones(rows)
    return rows


@router.put("/zones/{zone_id}", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def update_zone(zone_id: int, payload: ZoneUpdate, db: Session = Depends(get_db)) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")

    updates = payload.model_dump(exclude_unset=True)
    if "parent_id" in updates:
        _validate_zone_parent_assignment(db, zone, updates["parent_id"])

    plans = PlanKeeper(db, [zone])
    before_site = effective_site_id(db, zone) if "parent_id" in updates else None
    if "parent_id" in updates and "site_id" not in updates:
        zone.site_id = None
    for key, value in updates.items():
        setattr(zone, key, value)
    if zone.parent_id is not None and updates.get("site_id") is not None:
        raise HTTPException(status_code=400, detail="Only a top-level location belongs to a site")
    _settle_zone_site(db, zone, inherited_site_id=before_site)
    _maybe_geocode_zone(zone)
    plans.settle()
    db.commit()
    _announce_settled_plans(plans.sites)
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "update", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.post("/zones/{zone_id}/move", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def move_zone(
    zone_id: int,
    payload: ZoneMove,
    db: Session = Depends(get_db),
) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Location not found")

    target_parent_id = payload.parent_id
    _validate_zone_parent_assignment(db, zone, target_parent_id)

    before_zone = None
    if payload.before_id is not None:
        before_zone = db.get(Zone, payload.before_id)
        if before_zone is None:
            raise HTTPException(status_code=404, detail="before_id location not found")
        if before_zone.parent_id != target_parent_id:
            raise HTTPException(status_code=400, detail="before_id must have the same parent as move target")

    old_parent_id = zone.parent_id
    plans = PlanKeeper(db, [zone] if old_parent_id != target_parent_id else [])
    before_site = effective_site_id(db, zone)
    zone.parent_id = target_parent_id
    if old_parent_id != target_parent_id:
        zone.site_id = None
        _settle_zone_site(db, zone, inherited_site_id=before_site)

    sibling_query = (
        select(Zone)
        .where(Zone.parent_id == target_parent_id)
        .where(Zone.id != zone.id)
        .order_by(*ZONE_ORDER)
    )
    siblings = list(db.scalars(sibling_query).all())

    insert_index = len(siblings)
    if before_zone is not None:
        for i, sibling in enumerate(siblings):
            if sibling.id == before_zone.id:
                insert_index = i
                break
    siblings.insert(insert_index, zone)

    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx

    if old_parent_id != target_parent_id:
        # The session does not autoflush: the query must see that the location left.
        db.flush()
        _normalize_zone_sibling_sort_orders(db, old_parent_id)
    plans.settle()

    db.commit()
    _announce_settled_plans(plans.sites)
    db.refresh(zone)
    _apply_effective_zone_coords(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "move", "id": zone_id})
    return zone


@router.put("/zones/{zone_id}/layout", response_model=ZoneRead)
def update_zone_layout(
    zone_id: int,
    payload: ZoneLayoutUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")

    updates = payload.model_dump(exclude_unset=True)
    plans = PlanKeeper(db, [zone], layout_only=True)
    for key, value in updates.items():
        setattr(zone, key, value)
    plans.settle()
    db.commit()
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "layout_update", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.put("/zones/{zone_id}/floor-plan", response_model=ZoneRead)
def set_zone_floor_plan(
    zone_id: int,
    payload: FloorPlan | None = None,
    file_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> Zone:
    """Set, move or (with a null body) remove the reference image of the map this top-level location is on, or of this floor.

    `file_id` says which image a removal is for."""
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Location not found")
    if zone.parent_id is not None and zone.zone_type != "floor" and payload is not None:
        raise HTTPException(status_code=400, detail="Only a top-level location or a floor has a reference image")
    fallback = default_site(db)
    site_id = effective_site_id(db, zone) or (fallback.id if fallback else None)
    try:
        owner = owner_for_change(db, zone, payload, file_id)
        retired_key = replace_floor_plan(db, owner, payload, site_id=site_id) if owner is not None else None
    except FloorPlanError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    if retired_key:  # the stored file goes only once the change is saved
        StorageService().delete(storage_key=retired_key)
    db.refresh(zone)
    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "floor_plan", "id": zone.id})
    _apply_effective_zone_coords(zone)
    return zone


@router.put("/zones/layout/bulk", response_model=list[ZoneRead])
def bulk_update_zone_layout(
    payload: ZoneLayoutBulkUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    ids = [item.id for item in payload.items]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="A location can only be given once")
    rows = list(db.scalars(select(Zone).where(Zone.id.in_(ids))).all())
    rows_by_id = {row.id: row for row in rows}
    missing = sorted(set(ids) - set(rows_by_id))
    if missing:  # not a silent partial save: the client has to know what was not changed
        raise HTTPException(status_code=404, detail=f"Location not found: {', '.join(str(i) for i in missing)}")

    plans = PlanKeeper(db, rows, layout_only=True)
    for item in payload.items:
        zone = rows_by_id[item.id]
        layout_data = item.model_dump(exclude_unset=True)
        for key, value in layout_data.items():
            if key != "id":
                setattr(zone, key, value)

    plans.settle()
    db.commit()
    for zone in rows:
        db.refresh(zone)
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "layout_bulk_update", "count": len(rows)})
    return rows


@router.post("/zones/layout/batch", response_model=ZoneLayoutBatchResult)
def save_zone_layout_batch(
    payload: ZoneLayoutBatch,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> ZoneLayoutBatchResult:
    """What the layout editor saves: new locations (a new one may be the parent of another new
    one) and layout changes to existing ones, in one transaction with one realtime event."""
    max_code_length = Zone.__table__.columns.code.type.length or 50
    temp_ids = [item.temp_id for item in payload.create]
    if len(set(temp_ids)) != len(temp_ids):
        raise HTTPException(status_code=422, detail="Duplicate temp_id")

    # Codes: required, short enough, unique inside the request and not taken.
    by_lower: dict[str, str] = {}
    duplicates: set[str] = set()
    for item in payload.create:
        code = (item.code or "").strip()
        if not code:
            raise HTTPException(status_code=422, detail="Zone code is required")
        if len(code) > max_code_length:
            raise HTTPException(status_code=422, detail=f"Zone code must be at most {max_code_length} characters")
        if not (item.name or "").strip():
            raise HTTPException(status_code=422, detail="Zone name is required")
        previous = by_lower.get(code.lower())
        if previous is not None:
            duplicates.update({previous, code})
        by_lower[code.lower()] = code
    if duplicates:
        raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": sorted(duplicates, key=str.lower)})
    if by_lower:
        taken = list(db.scalars(select(Zone.code).where(func.lower(Zone.code).in_(list(by_lower)))).all())
        if taken:
            raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": taken})

    update_ids = [item.id for item in payload.update]
    if len(set(update_ids)) != len(update_ids):
        raise HTTPException(status_code=422, detail="A location can only be given once")
    # Before the new ones are there: a new floor does not take the image of one that is raised.
    plans = PlanKeeper(db, list(db.scalars(select(Zone).where(Zone.id.in_(update_ids))).all()), layout_only=True)

    # Parents first: a new location can only be created once the one it sits in exists.
    pending = {item.temp_id: item for item in payload.create}
    created_ids: dict[int, int] = {}
    created: list[Zone] = []
    while pending:
        ready = [item for item in pending.values() if item.parent_ref is None or item.parent_ref >= 0 or item.parent_ref in created_ids]
        if not ready:
            raise HTTPException(status_code=422, detail="A new location is inside one that is not part of the request")
        for item in sorted(ready, key=lambda row: -row.temp_id):
            parent_id = item.parent_ref
            if parent_id is not None and parent_id < 0:
                parent_id = created_ids[parent_id]
            if parent_id is not None and db.get(Zone, parent_id) is None:
                raise HTTPException(status_code=404, detail="Parent location not found")
            if parent_id is not None and item.site_id is not None:
                raise HTTPException(status_code=400, detail="Only a top-level location belongs to a site")
            data = item.model_dump(exclude={"temp_id", "parent_ref"})
            data["code"] = item.code.strip()
            data["name"] = item.name.strip()
            data["parent_id"] = parent_id
            zone = Zone(**data)
            _settle_zone_site(db, zone)
            db.add(zone)
            db.flush()
            created_ids[item.temp_id] = zone.id
            created.append(zone)
            del pending[item.temp_id]

    updated: list[Zone] = []
    for item in payload.update:
        zone = db.get(Zone, item.id)
        if zone is None:
            raise HTTPException(status_code=404, detail=f"Location not found: {item.id}")
        for key, value in item.model_dump(exclude_unset=True).items():
            if key != "id":
                setattr(zone, key, value)
        updated.append(zone)

    try:
        plans.settle()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": []}) from exc
    rows = created + updated
    for zone in rows:
        db.refresh(zone)
    if rows:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "layout_batch", "count": len(rows)})
    _apply_effective_zones(rows)
    return ZoneLayoutBatchResult(
        created=[ZoneLayoutCreated(temp_id=temp, id=real) for temp, real in created_ids.items()],
        zones=rows,
    )

@router.post("/zones/generate-shelves", response_model=list[ZoneRead])
def generate_shelves(
    payload: GenerateShelvesRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    if not payload.rack_ids:
        return []
    child_type = payload.child_type if payload.child_type in ("shelf", "bin") else "shelf"
    naming_format = payload.naming_format if payload.naming_format in ("numeric", "alphabetic") else "numeric"
    parents = list(db.scalars(select(Zone).where(Zone.id.in_(payload.rack_ids))).all())

    existing_children = list(db.scalars(
        select(Zone).where(Zone.parent_id.in_(payload.rack_ids))
    ).all())

    children_by_parent: dict[int, list[Zone]] = {}
    for child in existing_children:
        children_by_parent.setdefault(child.parent_id or 0, []).append(child)

    # Codes are unique across all locations; a shelf made here may have been moved elsewhere.
    used_codes: set[str] = {str(code).lower() for code in db.scalars(select(Zone.code)).all() if code}

    def _alpha_to_index(label: str) -> int:
        result = 0
        for ch in label.upper():
            result = result * 26 + (ord(ch) - 64)
        return result

    def _index_to_alpha(idx: int) -> str:
        parts: list[str] = []
        n = idx
        while n > 0:
            n, rem = divmod(n - 1, 26)
            parts.append(chr(65 + rem))
        return "".join(reversed(parts)) if parts else "A"

    created = []
    for parent in parents:
        parent_type = parent.zone_type or "rack"
        is_horizontal = child_type == "bin" and parent_type == "shelf"
        prefix = (payload.prefix or "").strip()
        code_prefix = f"{parent.code}-{prefix.upper()}" if prefix else parent.code

        siblings = children_by_parent.get(parent.id, [])
        if naming_format == "alphabetic":
            max_label = 0
            for s in siblings:
                sname = (s.name or "").strip()
                if prefix:
                    sname = sname[len(prefix):].strip()
                if sname and sname.isalpha():
                    idx = _alpha_to_index(sname)
                    if idx > max_label:
                        max_label = idx
            start = max_label + 1 if max_label > 0 else 1
        else:
            max_label = 0
            for s in siblings:
                sname = (s.name or "").strip()
                if prefix:
                    sname = sname[len(prefix):].strip()
                if sname.isdigit():
                    n = int(sname)
                    if n > max_label:
                        max_label = n
            start = max_label + 1

        sort_base = max((s.sort_order or 0) for s in siblings) + 1 if siblings else 0

        for i in range(payload.count):
            seq = start + i
            label = _index_to_alpha(seq) if naming_format == "alphabetic" else str(seq)

            if is_horizontal:
                rot = parent.rotation or 0
                rotated = rot in (90, 270)
                if rotated:
                    pos_x = round((parent.pos_x or 0) + ((parent.map_width or 0) - (payload.shelf_width or 0)) / 2)
                    shelf_center_y = (parent.pos_y or 0) + (parent.map_depth or 0) / 2
                    total_visual_h = payload.count * (payload.shelf_width or 0)
                    bin_visual_center_y = shelf_center_y - total_visual_h / 2 + i * (payload.shelf_width or 0) + (payload.shelf_width or 0) / 2
                    pos_y = round(bin_visual_center_y - (payload.shelf_depth or 0) / 2)
                else:
                    total_w = payload.count * (payload.shelf_width or 0)
                    start_edge = (parent.pos_x or 0) + ((parent.map_width or 0) - total_w) / 2
                    pos_x = round(start_edge + i * (payload.shelf_width or 0))
                    pos_y = parent.pos_y or 0
                pos_z = round((parent.pos_z or 0) + (parent.map_height or 0))
            else:
                rack_height = parent.map_height or 200
                child_total = payload.count * payload.shelf_height
                available = max(0, rack_height - child_total)
                gap = available / max(1, payload.count - 1) if payload.count > 1 else available / 2
                pos_x = parent.pos_x
                pos_y = parent.pos_y
                pos_z = round(parent.pos_z or 0) + round(i * (payload.shelf_height + gap))

            base_code = f"{code_prefix}-{label}"
            code = base_code
            suffix = 1
            while code.lower() in used_codes:
                code = f"{base_code}-{suffix}"
                suffix += 1
            used_codes.add(code.lower())

            name = f"{prefix} {label}".strip() if prefix else label
            child = Zone(
                code=code,
                name=name,
                zone_type=child_type,
                parent_id=parent.id,
                is_active=True,
                sort_order=sort_base + i,
                pos_x=pos_x,
                pos_y=pos_y,
                pos_z=pos_z,
                map_width=payload.shelf_width,
                map_depth=payload.shelf_depth,
                map_height=payload.shelf_height,
                rotation=parent.rotation or 0,
            )
            db.add(child)
            created.append(child)
    db.commit()
    for child in created:
        db.refresh(child)
    if created:
        emit_realtime_event("inventory.updated", {"entity": "zone", "action": "children_generated", "child_type": child_type, "count": len(created)})
    _apply_effective_zones(created)
    return created


@router.get("/locations", response_model=list[ZoneRead])
def list_locations(db: Session = Depends(get_db)) -> list[Zone]:
    return list_zones(db)


@router.get("/locations/tree", response_model=list[ZoneTreeRead])
def list_locations_tree(db: Session = Depends(get_db)) -> list[ZoneTreeRead]:
    return list_zones_tree(db)


@router.post("/locations", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def create_location(payload: ZoneCreate, db: Session = Depends(get_db)) -> Zone:
    return create_zone(payload=payload, db=db)


@router.put("/locations/{location_id}", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def update_location(location_id: int, payload: ZoneUpdate, db: Session = Depends(get_db)) -> Zone:
    return update_zone(zone_id=location_id, payload=payload, db=db)


@router.post("/locations/{location_id}/move", response_model=ZoneRead, dependencies=[Depends(require_editor)])
def move_location(location_id: int, payload: ZoneMove, db: Session = Depends(get_db)) -> Zone:
    return move_zone(zone_id=location_id, payload=payload, db=db)


@router.post("/locations/{location_id}/subzones/bulk", response_model=list[ZoneRead])
def create_subzones_bulk(
    location_id: int,
    payload: list[ZoneCreate],
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[Zone]:
    parent = db.get(Zone, location_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Parent location not found")

    max_code_length = Zone.__table__.columns.code.type.length or 50
    created: list[Zone] = []
    # pre-check for conflicting codes to give a friendly 409 response
    requested_codes: list[str] = []
    requested_code_by_lower: dict[str, str] = {}
    duplicate_codes: set[str] = set()
    for item in payload:
        code = (item.code or "").strip()
        if not code:
            raise HTTPException(status_code=422, detail="Zone code is required")
        if len(code) > max_code_length:
            raise HTTPException(status_code=422, detail=f"Zone code must be at most {max_code_length} characters")
        lower_code = code.lower()
        previous = requested_code_by_lower.get(lower_code)
        if previous is not None:
            duplicate_codes.add(previous)
            duplicate_codes.add(code)
        else:
            requested_code_by_lower[lower_code] = code
        requested_codes.append(code)
    if duplicate_codes:
        raise HTTPException(
            status_code=409,
            detail={"message": "Code conflict", "conflicts": sorted(duplicate_codes, key=str.lower)},
        )
    if requested_codes:
        lower_codes = list(requested_code_by_lower.keys())
        existing = list(db.scalars(select(Zone.code).where(func.lower(Zone.code).in_(lower_codes))).all())
        if existing:
            raise HTTPException(status_code=409, detail={"message": "Code conflict", "conflicts": existing})
    for item, code in zip(payload, requested_codes):
        # ensure child uses the provided payload but force the parent assignment
        data = item.model_dump()
        data["code"] = code
        data["parent_id"] = location_id
        data["site_id"] = None
        zone = Zone(**data)
        db.add(zone)
        created.append(zone)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # attempt to extract conflicting codes if possible (Postgres / SQLite messages)
        conflicts: list[str] = []
        try:
            orig = getattr(exc, 'orig', None) or exc
            text = str(orig)

            # Postgres pattern: Key (code)=(abc) already exists.
            matches = re.findall(r"Key \(code\)=\(([^)]+)\)", text)
            if matches:
                conflicts.extend(matches)
            # SQLite pattern: UNIQUE constraint failed: zones.code: abc
            matches = re.findall(r"UNIQUE constraint failed: [^:]+: (.+)$", text)
            if matches:
                conflicts.extend([m.strip() for m in matches])
        except Exception:
            conflicts = []

        detail = {"message": "Code conflict", "conflicts": conflicts} if conflicts else "One or more zone codes conflict with existing entries"
        raise HTTPException(status_code=409, detail=detail) from exc
    except DataError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail="One or more zone values are invalid") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to create subzones") from exc

    # refresh created objects so fields like id are populated
    for zone in created:
        db.refresh(zone)

    emit_realtime_event("inventory.updated", {"entity": "zone", "action": "bulk_create", "count": len(created)})
    return created
