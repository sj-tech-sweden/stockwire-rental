"""The reference image to trace over in the 3D layout editor, kept on a site or a top-level location."""

from __future__ import annotations

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.models import Site, Zone
from app.domain.inventory.schemas import FloorPlan
from app.domain.inventory.sites import default_site, effective_site_id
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


# --- Whose image it is ---
# Top-level locations at the same address share a map (frontend/src/utils/map-areas.js), and the image
# is kept on one of them. It belongs to the map: when that location leaves, another one there takes over.


def _words(value: str | None) -> str:
    return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", value or "").lower()).strip()


def _address_key(zone: Zone) -> tuple[str, str, str] | None:
    street = re.sub(r"(\d) (?=[^\W\d_](?![^\W_]))", r"\1", _words(zone.address_line1))
    key = (street, _words(zone.postal_code).replace(" ", ""), _words(zone.city))
    return key if any(key) else None


def _roots(db: Session, site_id: int | None) -> list[Zone]:
    """The top-level locations of a site, oldest first."""
    fallback = default_site(db)
    here = Zone.site_id == site_id
    if fallback is not None and fallback.id == site_id:
        here = here | Zone.site_id.is_(None)
    return list(db.scalars(select(Zone).where(Zone.parent_id.is_(None), here).order_by(Zone.id)).all())


def _on_same_map(zone: Zone, roots: list[Zone]) -> list[Zone]:
    keys = {root.id: _address_key(root) for root in roots}
    if len({key for key in keys.values() if key}) < 2:
        return roots
    return [root for root in roots if keys[root.id] == keys.get(zone.id)]


def has_locations_left(db: Session, site_id: int, leaving: set[int]) -> bool:
    return any(root.id not in leaving for root in _roots(db, site_id))


def map_mates(db: Session, zone: Zone) -> list[Zone]:
    """The other top-level locations on the map of this one."""
    if zone.parent_id is not None:
        return []
    return [root for root in _on_same_map(zone, _roots(db, effective_site_id(db, zone))) if root.id != zone.id]


LANDING_CM = 45  # floors closer than this are one floor of the map, as in building-floors.js


def _root(db: Session, zone: Zone) -> Zone:
    # By parent_id: `zone.parent` still is the old one until a change is committed.
    seen: set[int] = set()
    while zone.parent_id is not None and zone.id not in seen:
        seen.add(zone.id)
        parent = db.get(Zone, zone.parent_id)
        if parent is None:
            break
        zone = parent
    return zone


def _floor_place(db: Session, zone: Zone) -> tuple[int, int] | None:
    """The building a floor is in and its height there; None for what is not a floor in a building."""
    if zone.zone_type != "floor" or zone.parent_id is None:
        return None
    root = _root(db, zone)
    return root.id, (zone.pos_z or 0) - (root.pos_z or 0)


def _same_floor(a: tuple[int, int] | None, b: tuple[int, int] | None) -> bool:
    return a is not None and b is not None and a[0] == b[0] and abs(a[1] - b[1]) <= LANDING_CM


def _floor_mates(db: Session, floor: Zone) -> list[Zone]:
    """The other floors at this height on the same map: they are shown as one. Those in the same building first."""
    root = _root(db, floor)
    roots = {root.id} | {mate.id for mate in map_mates(db, root)}

    def height(zone: Zone) -> int:
        return (zone.pos_z or 0) - (_root(db, zone).pos_z or 0)

    floors = db.scalars(select(Zone).where(Zone.zone_type == "floor", Zone.parent_id.is_not(None))).all()
    # Grouped as levelsOf in building-floors.js does: round the ground and the lowest floor of each level.
    levels: list[tuple[int, list[Zone]]] = [(0, [])]
    for zone in sorted((zone for zone in floors if _root(db, zone).id in roots), key=lambda zone: (height(zone), zone.id)):
        level = next((level for level in levels if abs(level[0] - height(zone)) <= LANDING_CM), None)
        if level is None:
            level = (height(zone), [])
            levels.append(level)
        level[1].append(zone)
    mates = next((zones for _, zones in levels if floor in zones), [])
    return sorted((zone for zone in mates if zone is not floor), key=lambda zone: (_root(db, zone).id != root.id, zone.id))


