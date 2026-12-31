"""
Tool definitions and execution handlers for the AI assistant.

Tools are defined in OpenAI function-calling format and executed
against the Stockwire database via SQLAlchemy.
"""

import logging
from datetime import date
from functools import partial

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.assistant import job_actions, lookups
from app.assistant.errors import AssistantError
from app.assistant.finders import find_device as _find_device
from app.assistant.finders import find_job as _find_job
from app.assistant.finders import find_product as _find_product
from app.domain.auth.finance_access import FINANCE_ROLES, MONEY_FIELDS, REPORT_MONEY_FIELDS, redact
from app.domain.auth.models import User
from app.domain.customers.models import Company
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.device_status import (
    SCAN_ONLY_STATUSES,
    DeviceStatus,
    DeviceStatusError,
    check_transition,
)
from app.domain.inventory.models import (
    DefectReport,
    Device,
    InventoryCategory,
    Product,
    Site,
    VendorProduct,
)
from app.domain.inventory.movements import set_device_status
from app.domain.jobs.models import JOB_STATUSES, Job, JobRequirement
from app.domain.notifications import events as notification_events
from app.domain.realtime.events import emit_realtime_event

logger = logging.getLogger(__name__)

INTERNAL_ERROR = "Something went wrong in Stockwire. The server log has the details."

PRODUCT_TYPES = ["equipment", "accessory", "consumable", "case", "bundle", "rental"]
# Statuses the assistant may set: every device status except in_use (only scanning
# puts a device out on a job), plus "damaged", which files a defect report, and
# "in_store", the older word for available.
DEVICE_STATUSES = [
    *(status.value for status in DeviceStatus if status not in SCAN_ONLY_STATUSES),
    "damaged",
    "in_store",
]
DEFECT_SEVERITIES = ["low", "medium", "high", "critical"]

WRITE_TOOLS = {
    "update_product_manufacturer",
    "update_product_category",
    "batch_update_manufacturers",
    "add_item_to_job",
    "update_job_manifest",
    "create_customer",
    "update_customer",
    "flag_damaged_device",
    "update_device_status",
    "create_job",
}
# The same roles as for the same change in the app.
EDITOR_ROLES = frozenset({"admin", "manager"})
TOOL_ROLES = {
    **dict.fromkeys(WRITE_TOOLS, EDITOR_ROLES),
    "flag_damaged_device": EDITOR_ROLES | {"warehouse"},
    "get_payback_report": frozenset(FINANCE_ROLES),
}


def may_use(role: str | None, tool: str) -> bool:
    return tool not in TOOL_ROLES or role in TOOL_ROLES[tool]


