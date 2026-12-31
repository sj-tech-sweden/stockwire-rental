"""What the assistant can look up about devices, repairs, packing, orders, crew and the warehouse."""

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.assistant.errors import AssistantError
from app.assistant.finders import find_job, find_product
from app.domain.crew.models import CrewMember, JobCrewAssignment, JobCrewRequirement
from app.domain.inventory.inventory_rules import RESOLVED_DEFECT_STATUSES
from app.domain.inventory.models import DefectReport, Device, DeviceMaintenance, Product, Site, StockLevel, Zone
from app.domain.inventory.stock_owners import owner_names
from app.domain.jobs.models import Job
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.domain.purchasing.service import OPEN_PO_STATUSES
from app.domain.reports import warehouse

MAX_ROWS = 50
WAREHOUSE_REPORTS = ("utilisation", "idle", "shrinkage", "maintenance")


def tool(name: str, description: str, properties: dict, required: tuple[str, ...] = ()) -> dict:
    parameters = {"type": "object", "properties": properties, "required": list(required)}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


def text(description: str, **more) -> dict:
    return {"type": "string", "description": description, **more}


FROM_DATE = text("First day (inclusive)", format="date")
TO_DATE = text("Last day (inclusive)", format="date")

TOOLS = [
    tool(
        "find_device",
        "Find where a device is: its zone and site, case, job and status. Give a product to see where all of its devices and shelf stock are.",
        {"query": text("Asset tag, serial number or barcode of a device, or a product name or SKU")},
        ("query",),
    ),
    tool(
        "list_defects",
        "List defect reports, the newest first. Only unsolved ones unless include_solved is true.",
        {
            "query": text("Part of the product name, asset tag, serial number or title"),
            "include_solved": {"type": "boolean"},
        },
    ),
    tool(
        "list_maintenance",
        "List planned and ongoing maintenance, the earliest first.",
        {
            "query": text("Part of the product name, asset tag or serial number"),
            "until_date": text("Only what is planned for this day or earlier. Use today for what is due", format="date"),
        },
    ),
    tool(
        "get_packing_status",
        "How far the packing of a job has come, and what is still missing.",
        {"job_code": text("Exact job code")},
        ("job_code",),
    ),
    tool(
        "list_purchase_orders",
        "List purchase orders, the newest first, with what has not been received yet.",
        {
            "query": text("Part of the order number, supplier, or name or SKU of something ordered"),
            "waiting_only": {"type": "boolean", "description": "Only orders with something left to receive"},
        },
    ),
    tool(
        "list_crew",
        "Who works on which jobs, and which roles still need someone. Give a job code, a person or dates.",
        {"job_code": text("Exact job code"), "person": text("Part of a name"), "from_date": FROM_DATE, "to_date": TO_DATE},
    ),
    tool(
        "get_warehouse_report",
        "A report about the stock: utilisation (how much equipment is out), idle (not used for long), shrinkage (lost and found) or maintenance (repairs and defects). Shows the products at the top of the report.",
        {
            "report": text("Which report", enum=list(WAREHOUSE_REPORTS)),
            "from_date": FROM_DATE,
            "to_date": TO_DATE,
            "idle_months": {"type": "integer", "minimum": 1, "maximum": 120, "description": "For idle: months without use"},
        },
        ("report",),
    ),
    tool(
        "get_payback_report",
        "How much of its purchase price the equipment has earned back.",
        {"from_date": FROM_DATE, "to_date": TO_DATE},
    ),
]


