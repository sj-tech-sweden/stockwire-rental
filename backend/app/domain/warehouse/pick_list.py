from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.availability import device_in_site
from app.domain.inventory.device_status import DeviceStatus
from app.domain.inventory.models import Device, Product, StockLevel, Zone
from app.domain.inventory.movements import current_job_by_device
from app.domain.inventory.sites import job_site_id, site_scope
from app.domain.inventory.stock_owners import owner_names, owner_ranks, products_with_owners, real_owner
from app.domain.jobs import prepacking
from app.domain.jobs.models import Job, JobRequirement
from app.domain.warehouse.schemas import (
    PickGroup,
    PickItem,
    PickLightRead,
    PickListRead,
    PickShortage,
)
from app.domain.warehouse_leds import mqtt_client
from app.domain.warehouse_leds.topics import topic_base
from app.domain.warehouse_leds.models import LEDBinMapping, LEDController

# Devices that can go out on a job. Anything else (maintenance, quarantine,
# missing, retired, sold, or already out) is never proposed.
PICKABLE_STATUSES = frozenset({DeviceStatus.AVAILABLE})

ZoneKey = tuple


def _zone_paths(db: Session) -> tuple[dict[int, str], dict[int, ZoneKey]]:
    """Each zone's display path and its walk-order key, from the root down.

    The key sorts siblings by ``sort_order`` and then by map position, so the
    list follows the warehouse layout instead of the zone codes.
    """
    zones = {zone.id: zone for zone in db.scalars(select(Zone)).all()}
    paths: dict[int, str] = {}
    keys: dict[int, ZoneKey] = {}

    def resolve(zone_id: int, seen: frozenset[int] = frozenset()) -> tuple[str, ZoneKey]:
        if zone_id in keys:
            return paths[zone_id], keys[zone_id]
        zone = zones[zone_id]
        own = (zone.sort_order or 0, zone.pos_y or 0, zone.pos_x or 0, zone.id)
        if zone.parent_id in zones and zone.parent_id not in seen:
            parent_path, parent_key = resolve(zone.parent_id, seen | {zone_id})
            path = f"{parent_path} / {zone.name}"
            key = parent_key + (own,)
        else:
            path = zone.name
            key = (own,)
        paths[zone_id] = path
        keys[zone_id] = key
        return path, key

    for zone_id in zones:
        resolve(zone_id)
    return paths, keys


def _walk_key(keys: dict[int, ZoneKey], zone_id: int | None) -> tuple:
    # Unlocated stock goes last so the walk ends with a clear "find this" group.
    return (1, ()) if zone_id is None or zone_id not in keys else (0, keys[zone_id])


def _device_rank(device: Device, case_available: dict[int, bool], keys: dict[int, ZoneKey]) -> tuple:
    in_complete_case = device.case_device_id is not None and case_available.get(device.case_device_id, False)
    return (
        0 if in_complete_case else 1,
        _walk_key(keys, device.location_zone_id),
        float(device.usage_hours or 0),
        device.asset_tag or "",
    )