def hide_amounts(tool: str, result: dict) -> dict:
    """The answer for someone who may not see money."""
    return redact(result, REPORT_MONEY_FIELDS if tool == "get_warehouse_report" else MONEY_FIELDS)


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "check_inventory_stock",
            "description": "Check availability and stock levels for a product. Always use the full product name or SKU code, not just a number.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string", "description": "Full product name or SKU code (e.g. 'Pelican 1510' or 'EVT-001-12345')"},
                },
                "required": ["item_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_date_range_availability",
            "description": "Check a product's minimum available stock across an inclusive date range, accounting for overlapping active jobs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string", "description": "Exact product name or SKU"},
                    "start_date": {"type": "string", "format": "date", "description": "First rental date (inclusive)"},
                    "end_date": {"type": "string", "format": "date", "description": "Last rental date (inclusive)"},
                    "site": {"type": "string", "description": "Optional site name or code: only count that site's stock"},
                },
                "required": ["item_name", "start_date", "end_date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_rental_rates",
            "description": "Get rental pricing for a product. Always use the full product name or SKU code.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string", "description": "Full product name or SKU code (e.g. 'Pelican 1510' or 'EVT-001-12345')"},
                },
                "required": ["item_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_customers",
            "description": "Search for customers or suppliers by name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Name to search for"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "Search products by name, category, or type.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search term"},
                    "category": {"type": "string", "description": "Filter by category name"},
                    "product_type": {"type": "string", "enum": PRODUCT_TYPES, "description": "Filter by product type"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_jobs",
            "description": "Find jobs by customer, venue, description, job code, dates or status. Without dates: the newest first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Part of the job code, customer, venue or description"},
                    "from_date": {"type": "string", "format": "date", "description": "Only jobs that are on this day or later"},
                    "to_date": {"type": "string", "format": "date", "description": "Only jobs that are on this day or earlier"},
                    "status": {"type": "string", "enum": list(JOB_STATUSES), "description": "Filter by job status"},
                    "limit": {"type": "integer", "description": "Max results (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_categories",
            "description": "List all product categories in the inventory tree.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_product_manufacturer",
            "description": "Update the manufacturer for a product.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string", "description": "Full product name or SKU code"},
                    "manufacturer": {"type": "string", "description": "New manufacturer name"},
                },
                "required": ["item_name", "manufacturer"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_product_category",
            "description": "Update the category for a product.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string", "description": "Full product name or SKU code"},
                    "category": {"type": "string", "description": "New category name"},
                },
                "required": ["item_name", "category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "batch_update_manufacturers",
            "description": "Update manufacturer for multiple products at once. Useful for bulk categorization.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_names": {"type": "array", "items": {"type": "string"}, "description": "List of product names or SKUs"},
                    "manufacturer": {"type": "string", "description": "Manufacturer name to set"},
                },
                "required": ["product_names", "manufacturer"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_job_manifest",
            "description": "Inspect job or quote line items, checked-out equipment, cases, and case contents.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_code": {"type": "string", "description": "Exact job code"},
                },
                "required": ["job_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_item_to_job",
            "description": "Add a product line item to a job or quote manifest.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_code": {"type": "string", "description": "Exact job code"},
                    "item_name": {"type": "string", "description": "Exact product name or SKU"},
                    "quantity": {"type": "integer", "minimum": 1, "description": "Required quantity"},
                    "label": {"type": "string", "description": "Optional manifest line label"},
                    "notes": {"type": "string", "description": "Optional notes"},
                },
                "required": ["job_code", "item_name", "quantity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_job_manifest",
            "description": "Update or remove a job manifest line item by requirement ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_code": {"type": "string", "description": "Exact job code"},
                    "requirement_id": {"type": "integer", "description": "Manifest line item ID"},
                    "action": {"type": "string", "enum": ["update", "remove"]},
                    "quantity": {"type": "integer", "minimum": 1, "description": "New required quantity for update"},
                    "label": {"type": "string", "description": "Replacement line label"},
                    "notes": {"type": "string", "description": "Replacement line notes"},
                },
                "required": ["job_code", "requirement_id", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_customer",
            "description": "Create a customer company record with contact and address details.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "email": {"type": "string"},
                    "phone": {"type": "string"},
                    "address": {"type": "string"},
                    "city": {"type": "string"},
                    "postal_code": {"type": "string"},
                    "country": {"type": "string"},
                    "notes": {"type": "string"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_customer",
            "description": "Update a customer's company and contact details.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "email": {"type": "string"},
                    "phone": {"type": "string"},
                    "address": {"type": "string"},
                    "city": {"type": "string"},
                    "postal_code": {"type": "string"},
                    "country": {"type": "string"},
                    "notes": {"type": "string"},
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flag_damaged_device",
            "description": "Report damage to a device by serial number or asset tag and mark it as damaged and under maintenance.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Exact device serial number or asset tag"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "severity": {"type": "string", "enum": DEFECT_SEVERITIES},
                },
                "required": ["identifier", "title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_device_status",
            "description": (
                "Change a device's status by serial number or asset tag. "
                "A device cannot be set out on a job (in_use) this way; only scanning does that."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Exact device serial number or asset tag"},
                    "status": {"type": "string", "enum": DEVICE_STATUSES},
                },
                "required": ["identifier", "status"],
            },
        },
    },
    *lookups.TOOLS,
    *job_actions.TOOLS,
]