def day(args: dict, name: str) -> date | None:
    value = str(args.get(name) or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise AssistantError(f"{name} must be a date as YYYY-MM-DD") from None


def period(args: dict) -> tuple[date | None, date | None]:
    first, last = day(args, "from_date"), day(args, "to_date")
    if first and last and first > last:
        raise AssistantError("from_date must be on or before to_date")
    return first, last


def _place(zone: Zone | None, db: Session) -> dict:
    """The zone with the zones around it, and the site, which is set on the outermost one."""
    names, site_id, seen = [], None, set()
    while zone is not None and zone.id not in seen:
        seen.add(zone.id)
        names.insert(0, zone.name)
        site_id = site_id or zone.site_id
        zone = zone.parent
    site = db.get(Site, site_id) if site_id else None
    return {"zone": " > ".join(names) or None, "site": site.name if site else None}


def _device(device: Device, db: Session) -> dict:
    job = db.get(Job, device.current_job_id) if device.current_job_id else None
    case = device.case_device
    return {
        "asset_tag": device.asset_tag,
        "serial_number": device.serial_number,
        "product": device.product.name,
        "status": device.status,
        "condition": device.condition,
        # A device in a case is where the case is.
        **_place(device.location_zone or (case.location_zone if case else None), db),
        "case": case.asset_tag if case else None,
        "job_code": job.job_code if job else None,
        "job_end_date": job.end_date if job else None,
    }


def find_device(args: dict, db: Session) -> dict:
    query = str(args.get("query") or "").strip()
    if not query:
        return {"error": "query is required"}
    codes = (Device.asset_tag, Device.serial_number, Device.barcode, Device.qr_code, Device.rfid)
    devices = db.scalars(
        select(Device).where(or_(*(func.lower(code) == query.lower() for code in codes))).order_by(Device.id).limit(MAX_ROWS)
    ).all()
    if devices:
        return {"devices": [_device(device, db) for device in devices], "count": len(devices)}

    product = find_product(query, db)
    if product is None:
        return {"error": f"No device or product found: {query}"}
    mine = Device.product_id == product.id
    devices = db.scalars(select(Device).where(mine).order_by(Device.asset_tag).limit(MAX_ROWS)).all()
    shelves = db.scalars(select(StockLevel).where(StockLevel.product_id == product.id, StockLevel.on_hand != 0)).all()
    names = owner_names(db, [shelf.owner_crew_id for shelf in shelves])
    return {
        "product": product.name,
        "sku": product.sku,
        "count": db.scalar(select(func.count()).select_from(Device).where(mine)),
        "devices": [_device(device, db) for device in devices],
        "shelf_stock": [
            {
                **_place(db.get(Zone, shelf.zone_id), db),
                "quantity": shelf.on_hand,
                **({"owner": names.get(shelf.owner_crew_id)} if shelf.owner_crew_id is not None else {}),
            }
            for shelf in shelves
        ],
    }


def _device_matches(query: str, *more):
    columns = (Product.name, Device.asset_tag, Device.serial_number, *more)
    return or_(*(column.icontains(query, autoescape=True) for column in columns))


def list_defects(args: dict, db: Session) -> dict:
    stmt = select(DefectReport).join(DefectReport.device).join(Device.product)
    if not args.get("include_solved"):
        stmt = stmt.where(DefectReport.status.not_in(RESOLVED_DEFECT_STATUSES))
    if query := str(args.get("query") or "").strip():
        stmt = stmt.where(_device_matches(query, DefectReport.title))
    count = db.scalar(select(func.count()).select_from(stmt.subquery()))
    reports = db.scalars(stmt.order_by(DefectReport.id.desc()).limit(MAX_ROWS)).all()
    return {
        "count": count,
        "defects": [
            {
                "id": report.id,
                "title": report.title,
                "description": report.description,
                "severity": report.severity,
                "status": report.status,
                "reported": report.created_at.date(),
                "product": report.device.product.name,
                "asset_tag": report.device.asset_tag,
            }
            for report in reports
        ],
    }


def list_maintenance(args: dict, db: Session) -> dict:
    stmt = (
        select(DeviceMaintenance)
        .join(DeviceMaintenance.device)
        .join(Device.product)
        .where(DeviceMaintenance.status.in_(("scheduled", "in_progress")))
    )
    if until := day(args, "until_date"):
        stmt = stmt.where(DeviceMaintenance.scheduled_date <= until)
    if query := str(args.get("query") or "").strip():
        stmt = stmt.where(_device_matches(query))
    count = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = (DeviceMaintenance.scheduled_date.is_(None), DeviceMaintenance.scheduled_date, DeviceMaintenance.id)
    records = db.scalars(stmt.order_by(*order).limit(MAX_ROWS)).all()
    return {
        "count": count,
        "maintenance": [
            {
                "id": record.id,
                "type": record.maintenance_type,
                "status": record.status,
                "scheduled_date": record.scheduled_date,
                "due_usage_hours": record.due_usage_hours,
                "notes": record.notes,
                "product": record.device.product.name,
                "asset_tag": record.device.asset_tag,
            }
            for record in records
        ],
    }


def get_packing_status(args: dict, db: Session) -> dict:
    job = find_job(str(args.get("job_code") or ""), db)
    if job is None:
        return {"error": f"Job not found: {args.get('job_code')}"}
    needed = packed = 0
    missing = []
    for line in job.requirements:
        needed += line.quantity_required
        picked = min(line.quantity_picked, line.quantity_required)
        packed += picked
        if picked < line.quantity_required:
            item = line.product or line.vendor_product
            left = line.quantity_required - picked
            missing.append({"item": item.name if item else line.label, "left": left, "needed": line.quantity_required})
    return {
        "job_code": job.job_code,
        "status": job.status,
        "start_date": job.start_date,
        "units_needed": needed,
        "units_packed": packed,
        "still_to_pack": missing,
    }


def list_purchase_orders(args: dict, db: Session) -> dict:
    stmt = select(PurchaseOrder)
    if query := str(args.get("query") or "").strip():
        line_matches = or_(*(c.icontains(query, autoescape=True) for c in (PurchaseOrderLine.name, PurchaseOrderLine.sku)))
        stmt = stmt.where(
            or_(
                PurchaseOrder.po_number.icontains(query, autoescape=True),
                PurchaseOrder.supplier_name.icontains(query, autoescape=True),
                PurchaseOrder.lines.any(line_matches),
            )
        )
    if args.get("waiting_only"):
        stmt = stmt.where(
            PurchaseOrder.status.in_(OPEN_PO_STATUSES),
            PurchaseOrder.lines.any(PurchaseOrderLine.received_qty < PurchaseOrderLine.qty),
        )
    count = db.scalar(select(func.count()).select_from(stmt.subquery()))
    orders = db.scalars(stmt.order_by(PurchaseOrder.id.desc()).limit(20)).all()
    return {
        "count": count,
        "purchase_orders": [
            {
                "po_number": order.po_number,
                "supplier": order.supplier_name,
                "status": order.status,
                "order_date": order.order_date.date() if order.order_date else None,
                "expected_delivery_date": order.expected_delivery_date.date() if order.expected_delivery_date else None,
                "total_base": order.total_base,
                "currency": order.report_currency,
                "not_received": [
                    {"item": line.name or line.sku, "left": line.qty - line.received_qty, "ordered": line.qty}
                    for line in order.lines
                    if line.received_qty < line.qty
                ],
            }
            for order in orders
        ],
    }


def list_crew(args: dict, db: Session) -> dict:
    first, last = period(args)
    code, person = str(args.get("job_code") or "").strip(), str(args.get("person") or "").strip().lower()
    if not (code or person or first or last):
        return {"error": "Give a job code, a person or dates"}
    stmt = select(JobCrewRequirement).join(JobCrewRequirement.job)
    starts, ends = func.coalesce(Job.start_date, Job.end_date), func.coalesce(Job.end_date, Job.start_date)
    if code:
        if find_job(code, db) is None:
            return {"error": f"Job not found: {code}"}
        stmt = stmt.where(Job.job_code == code)
    if first:
        stmt = stmt.where(ends >= first)
    if last:
        stmt = stmt.where(starts <= last)
    if person:
        # The name comes from a contact or a user, so it is put together in Python.
        ids = [member.id for member in db.scalars(select(CrewMember)) if person in member.name.lower()]
        if not ids:
            return {"error": f"No crew member found: {person}"}
        stmt = stmt.where(JobCrewRequirement.assignments.any(JobCrewAssignment.crew_member_id.in_(ids)))
    needs = db.scalars(stmt.order_by(starts, JobCrewRequirement.id).limit(MAX_ROWS)).all()
    return {
        "crew": [
            {
                "job_code": need.job.job_code,
                "job_status": need.job.status,
                "start_date": need.job.start_date,
                "end_date": need.job.end_date,
                "role": need.crew_role.name if need.crew_role else need.custom_role_name,
                "people_needed": need.quantity,
                "people": [{"name": one.crew_member.name, "status": one.status} for one in need.assignments],
            }
            for need in needs
        ],
        "count": len(needs),
    }


def _top(report: dict) -> dict:
    """The report without its long lists, which would fill the conversation."""
    shown = {}
    for key, value in report.items():
        if key == "devices" and report.get("products"):
            continue
        shown[key] = value[:20] if isinstance(value, list) else value
        if isinstance(value, list) and len(value) > 20:
            shown[f"{key}_count"] = len(value)
    return shown


def _report_period(args: dict) -> warehouse.Period:
    return warehouse.resolve_period(*period(args))


def get_warehouse_report(args: dict, db: Session) -> dict:
    report = args.get("report")
    if report == "idle":
        months = min(max(int(args.get("idle_months") or warehouse.DEFAULT_IDLE_MONTHS), 1), 120)
        return _top(warehouse.idle_report(db, months=months))
    if report == "utilisation":
        return _top(warehouse.utilisation_report(db, _report_period(args), include_devices=False))
    if report == "maintenance":
        return _top(warehouse.maintenance_report(db, _report_period(args)))
    if report == "shrinkage":
        dates = _report_period(args)
        return _top(warehouse.shrinkage_report(db, dates.date_from, dates.date_to))
    return {"error": f"report must be one of: {', '.join(WAREHOUSE_REPORTS)}"}


def get_payback_report(args: dict, db: Session) -> dict:
    return _top(warehouse.payback_report(db, _report_period(args)))


HANDLERS = {
    "find_device": find_device,
    "list_defects": list_defects,
    "list_maintenance": list_maintenance,
    "get_packing_status": get_packing_status,
    "list_purchase_orders": list_purchase_orders,
    "list_crew": list_crew,
    "get_warehouse_report": get_warehouse_report,
    "get_payback_report": get_payback_report,
}