def build_pick_list(db: Session, job: Job) -> PickListRead:
    paths, keys = _zone_paths(db)
    # With several sites, only the stock of the site that supplies the job is proposed.
    scope = site_scope(db, job_site_id(db, job))

    requirements = db.scalars(
        select(JobRequirement).where(JobRequirement.job_id == job.id).order_by(JobRequirement.id)
    ).all()

    prepacked = prepacking.prepacked_counts(db, [job.id])[job.id]
    open_lines: list[tuple[JobRequirement, Product, int]] = []
    for requirement in requirements:
        product = db.get(Product, requirement.product_id) if requirement.product_id else None
        if product is None:
            continue
        remaining = max(int(requirement.quantity_required or 0) - int(requirement.quantity_picked or 0), 0)
        # What is prepacked needs no picking.
        remaining = max(remaining - prepacked.get(product.id, 0), 0)
        if remaining > 0:
            open_lines.append((requirement, product, remaining))

    serialized_ids = [product.id for _, product, _ in open_lines if product.tracking_mode != "bulk"]
    bulk_ids = [product.id for _, product, _ in open_lines if product.tracking_mode == "bulk"]

    devices_by_product: dict[int, list[Device]] = defaultdict(list)
    packed_in: dict[int, str] = {}
    if serialized_ids:
        candidates = db.scalars(
            select(Device).where(
                Device.product_id.in_(serialized_ids),
                Device.status.in_(sorted(PICKABLE_STATUSES)),
                *([device_in_site(scope)] if scope is not None else []),
            )
        ).all()
        out_on_job = current_job_by_device(db, [device.id for device in candidates]) if candidates else {}
        held = prepacking.held_devices(db, [device.id for device in candidates])
        # Lies in a case that nobody unpacked yet: fine to take, but only when there is no other.
        packed_in = prepacking.packed_in(db, [device.id for device in candidates])
        case_ids = {device.case_device_id for device in candidates if device.case_device_id}
        case_available = {
            case.id: case.status in PICKABLE_STATUSES
            for case in db.scalars(select(Device).where(Device.id.in_(case_ids))).all()
        } if case_ids else {}
        for device in candidates:
            if device.id in out_on_job or device.id in held or (device.condition or "").lower() == "damaged":
                continue
            devices_by_product[device.product_id].append(device)
        for devices in devices_by_product.values():
            devices.sort(key=lambda device: (device.id in packed_in, _device_rank(device, case_available, keys)))

    stock_by_product: dict[int, list[StockLevel]] = defaultdict(list)
    if bulk_ids:
        for level in db.scalars(
            select(StockLevel).where(
                StockLevel.product_id.in_(bulk_ids),
                StockLevel.on_hand > 0,
                *([StockLevel.zone_id.in_(scope.zone_ids)] if scope is not None else []),
            )
        ).all():
            stock_by_product[level.product_id].append(level)
    with_owners = products_with_owners(db, bulk_ids)

    groups: dict[int | None, list[PickItem]] = defaultdict(list)
    shortages: list[PickShortage] = []

    for requirement, product, remaining in open_lines:
        if product.tracking_mode == "bulk":
            stock = stock_by_product.get(product.id, [])
            # Whose units to take is decided as when they are scanned out, then the walk decides where.
            ranks = owner_ranks(db, product, [(level.owner_crew_id, level.on_hand) for level in stock], job)
            names = owner_names(db, ranks) if product.id in with_owners else {}
            levels = sorted(
                stock,
                key=lambda level: (ranks[real_owner(product, level.owner_crew_id)], _walk_key(keys, level.zone_id)),
            )
            left = remaining
            for level in levels:
                if left <= 0:
                    break
                take = min(left, int(level.on_hand))
                owner_id = real_owner(product, level.owner_crew_id) if product.id in with_owners else None
                groups[level.zone_id].append(
                    PickItem(
                        requirement_id=requirement.id,
                        product_id=product.id,
                        product_name=product.name,
                        sku=product.sku,
                        kind="bulk",
                        quantity=take,
                        zone_id=level.zone_id,
                        zone_path=paths.get(level.zone_id),
                        owner_crew_id=owner_id,
                        owner_name=names.get(owner_id),
                    )
                )
                left -= take
            if left > 0:
                shortages.append(PickShortage(requirement_id=requirement.id, product_name=product.name, short=left))
            continue

        chosen = devices_by_product.get(product.id, [])[:remaining]
        for device in chosen:
            groups[device.location_zone_id].append(
                PickItem(
                    requirement_id=requirement.id,
                    product_id=product.id,
                    product_name=product.name,
                    sku=product.sku,
                    kind="device",
                    quantity=1,
                    device_id=device.id,
                    asset_tag=device.asset_tag,
                    zone_id=device.location_zone_id,
                    zone_path=paths.get(device.location_zone_id) if device.location_zone_id else None,
                    packed_in=packed_in.get(device.id) or None,
                    usage_hours=float(device.usage_hours) if device.usage_hours is not None else None,
                )
            )
        if len(chosen) < remaining:
            shortages.append(
                PickShortage(requirement_id=requirement.id, product_name=product.name, short=remaining - len(chosen))
            )

    ordered_zone_ids = sorted(groups, key=lambda zone_id: _walk_key(keys, zone_id))
    pick_groups = [
        PickGroup(zone_id=zone_id, zone_path=paths.get(zone_id) if zone_id is not None else None, items=groups[zone_id])
        for zone_id in ordered_zone_ids
    ]
    flat = [item for group in pick_groups for item in group.items]
    return PickListRead(
        job_id=job.id,
        job_code=job.job_code,
        groups=pick_groups,
        next_item=flat[0] if flat else None,
        shortages=shortages,
    )


def light_next_items(
    db: Session, pick_list: PickListRead, count: int, previous_mapping_ids: list[int]
) -> PickLightRead:
    """Light the bins of the next ``count`` pick items, and switch off the bins
    this user lit before (``previous_mapping_ids``) that are no longer wanted.

    Only bins are changed, never whole controllers: other users may have their
    own bins lit on the same controller. The next item's bin breathes red; the
    items after it stay orange.
    """
    items = [item for group in pick_list.groups for item in group.items][: max(count, 0)]
    next_zone_id = items[0].zone_id if items else None
    zone_order: list[int | None] = list(dict.fromkeys(item.zone_id for item in items))
    zone_paths = {item.zone_id: item.zone_path for item in items}

    plan: list[tuple[LEDController, LEDBinMapping, bool]] = []
    unlit: list[str] = []
    for zone_id in zone_order:
        zone = db.get(Zone, zone_id) if zone_id else None
        mappings = db.scalars(select(LEDBinMapping).where(LEDBinMapping.zone_id == zone_id)).all() if zone else []
        lit_for_zone = False
        for mapping in mappings:
            controller = db.get(LEDController, mapping.controller_id)
            if controller is None or not controller.is_active:
                continue
            plan.append((controller, mapping, mapping.zone_id == next_zone_id))
            lit_for_zone = True
        if not lit_for_zone:
            unlit.append(zone_paths.get(zone_id) or "")

    wanted_ids = {mapping.id for _, mapping, _ in plan}
    notified: set[int] = set()

    previous = db.scalars(select(LEDBinMapping).where(LEDBinMapping.id.in_(previous_mapping_ids))).all() if previous_mapping_ids else []
    for mapping in previous:
        if mapping.id in wanted_ids:
            continue
        controller = db.get(LEDController, mapping.controller_id)
        if controller is None or not controller.is_active:
            continue
        mqtt_client.publish_bin_state(topic_base(db, controller), mapping.id, "off")
        notified.add(controller.id)

    for controller, mapping, is_next in plan:
        mqtt_client.publish_bin_state(
            topic_base(db, controller),
            mapping.id,
            "next" if is_next else "later",
        )
        notified.add(controller.id)

    return PickLightRead(
        lit_bins=len(plan),
        controllers_notified=len(notified),
        unlit_zones=unlit,
        lit_mapping_ids=sorted(wanted_ids),
    )