def execute_tool(name: str, arguments: dict, db: Session, user: User | None = None) -> dict:
    """Execute a tool call and return the result as a dict. ``user`` is who a new job is made by."""
    handlers = {
        "check_inventory_stock": _check_stock,
        "check_date_range_availability": _check_date_range_availability,
        "get_rental_rates": _get_rates,
        "list_customers": _list_customers,
        "search_products": _search_products,
        "list_jobs": _list_jobs,
        "list_categories": _list_categories,
        "update_product_manufacturer": _update_manufacturer,
        "update_product_category": _update_category,
        "batch_update_manufacturers": _batch_update_manufacturers,
        "get_job_manifest": _get_job_manifest,
        "add_item_to_job": _add_item_to_job,
        "update_job_manifest": _update_job_manifest,
        "create_customer": _create_customer,
        "update_customer": _update_customer,
        "flag_damaged_device": _flag_damaged_device,
        "update_device_status": _update_device_status,
        "create_job": partial(job_actions.create_job, user=user),
        "suggest_replacements": job_actions.suggest_replacements,
        **lookups.HANDLERS,
    }
    handler = handlers.get(name)
    if not handler:
        return {"error": f"Unknown tool: {name}"}
    try:
        return handler(arguments, db)
    except AssistantError as error:
        message = error.message
    except HTTPException as error:
        # From a route that a tool uses, which writes its detail for the user.
        message = error.detail if isinstance(error.detail, str) else INTERNAL_ERROR
    except Exception:  # noqa: BLE001 - tool handlers can fail outside SQLAlchemy.
        logger.exception("Assistant tool %s failed", name)
        message = INTERNAL_ERROR
    try:
        db.rollback()
    except SQLAlchemyError:
        logger.exception("Rollback after assistant tool %s failed", name)
    return {"error": message}


def _check_stock(args: dict, db: Session) -> dict:
    item_name = args.get("item_name", "")
    product = _find_product(item_name, db)
    if not product:
        return {"error": f"Product not found: {item_name}"}
    total_devices = db.scalar(
        select(func.count()).select_from(Device).where(Device.product_id == product.id)
    ) or 0
    in_store_devices = db.scalar(
        select(func.count())
        .select_from(Device)
        .where(
            Device.product_id == product.id,
            Device.status.in_(("available", "reserved", "maintenance")),
        )
    ) or 0
    on_site_devices = db.scalar(
        select(func.count())
        .select_from(Device)
        .where(Device.product_id == product.id, Device.status == "in_use")
    ) or 0
    damaged_devices = db.scalar(
        select(func.count())
        .select_from(Device)
        .where(Device.product_id == product.id, Device.condition == "damaged")
    ) or 0
    return {
        "product_id": product.id,
        "sku": product.sku,
        "name": product.name,
        "total_devices": int(total_devices),
        "in_store_devices": int(in_store_devices),
        "on_site_devices": int(on_site_devices),
        "damaged_devices": int(damaged_devices),
        "available": int(in_store_devices),
        "is_rental": product.is_rental_product,
        "eventory_available": product.eventory_available_qty,
    }


def _check_date_range_availability(args: dict, db: Session) -> dict:
    item_name = str(args.get("item_name") or "")
    product = _find_product(item_name, db)
    if product is None:
        return {"error": f"Product not found: {item_name}"}
    try:
        start_date = date.fromisoformat(str(args.get("start_date") or ""))
        end_date = date.fromisoformat(str(args.get("end_date") or ""))
    except ValueError:
        return {"error": "start_date and end_date must be valid ISO dates (YYYY-MM-DD)"}
    if start_date > end_date:
        return {"error": "start_date must be on or before end_date"}

    site_id = None
    site_name = str(args.get("site") or "").strip()
    if site_name:
        site = db.scalar(
            select(Site).where(
                Site.is_active.is_(True),
                or_(func.lower(Site.name) == site_name.lower(), func.lower(Site.code) == site_name.lower()),
            )
        )
        if site is None:
            return {"error": f"Site not found: {site_name}"}
        site_id = site.id
    availability = calculate_product_availability(
        db, [product.id], start_date, end_date, site_id=site_id
    )[0]
    return {
        **availability,
        "sku": product.sku,
        "name": product.name,
    }