def sharing(db: Session, zone: Zone) -> list[Zone]:
    """The locations that show the same image as this one."""
    if zone.parent_id is None:
        return map_mates(db, zone)
    return _floor_mates(db, zone) if zone.zone_type == "floor" else []


def settle_site_plans(db: Session) -> list[int]:
    """Give an image that is kept on a site to the location whose map shows it.

    Call it before top-level locations move, get another address or go. The site's image is shown on the map
    of its oldest location, so without this it would end up on the map of another address. Returns the sites.
    """
    settled = []
    for site in db.scalars(select(Site).where(Site.floor_plan.is_not(None))).all():
        roots = _roots(db, site.id)
        if roots and not any(root.floor_plan for root in _on_same_map(roots[0], roots)):
            roots[0].floor_plan, site.floor_plan = site.floor_plan, None
            settled.append(site.id)
    return settled


def hand_over(zone: Zone, mates: list[Zone]) -> bool:
    """Leave the image of a map with the oldest location that stays on it."""
    if not zone.floor_plan or not mates or any(mate.floor_plan for mate in mates):
        return False
    mates[0].floor_plan, zone.floor_plan = zone.floor_plan, None
    return True


class PlanKeeper:
    """Keeps images on their maps and floors while locations change: make it before, call `settle` after."""

    def __init__(self, db: Session, zones: list[Zone], *, layout_only: bool = False):
        self.db = db
        self.sites = [] if layout_only else settle_site_plans(db)  # a layout does not change which map it is on
        self.before = [
            (zone, effective_site_id(db, zone), [(mate, _address_key(mate)) for mate in map_mates(db, zone)], _address_key(zone))
            for zone in zones if zone.floor_plan and zone.parent_id is None and not layout_only
        ]
        self.floors = [
            (zone, _floor_place(db, zone), [(mate, _floor_place(db, mate)) for mate in _floor_mates(db, zone)])
            for zone in zones if zone.floor_plan and _floor_place(db, zone)
        ]

    def settle(self) -> None:
        if not self.before and not self.floors:
            return
        self.db.flush()  # the session does not autoflush, and the queries must see the change
        for zone, site_id, mates, key in self.before:
            moved = zone.parent_id is not None or effective_site_id(self.db, zone) != site_id
            # With only its address filled in, a location keeps its image: that is not leaving an address.
            if not moved and (key is None or _address_key(zone) == key):
                continue
            # Those that were not changed along with it. Together on one map still: nothing to do.
            staying = [
                mate for mate, mate_key in mates
                if mate.parent_id is None and _address_key(mate) == mate_key and effective_site_id(self.db, mate) == site_id
                and (moved or mate_key == key)
            ]
            now = {mate.id for mate in map_mates(self.db, zone)}
            if not any(mate.id in now for mate in staying):
                hand_over(zone, staying)
        for zone, place, mates in self.floors:
            if _floor_place(self.db, zone) == place:
                continue
            now = {mate.id for mate in _floor_mates(self.db, zone)} if _floor_place(self.db, zone) else set()
            staying = [mate for mate, mate_place in mates if _same_floor(_floor_place(self.db, mate), mate_place)]
            if not any(mate.id in now for mate in staying):
                hand_over(zone, staying)


def owner_of_file(db: Session, file_id: int) -> Zone | Site | None:
    for model in (Zone, Site):
        for owner in db.scalars(select(model).where(model.floor_plan.is_not(None))).all():
            if owner.floor_plan.get("file_id") == file_id:
                return owner
    return None


def owner_for_change(db: Session, asked: Site | Zone, payload: FloorPlan | None, removed_file_id: int | None) -> Site | Zone | None:
    """Who a change to an image is for. Another one can have got the image since the change was made, for
    example offline. A removal says which image it means: None when that one is gone already."""
    if payload is None:
        return asked if removed_file_id is None else owner_of_file(db, removed_file_id)
    owner = owner_of_file(db, payload.file_id)
    if owner is None and isinstance(asked, Site) and not asked.floor_plan:
        # A new image for the first map, when a location there has the old one.
        roots = _roots(db, asked.id)
        owner = next((root for root in _on_same_map(roots[0], roots) if root.floor_plan), None) if roots else None
    return owner or asked
