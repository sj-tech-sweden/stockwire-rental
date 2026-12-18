"""Server-side data for every widget a paired display can show.

Displays authenticate with their own token and have no user session, so the
inventory, job, crew and LED figures that the in-app widgets read from client
stores are computed here instead. The rules mirror the client helpers in
``frontend/src/utils/warehouse-legacy.js``.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.crew.models import CrewMember
from app.domain.crew.router import _to_crew_member_read
from app.domain.inventory.models import Device, Product
from app.domain.jobs.models import Job
from app.domain.warehouse.models import DashboardPreset
from app.domain.warehouse.schemas import WIDGET_IDS, WidgetLayoutItem
from app.domain.warehouse.service import DEFAULT_LAYOUT

# Offline queue is per browser. The warehouse report widgets show stock values and
# losses, which don't belong on a shared screen, and they load from a user session.
NOT_ON_DISPLAYS = frozenset({"offline_queue", "utilisation", "idle_stock", "shrinkage"})
DISPLAY_WIDGET_IDS = tuple(widget for widget in WIDGET_IDS if widget not in NOT_ON_DISPLAYS)
DEFAULT_PRESET_NAME = "Standard"
CREW_SAMPLE_SIZE = 5
LOW_AVAILABILITY_LIMIT = 8


def default_preset_layout() -> list[dict]:
    return [item for item in DEFAULT_LAYOUT if item["id"] in DISPLAY_WIDGET_IDS]


def normalize_preset_layout(stored: list | None) -> list[dict]:
    """Keep exactly the widgets a preset lists, in its order. Unlisted widgets stay hidden."""
    result: list[dict] = []
    seen: set[str] = set()
    for item in stored or []:
        if not isinstance(item, dict) or item.get("id") not in DISPLAY_WIDGET_IDS or item["id"] in seen:
            continue
        try:
            result.append(WidgetLayoutItem(**item).model_dump(mode="json"))
        except ValueError:
            continue
        seen.add(item["id"])
    return result


def ensure_default_preset(db: Session) -> DashboardPreset:
    preset = db.scalar(select(DashboardPreset).where(DashboardPreset.name == DEFAULT_PRESET_NAME))
    if preset is None:
        preset = db.scalar(select(DashboardPreset).order_by(DashboardPreset.id))
    if preset is None:
        preset = DashboardPreset(name=DEFAULT_PRESET_NAME, layout=default_preset_layout())
        db.add(preset)
        db.flush()
    return preset


def inventory_counts(db: Session) -> dict[str, int]:
    products = db.scalar(select(func.count()).select_from(Product)) or 0
    devices = db.scalar(select(func.count()).select_from(Device)) or 0
    statuses = dict(
        db.execute(select(Device.status, func.count()).group_by(Device.status)).all()
    )
    in_use = int(statuses.get("in_use", 0))
    return {
        "products": int(products),
        "devices": int(devices),
        "checkedOut": in_use,
        "available": int(statuses.get("available", 0)),
        "inUse": in_use,
        "maintenance": int(statuses.get("maintenance", 0)),
    }


def jobs_overview(db: Session) -> dict[str, int]:
    rows = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    counts = {
        "draft": int(rows.get("draft", 0)),
        "confirmed": int(rows.get("confirmed", 0)),
        "inProgress": int(rows.get("in_progress", 0)),
        "completed": int(rows.get("completed", 0)),
    }
    counts["active"] = counts["confirmed"] + counts["inProgress"]
    return counts


def low_availability(db: Session, today: date) -> list[dict]:
    """Products with at most 20% of their operational units available, lowest first."""
    counters: dict[int, dict[str, int]] = defaultdict(lambda: {"total": 0, "available": 0})
    rows = db.execute(
        select(Device.product_id, Device.status, Device.condition, Device.retire_date)
        .where(Device.product_id.is_not(None))
    ).all()
    today_iso = today.isoformat()
    for product_id, status, condition, retire_date in rows:
        retired = retire_date is not None and str(retire_date)[:10] <= today_iso
        if retired or str(condition or "").lower() == "damaged" or str(status or "").lower() == "maintenance":
            continue
        counter = counters[product_id]
        counter["total"] += 1
        if str(status or "").lower() == "available":
            counter["available"] += 1

    candidates = {pid: c for pid, c in counters.items() if c["total"] > 0}
    if not candidates:
        return []
    products = {
        product.id: product
        for product in db.scalars(select(Product).where(Product.id.in_(candidates.keys()))).all()
    }
    items = []
    for product_id, counter in candidates.items():
        threshold = max(1, int(counter["total"] * 0.2))
        if counter["available"] > threshold:
            continue
        product = products.get(product_id)
        items.append(
            {
                "id": product_id,
                "sku": product.sku if product else None,
                "name": product.name if product else None,
                "available": counter["available"],
                "operationalTotal": counter["total"],
                "threshold": threshold,
            }
        )
    items.sort(key=lambda item: (item["available"], item["operationalTotal"], str(item["sku"] or "")))
    return items[:LOW_AVAILABILITY_LIMIT]


def crew_availability(db: Session) -> dict:
    members = list(
        db.scalars(
            select(CrewMember).where(CrewMember.is_active.is_(True)).order_by(CrewMember.id)
        ).all()
    )
    sample = []
    for member in members[:CREW_SAMPLE_SIZE]:
        read = _to_crew_member_read(db, member)
        sample.append(
            {
                "id": read.id,
                "name": read.name,
                "skills": [{"id": skill.id, "name": skill.name} for skill in read.skills],
            }
        )
    return {"total": len(members), "members": sample}


def led_snapshot(db: Session) -> dict:
    from app.domain.warehouse_leds.models import LEDController

    controllers = list(db.scalars(select(LEDController)).all())
    online = sum(1 for controller in controllers if str(controller.status or "") == "online")
    return {"onlineControllers": online, "highlights": []}


def display_extras(db: Session, today: date, show_crew: bool = False) -> dict:
    # Crew names are personal data, so they are only read for displays that opt in.
    return {
        "system_health": "ok",
        "inventory_counts": inventory_counts(db),
        "jobs_overview": jobs_overview(db),
        "low_availability": low_availability(db, today),
        "crew": crew_availability(db) if show_crew else {"hidden": True, "total": 0, "members": []},
        "led": led_snapshot(db),
    }