def _get_rates(args: dict, db: Session) -> dict:
    item_name = args.get("item_name", "")
    product = _find_product(item_name, db)
    if not product:
        return {"error": f"Product not found: {item_name}"}
    return {
        "product_id": product.id,
        "sku": product.sku,
        "name": product.name,
        "daily_rate": float(product.daily_rate or 0),
        "replace_cost": float(product.replace_cost or 0),
        "is_rental": product.is_rental_product,
        "rental_price": float(product.rental_price or 0) if product.is_rental_product else None,
    }


def _list_customers(args: dict, db: Session) -> dict:
    query = args.get("query", "")
    q = f"%{query}%"
    customers = db.scalars(
        select(Company).where(
            (Company.name.ilike(q)) | (Company.email.ilike(q))
        ).limit(10)
    ).all()
    return {
        "customers": [
            {"id": c.id, "name": c.name, "email": c.email, "phone": c.phone}
            for c in customers
        ],
        "count": len(customers),
    }


def _search_products(args: dict, db: Session) -> dict:
    query = args.get("query", "")
    category = args.get("category", "")
    product_type = args.get("product_type", "")
    if product_type and product_type not in PRODUCT_TYPES:
        return {"error": f"product_type must be one of: {', '.join(PRODUCT_TYPES)}"}

    stmt = select(Product)
    if query:
        q = f"%{query}%"
        stmt = stmt.where((Product.name.ilike(q)) | (Product.sku.ilike(q)))
    if category:
        stmt = stmt.where(Product.category.ilike(f"%{category}%"))
    if product_type:
        stmt = stmt.where(Product.product_type == product_type)

    products = db.scalars(stmt.limit(10)).all()
    return {
        "products": [
            {
                "id": p.id,
                "sku": p.sku,
                "name": p.name,
                "category": p.category,
                "product_type": p.product_type,
                "daily_rate": float(p.daily_rate or 0),
            }
            for p in products
        ],
        "count": len(products),
    }


def _list_jobs(args: dict, db: Session) -> dict:
    status_filter = args.get("status", "")
    if status_filter and status_filter not in JOB_STATUSES:
        return {"error": f"status must be one of: {', '.join(JOB_STATUSES)}"}
    limit = min(max(int(args.get("limit") or 10), 1), 50)

    first, last = lookups.period(args)
    # A job with one date is on that day only.
    starts, ends = func.coalesce(Job.start_date, Job.end_date), func.coalesce(Job.end_date, Job.start_date)
    stmt = select(Job).order_by(*((starts, Job.id) if first or last else (Job.id.desc(),)))
    if status_filter:
        stmt = stmt.where(Job.status == status_filter)
    if first:
        stmt = stmt.where(ends >= first)
    if last:
        stmt = stmt.where(starts <= last)
    query = str(args.get("query") or "").strip()
    if query:
        columns = (Job.job_code, Job.company_name, Job.venue_name, Job.description)
        stmt = stmt.where(or_(*(column.icontains(query, autoescape=True) for column in columns)))
    stmt = stmt.limit(limit)

    jobs = db.scalars(stmt).all()
    return {
        "jobs": [
            {
                "id": j.id,
                "job_code": j.job_code,
                "status": j.status,
                "start_date": str(j.start_date) if j.start_date else None,
                "end_date": str(j.end_date) if j.end_date else None,
                "company_name": j.company_name,
                "venue_name": j.venue_name,
                "description": (j.description or "")[:200] or None,
            }
            for j in jobs
        ],
        "count": len(jobs),
    }


