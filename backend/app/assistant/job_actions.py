"""Making a job from a conversation, and finding something else to send when a product is short."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assistant.errors import AssistantError
from app.assistant.finders import find_product
from app.assistant.lookups import day, text, tool
from app.domain.auth.models import User
from app.domain.customers.models import Company
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.models import Product
from app.domain.jobs.models import JobRequirement
from app.domain.realtime.events import emit_realtime_event
from app.domain.venues.models import Venue

TOOLS = [
    tool(
        "create_job",
        "Create a draft job, with its equipment. It is also the start of a quote: the quote itself is made on the job's page. The answer says what is short on those dates.",
        {
            "customer": text("Name of an existing customer. Use create_customer first for a new one"),
            "start_date": text("First day", format="date"),
            "end_date": text("Last day", format="date"),
            "description": text("What the job is, such as the name of the event"),
            "venue": text("Name of the venue"),
            "notes": text("Notes"),
            "items": {
                "type": "array",
                "description": "The equipment",
                "items": {
                    "type": "object",
                    "properties": {
                        "item_name": text("Exact product name or SKU"),
                        "quantity": {"type": "integer", "minimum": 1},
                    },
                    "required": ["item_name", "quantity"],
                },
            },
        },
        ("start_date", "end_date"),
    ),
    tool(
        "suggest_replacements",
        "Find products of the same category that are free on the dates, for when a product is short.",
        {
            "item_name": text("Exact product name or SKU of what is short"),
            "quantity": {"type": "integer", "minimum": 1, "description": "How many are needed"},
            "start_date": text("First day (inclusive)", format="date"),
            "end_date": text("Last day (inclusive)", format="date"),
        },
        ("item_name", "quantity", "start_date", "end_date"),
    ),
]


@dataclass(frozen=True)
class Item:
    product: Product
    quantity: int


def _quantity(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise AssistantError("quantity must be a positive integer")
    return value


def items_of(args: dict, db: Session) -> list[Item]:
    items = []
    for row in args.get("items") or []:
        if not isinstance(row, dict):
            raise AssistantError("Each item needs item_name and quantity")
        name = str(row.get("item_name") or "")
        product = find_product(name, db)
        if product is None:
            raise AssistantError(f"Product not found: {name}")
        items.append(Item(product, _quantity(row.get("quantity"))))
    return items


def dates_of(args: dict):
    start, end = day(args, "start_date"), day(args, "end_date")
    if start is None or end is None:
        raise AssistantError("start_date and end_date are required")
    if start > end:
        raise AssistantError("start_date must be on or before end_date")
    return start, end


def find_customer(name: str, db: Session) -> Company:
    customers = select(Company).where(Company.is_customer.is_(True)).order_by(Company.name)
    found = db.scalars(customers.where(func.lower(Company.name) == name.lower()).limit(2)).all()
    found = found or db.scalars(customers.where(Company.name.icontains(name, autoescape=True)).limit(6)).all()
    if not found:
        raise AssistantError(f"Customer not found: {name}. Use create_customer first.")
    if len(found) > 1:
        raise AssistantError(f"Several customers match '{name}': {', '.join(company.name for company in found)}")
    return found[0]


def create_job(args: dict, db: Session, user: User | None = None) -> dict:
    # The job router uses much of the app, so it is imported when it is needed.
    from app.domain.jobs import router as jobs
    from app.domain.jobs.schemas import JobCreate

    # Everything is looked up first, so that a mistake doesn't leave half a job.
    start, end = dates_of(args)
    items = items_of(args, db)
    customer_name, venue_name = str(args.get("customer") or "").strip(), str(args.get("venue") or "").strip()
    customer = find_customer(customer_name, db) if customer_name else None
    venue = db.scalar(select(Venue).where(func.lower(Venue.name) == venue_name.lower()).limit(1)) if venue_name else None
    wanted: dict[int, int] = {}
    for item in items:
        wanted[item.product.id] = wanted.get(item.product.id, 0) + item.quantity
    # Without a user, such as over stdio, the change is saved like one made with an API key.
    creator = user or User(id=None, email="assistant", role="admin")
    free = calculate_product_availability(db, list(wanted), start, end, site_id=creator.default_site_id) if wanted else []

    job = jobs.create_job(
        JobCreate(
            job_code=jobs.generate_job_code(db, "JOB-")["job_code"],
            company_id=customer.id if customer else None,
            venue_id=venue.id if venue else None,
            venue_name=venue.name if venue else venue_name or None,
            description=str(args.get("description") or "").strip() or None,
            notes=str(args.get("notes") or "").strip() or None,
            start_date=start,
            end_date=end,
            owner_id=creator.id,
        ),
        db,
        creator,
    )
    db.add_all(JobRequirement(job_id=job.id, product_id=item.product.id, quantity_required=item.quantity) for item in items)
    db.commit()
    if items:
        emit_realtime_event("jobs.updated", {"entity": "requirement", "action": "create", "id": None, "job_id": job.id})
    names = {item.product.id: item.product.name for item in items}
    return {
        "success": True,
        "job_code": job.job_code,
        "status": job.status,
        "page": f"/jobs/{job.id}",
        "company_name": job.company_name,
        "venue_name": job.venue_name,
        "items": len(items),
        "short": [
            {"item": names[row["product_id"]], "needed": wanted[row["product_id"]], "available": row["available_quantity"]}
            for row in free
            if row["available_quantity"] < wanted[row["product_id"]]
        ],
    }


def suggest_replacements(args: dict, db: Session) -> dict:
    start, end = dates_of(args)
    quantity = _quantity(args.get("quantity"))
    product = find_product(str(args.get("item_name") or ""), db)
    if product is None:
        return {"error": f"Product not found: {args.get('item_name')}"}
    if not product.category:
        return {"error": f"{product.name} has no category, so there is nothing to compare it with"}
    others = db.scalars(
        select(Product)
        .where(Product.id != product.id, Product.category == product.category, Product.product_type == product.product_type)
        .order_by(Product.name)
    ).all()
    free = {
        row["product_id"]: row["available_quantity"]
        for row in calculate_product_availability(db, [product.id, *(other.id for other in others)], start, end)
    }
    options = [other for other in others if free[other.id] > 0]
    # First what is enough on its own, and among those the closest in price.
    price = float(product.daily_rate or 0)
    options.sort(key=lambda other: (free[other.id] < quantity, abs(float(other.daily_rate or 0) - price)))
    return {
        "item": product.name,
        "available": free[product.id],
        "category": product.category,
        "replacements": [
            {
                "name": other.name,
                "sku": other.sku,
                "manufacturer": other.manufacturer,
                "available": free[other.id],
                "enough": free[other.id] >= quantity,
                "daily_rate": float(other.daily_rate or 0),
            }
            for other in options[:8]
        ],
    }