def _list_categories(args: dict, db: Session) -> dict:
    categories = db.scalars(
        select(InventoryCategory).where(InventoryCategory.is_active.is_(True)).order_by(InventoryCategory.sort_order)
    ).all()

    tree = []
    for cat in categories:
        tree.append({
            "id": cat.id,
            "name": cat.name,
            "parent_id": cat.parent_id,
        })

    return {"categories": tree, "count": len(tree)}


def _update_manufacturer(args: dict, db: Session) -> dict:
    item_name = args.get("item_name", "")
    manufacturer = args.get("manufacturer", "")
    if not item_name or not manufacturer:
        return {"error": "item_name and manufacturer are required"}
    product = _find_product(item_name, db)
    if not product:
        return {"error": f"Product not found: {item_name}"}
    product.manufacturer = manufacturer.strip()
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product.id})
    return {"success": True, "product_id": product.id, "sku": product.sku, "name": product.name, "manufacturer": product.manufacturer}


def _update_category(args: dict, db: Session) -> dict:
    item_name = args.get("item_name", "")
    category = args.get("category", "")
    if not item_name or not category:
        return {"error": "item_name and category are required"}
    product = _find_product(item_name, db)
    if not product:
        return {"error": f"Product not found: {item_name}"}
    product.category = category.strip()
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product.id})
    return {"success": True, "product_id": product.id, "sku": product.sku, "name": product.name, "category": product.category}


def _batch_update_manufacturers(args: dict, db: Session) -> dict:
    product_names = args.get("product_names", [])
    manufacturer = args.get("manufacturer", "")
    if not product_names or not manufacturer:
        return {"error": "product_names and manufacturer are required"}
    results = []
    changed_ids: list[int] = []
    for name in product_names:
        product = _find_product(name, db)
        if product:
            product.manufacturer = manufacturer.strip()
            changed_ids.append(product.id)
            results.append({"sku": product.sku, "name": product.name, "success": True})
        else:
            results.append({"name": name, "success": False, "error": "Not found"})
    db.commit()
    for product_id in changed_ids:
        emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product_id})
    return {"updated": len([r for r in results if r["success"]]), "results": results}


def _get_job_manifest(args: dict, db: Session) -> dict:
    job_code = str(args.get("job_code") or "").strip()
    if not job_code:
        return {"error": "job_code is required"}
    job = _find_job(job_code, db)
    if job is None:
        return {"error": f"Job not found: {job_code}"}

    requirements = db.scalars(
        select(JobRequirement)
        .where(JobRequirement.job_id == job.id)
        .order_by(JobRequirement.id)
    ).all()
    line_items = []
    for requirement in requirements:
        product = db.get(Product, requirement.product_id) if requirement.product_id else None
        vendor_product = (
            db.get(VendorProduct, requirement.vendor_product_id)
            if requirement.vendor_product_id
            else None
        )
        line_items.append(
            {
                "requirement_id": requirement.id,
                "product_id": requirement.product_id,
                "sku": product.sku if product else (vendor_product.sku if vendor_product else None),
                "name": product.name if product else (vendor_product.name if vendor_product else None),
                "product_type": product.product_type if product else None,
                "quantity_required": requirement.quantity_required,
                "quantity_picked": requirement.quantity_picked,
                "label": requirement.label,
                "notes": requirement.notes,
            }
        )

    packed_devices: list[Device] = list(
        db.scalars(select(Device).where(Device.current_job_id == job.id).order_by(Device.id)).all()
    )

    cases_by_id: dict[int, dict] = {}
    packed_equipment = []
    for device in packed_devices:
        product = db.get(Product, device.product_id)
        if product is None:
            continue
        packed_item = {
            "device_id": device.id,
            "asset_tag": device.asset_tag,
            "serial_number": device.serial_number,
            "product_id": product.id,
            "sku": product.sku,
            "name": product.name,
            "product_type": product.product_type,
        }
        if product.product_type == "case":
            contents = db.scalars(
                select(Device).where(Device.case_device_id == device.id).order_by(Device.id)
            ).all()
            case_contents = []
            for content in contents:
                content_product = db.get(Product, content.product_id)
                case_contents.append(
                    {
                        "device_id": content.id,
                        "asset_tag": content.asset_tag,
                        "serial_number": content.serial_number,
                        "product_id": content.product_id,
                        "product_name": (
                            content_product.name if content_product else None
                        ),
                    }
                )
            cases_by_id[device.id] = {
                **packed_item,
                "contents": case_contents,
            }
        else:
            packed_item["case_device_id"] = device.case_device_id
            packed_equipment.append(packed_item)

    return {
        "job": {
            "id": job.id,
            "job_code": job.job_code,
            "status": job.status,
            "start_date": str(job.start_date) if job.start_date else None,
            "end_date": str(job.end_date) if job.end_date else None,
            "company_name": job.company_name,
            "venue_name": job.venue_name,
        },
        "line_items": line_items,
        "cases": list(cases_by_id.values()),
        "packed_equipment": packed_equipment,
    }


def _emit_requirement_change(action: str, requirement_id: int, job_id: int) -> None:
    emit_realtime_event(
        "jobs.updated", {"entity": "requirement", "action": action, "id": requirement_id, "job_id": job_id}
    )


def _add_item_to_job(args: dict, db: Session) -> dict:
    job_code = str(args.get("job_code") or "").strip()
    item_name = str(args.get("item_name") or "").strip()
    quantity = args.get("quantity")
    if not job_code or not item_name:
        return {"error": "job_code and item_name are required"}
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        return {"error": "quantity must be a positive integer"}

    job = _find_job(job_code, db)
    if job is None:
        return {"error": f"Job not found: {job_code}"}
    product = _find_product(item_name, db)
    if product is None:
        return {"error": f"Product not found: {item_name}"}

    requirement = JobRequirement(
        job_id=job.id,
        product_id=product.id,
        quantity_required=quantity,
        label=(str(args.get("label") or "").strip() or None),
        notes=(str(args.get("notes") or "").strip() or None),
    )
    db.add(requirement)
    db.commit()
    _emit_requirement_change("create", requirement.id, job.id)
    db.refresh(requirement)
    return {
        "success": True,
        "job_code": job.job_code,
        "requirement_id": requirement.id,
        "product_id": product.id,
        "sku": product.sku,
        "name": product.name,
        "quantity_required": requirement.quantity_required,
    }


def _update_job_manifest(args: dict, db: Session) -> dict:
    job_code = str(args.get("job_code") or "").strip()
    action = args.get("action")
    requirement_id = args.get("requirement_id")
    if not job_code or action not in {"update", "remove"}:
        return {"error": "job_code and a valid action (update or remove) are required"}
    if isinstance(requirement_id, bool) or not isinstance(requirement_id, int):
        return {"error": "requirement_id must be an integer"}

    job = _find_job(job_code, db)
    if job is None:
        return {"error": f"Job not found: {job_code}"}
    requirement = db.get(JobRequirement, requirement_id)
    if requirement is None or requirement.job_id != job.id:
        return {"error": f"Manifest item {requirement_id} was not found on job {job_code}"}

    if action == "remove":
        db.delete(requirement)
        db.commit()
        _emit_requirement_change("delete", requirement_id, job.id)
        return {"success": True, "action": "remove", "requirement_id": requirement_id}

    updates = False
    if "quantity" in args:
        quantity = args["quantity"]
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            return {"error": "quantity must be a positive integer"}
        requirement.quantity_required = quantity
        updates = True
    for field in ("label", "notes"):
        if field in args:
            value = str(args[field] or "").strip() or None
            setattr(requirement, field, value)
            updates = True
    if not updates:
        return {"error": "Provide quantity, label, or notes to update"}

    db.commit()
    _emit_requirement_change("update", requirement.id, job.id)
    db.refresh(requirement)
    return {
        "success": True,
        "action": "update",
        "job_code": job.job_code,
        "requirement_id": requirement.id,
        "quantity_required": requirement.quantity_required,
        "label": requirement.label,
        "notes": requirement.notes,
    }


def _create_customer(args: dict, db: Session) -> dict:
    name = str(args.get("name") or "").strip()
    if not name:
        return {"error": "name is required"}

    email = str(args.get("email") or "").strip() or None
    if email:
        existing = db.scalar(select(Company).where(func.lower(Company.email) == email.lower()))
        if existing:
            return {
                "error": (
                    f"A customer with email {email} already exists "
                    f"(customer_id: {existing.id}); use update_customer."
                )
            }

    customer = Company(
        name=name,
        email=email,
        phone=(str(args.get("phone") or "").strip() or None),
        address=(str(args.get("address") or "").strip() or None),
        city=(str(args.get("city") or "").strip() or None),
        postal_code=(str(args.get("postal_code") or "").strip() or None),
        country=(str(args.get("country") or "").strip() or None),
        notes=(str(args.get("notes") or "").strip() or None),
        is_customer=True,
    )
    db.add(customer)
    db.commit()
    emit_realtime_event("companies.updated", {"entity": "company", "action": "create", "id": customer.id})
    db.refresh(customer)
    return {
        "success": True,
        "customer_id": customer.id,
        "name": customer.name,
        "email": customer.email,
        "phone": customer.phone,
    }


def _update_customer(args: dict, db: Session) -> dict:
    customer_id = args.get("customer_id")
    if isinstance(customer_id, bool) or not isinstance(customer_id, int):
        return {"error": "customer_id must be an integer"}
    customer = db.get(Company, customer_id)
    if customer is None or not customer.is_customer:
        return {"error": f"Customer not found: {customer_id}"}

    fields = ("name", "email", "phone", "address", "city", "postal_code", "country", "notes")
    changed = False
    for field in fields:
        if field in args:
            value = str(args[field] or "").strip() or None
            if field == "name" and value is None:
                return {"error": "name cannot be empty"}
            setattr(customer, field, value)
            changed = True
    if not changed:
        return {"error": "At least one customer field is required"}

    db.commit()
    emit_realtime_event("companies.updated", {"entity": "company", "action": "update", "id": customer.id})
    db.refresh(customer)
    return {
        "success": True,
        "customer_id": customer.id,
        "name": customer.name,
        "email": customer.email,
        "phone": customer.phone,
    }


def _flag_damaged_device(args: dict, db: Session) -> dict:
    identifier = str(args.get("identifier") or "").strip()
    title = str(args.get("title") or "").strip()
    severity = str(args.get("severity") or "medium").strip().lower()
    if not identifier or not title:
        return {"error": "identifier and title are required"}
    if severity not in DEFECT_SEVERITIES:
        return {"error": f"severity must be one of: {', '.join(DEFECT_SEVERITIES)}"}

    device = _find_device(identifier, db)
    if device is None:
        return {"error": f"Device not found: {identifier}"}
    defect = DefectReport(
        device_id=device.id,
        title=title,
        description=(str(args.get("description") or "").strip() or None),
        status="open",
        severity=severity,
    )
    device.condition = "damaged"
    # A device out on a job stays out until it is scanned in.
    if device.status in (DeviceStatus.AVAILABLE, DeviceStatus.RESERVED, DeviceStatus.QUARANTINE):
        set_device_status(db, device, DeviceStatus.MAINTENANCE)
    db.add(defect)
    db.commit()
    db.refresh(defect)
    emit_realtime_event("inventory.updated", {"entity": "device", "action": "update", "id": device.id})
    notification_events.defect_reported(defect.id)
    return {
        "success": True,
        "defect_report_id": defect.id,
        "device_id": device.id,
        "asset_tag": device.asset_tag,
        "serial_number": device.serial_number,
        "status": device.status,
        "condition": device.condition,
        "severity": defect.severity,
    }


def _update_device_status(args: dict, db: Session) -> dict:
    identifier = str(args.get("identifier") or "").strip()
    state = str(args.get("status") or "").strip().lower()
    if state in ("in_use", "on_site"):
        return {
            "error": "Only scanning can set a device out on a job. Scan the device out to the job instead."
        }
    if not identifier or state not in DEVICE_STATUSES:
        return {"error": f"identifier and status ({', '.join(DEVICE_STATUSES)}) are required"}
    if state == "damaged":
        return _flag_damaged_device(
            {
                "identifier": identifier,
                "title": args.get("title") or "Device marked damaged",
                "description": args.get("description") or "Marked damaged by Stockwire Assistant.",
                "severity": args.get("severity") or "medium",
            },
            db,
        )

    device = _find_device(identifier, db)
    if device is None:
        return {"error": f"Device not found: {identifier}"}
    target = DeviceStatus.AVAILABLE if state == "in_store" else DeviceStatus(state)
    # Same guard as the inventory API: scanning owns a device that is out on a job.
    if target != device.status and device.current_job_id is not None:
        return {"error": f"{device.asset_tag or device.serial_number} is out on a job; scan it in first"}
    try:
        check_transition(device.status, target)
    except DeviceStatusError as exc:
        return {"error": exc.detail}
    set_device_status(db, device, target)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "device", "action": "update", "id": device.id})
    return {
        "success": True,
        "device_id": device.id,
        "asset_tag": device.asset_tag,
        "serial_number": device.serial_number,
        "status": device.status,
        "condition": device.condition,
    }


def change_subject(name: str, args: dict, db: Session) -> list[str]:
    """What a change is about, in names the user knows, for the question before it is saved.

    Raises AssistantError when there is nothing to change.
    """

    def product(query: object) -> str:
        found = _find_product(str(query or ""), db)
        if found is None:
            raise AssistantError(f"Product not found: {query}")
        return f"{found.name} ({found.sku})"

    if name == "create_job":
        job_actions.dates_of(args)
        if customer_name := str(args.get("customer") or "").strip():
            # The question shows the customer that was found, not only the part of the name that was given.
            args["customer"] = job_actions.find_customer(customer_name, db).name
        return [f"{item.quantity} × {item.product.name} ({item.product.sku})" for item in job_actions.items_of(args, db)]
    if name in ("add_item_to_job", "update_job_manifest"):
        job = _find_job(str(args.get("job_code") or ""), db)
        if job is None:
            raise AssistantError(f"Job not found: {args.get('job_code')}")
        if name == "add_item_to_job":
            return [product(args.get("item_name"))]
        line = db.get(JobRequirement, args.get("requirement_id") or 0)
        if line is None or line.job_id != job.id:
            raise AssistantError(f"Manifest item {args.get('requirement_id')} was not found on job {job.job_code}")
        found = line.product or line.vendor_product
        return [f"{line.quantity_required} × {found.name if found else line.label or line.id}"]
    if name == "batch_update_manufacturers":
        return [product(item) for item in args.get("product_names") or []]
    if name in ("update_product_manufacturer", "update_product_category"):
        return [product(args.get("item_name"))]
    if name == "update_customer":
        customer = db.get(Company, args.get("customer_id") or 0)
        if customer is None or not customer.is_customer:
            raise AssistantError(f"Customer not found: {args.get('customer_id')}")
        return [customer.name]
    if name in ("flag_damaged_device", "update_device_status"):
        device = _find_device(str(args.get("identifier") or ""), db)
        if device is None:
            raise AssistantError(f"Device not found: {args.get('identifier')}")
        return [f"{device.product.name} ({device.asset_tag or device.serial_number})"]
    return []
