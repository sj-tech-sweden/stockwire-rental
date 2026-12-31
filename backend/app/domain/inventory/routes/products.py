"""Products: list, create, update, clone, availability, accessories and components."""

import json
from collections import defaultdict
from collections.abc import Collection
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import Integer, cast, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.pagination import PaginatedResponse, PaginationParams, paginate_query
from app.db.session import get_db
from app.domain.audit.service import record_activity
from app.domain.auth.deps import get_current_user, require_admin, require_editor
from app.domain.auth.models import User
from app.domain.cases.settings import get_date_buffers
from app.domain.crew.models import CrewMember
from app.domain.crew.schemas import to_crew_summary
from app.domain.custom_fields.models import CustomFieldDefinition, CustomFieldValue
from app.domain.customers.models import Company
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    record_change,
)
from app.domain.integrations.links import linked_to
from app.domain.inventory import bulk_stock
from app.domain.inventory.availability import (
    JobNeed,
    accepted_subrentals,
    availability_by_site,
    available_for_jobs,
)
from app.domain.inventory.inventory_rules import (
    _descendant_category_ids,
    _generate_next_product_sku,
    _refuse_product_out_on_jobs,
    _resolve_tracking_mode_or_error,
    _validate_product_type,
)
from app.domain.inventory.models import (
    Device,
    InventoryCategory,
    Product,
    ProductAccessory,
    ProductComponent,
    ProductSupplier,
    Site,
    VendorProduct,
)
from app.domain.inventory.product_models import choose_for_products, delete_stored, forget_models
from app.domain.inventory.scan_errors import ScanError
from app.domain.inventory.schemas import (
    BulkDeleteRequest,
    BulkOperationResult,
    CloneProduct,
    EventoryRentalSuggestion,
    OtherSiteHint,
    ProductAccessoryRead,
    ProductAccessoryUpsertRequest,
    ProductAvailabilityRead,
    ProductBulkUpdateRequest,
    ProductComponentRead,
    ProductComponentUpsertRequest,
    ProductCreate,
    ProductRead,
    ProductSupplierRead,
    ProductUpdate,
    RentalShortageRead,
    SiteAvailabilityRead,
    VendorProductLinkRead,
)
from app.domain.inventory.serializers import (
    _calculate_product_availability,
    _to_product_accessory_read,
    _to_product_component_read,
    _to_product_read,
)
from app.domain.inventory.sites import default_site, is_multi_site
from app.domain.jobs.models import Job, JobRequirement
from app.domain.purchasing.service import (
    _best_vendor_catalog_match,
)
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


CABLE_SPEC_KEYS = ["cable_type", "connector_a", "connector_b", "length_m", "cable_area_mm2", "is_balanced"]


@router.post("/products/specs/migrate-cable-custom-fields", summary="Migrate cable custom fields into the specs JSON column")
def migrate_cable_custom_fields_to_specs(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    """Move the shipped cable custom-field values onto each product's ``specs``
    JSON column (grouped), then deactivate the old cable custom-field
    definitions so they are no longer shown as ad-hoc custom fields."""
    defs = (
        db.execute(
            select(CustomFieldDefinition).where(
                CustomFieldDefinition.entity_type == "product",
                CustomFieldDefinition.key.in_(CABLE_SPEC_KEYS),
            )
        )
        .scalars()
        .all()
    )
    if not defs:
        return {"migrated_products": 0, "deactivated_definitions": 0, "note": "no cable definitions found"}

    def_key_type = {d.key: d.value_type for d in defs}
    def_id_to_key = {d.id: d.key for d in defs}
    def_ids = list(def_id_to_key.keys())

    values = (
        db.execute(
            select(CustomFieldValue).where(
                CustomFieldValue.entity_type == "product",
                CustomFieldValue.field_definition_id.in_(def_ids),
            )
        )
        .scalars()
        .all()
    )

    # Group values by product id, coercing to the spec value type.
    by_product: dict[int, dict[str, Any]] = defaultdict(dict)
    for v in values:
        key = def_id_to_key.get(v.field_definition_id)
        if not key or v.value_text is None:
            continue
        raw = v.value_text
        if def_key_type.get(key) == "number":
            try:
                raw = float(raw)
            except (TypeError, ValueError):
                continue
        elif def_key_type.get(key) == "boolean":
            raw = str(raw).strip().lower() in ("true", "1", "yes", "y")
        by_product[v.entity_id][key] = raw

    migrated = 0
    for product_id, spec_updates in by_product.items():
        product = db.get(Product, product_id)
        if not product:
            continue
        specs = dict(product.specs or {})
        changed = False
        for k, val in spec_updates.items():
            if specs.get(k) != val:
                specs[k] = val
                changed = True
        if changed:
            product.specs = specs
            migrated += 1

    db.flush()

    for d in defs:
        d.is_active = False
    db.flush()

    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": None})
    return {
        "migrated_products": migrated,
        "deactivated_definitions": len(defs),
        "migrated_keys": CABLE_SPEC_KEYS,
    }


@router.get("/products", response_model=PaginatedResponse[ProductRead])
def list_products(
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
    search: str | None = Query(None, description="Filter by product name or SKU"),
    exclude_rental: bool = Query(False, description="Exclude rental products from the result"),
    brand: str | None = Query(None, description="Filter by brand (exact, case-insensitive)"),
    manufacturer: str | None = Query(None, description="Filter by manufacturer (exact, case-insensitive)"),
    category: str | None = Query(None, description="Filter by category (exact)"),
    category_id: int | None = Query(None, description="Filter by product category tree node id (includes descendants)"),
    min_inputs: int | None = Query(None, description="Minimum mixer input count (from specs.inputs)"),
    min_outputs: int | None = Query(None, description="Minimum mixer output/bus count (from specs.outputs)"),
    mixer_architecture: str | None = Query(None, description="Filter by mixer architecture (from specs.mixer.architecture)"),
    min_bus_slots: int | None = Query(None, description="Minimum bus-pool slot count (from specs.mixer.bus_pool.total_slots)"),
    owner_crew_id: int | None = Query(None, description="Filter by default owner (crew member)"),
    ids: str | None = Query(None, description="Comma-separated product ids; refresh only these products"),
) -> PaginatedResponse[ProductRead]:
    stmt = select(Product)
    if ids:
        id_list = [int(part) for part in ids.split(",") if part.strip().isdigit()][:500]
        stmt = stmt.where(Product.id.in_(id_list))
    if exclude_rental:
        stmt = stmt.where(Product.is_rental_product.is_(False))
    if owner_crew_id is not None:
        stmt = stmt.where(Product.owner_crew_id == owner_crew_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.sku.ilike(like)))
    if brand:
        stmt = stmt.where(func.lower(Product.brand) == brand.strip().lower())
    if manufacturer:
        stmt = stmt.where(func.lower(Product.manufacturer) == manufacturer.strip().lower())
    if category:
        stmt = stmt.where(Product.category == category)
    if category_id is not None:
        ids = _descendant_category_ids(db, category_id)
        stmt = stmt.where(Product.category_id.in_(ids))
    # Mixer / stagebox I/O suggestion filters (Stagewire): compare against specs
    # JSON counts, accepting either the mixer keys (inputs/outputs) or the
    # stagebox keys (sb_inputs/sb_outputs).
    if min_inputs is not None:
        inputs_expr = cast(
            func.coalesce(Product.specs["inputs"].as_string(), Product.specs["sb_inputs"].as_string()),
            Integer,
        )
        stmt = stmt.where(inputs_expr >= min_inputs)
    if min_outputs is not None:
        outputs_expr = cast(
            func.coalesce(Product.specs["outputs"].as_string(), Product.specs["sb_outputs"].as_string()),
            Integer,
        )
        stmt = stmt.where(outputs_expr >= min_outputs)
    # Digital-console mixer filters (Stagewire): compare against the structured
    # specs.mixer block, which is optional. Products without a mixer block are
    # excluded by these filters (NULL never satisfies an equality / >= check).
    if mixer_architecture is not None:
        arch_expr = func.lower(Product.specs["mixer"]["architecture"].as_string())
        stmt = stmt.where(arch_expr == mixer_architecture.strip().lower())
    if min_bus_slots is not None:
        slots_expr = cast(Product.specs["mixer"]["bus_pool"]["total_slots"].as_string(), Integer)
        stmt = stmt.where(slots_expr >= min_bus_slots)
    stmt = stmt.order_by(Product.id)
    products, total = paginate_query(db, stmt, pagination.skip, pagination.limit)
    if not products:
        return PaginatedResponse(items=[], total=total, skip=pagination.skip, limit=pagination.limit, has_more=False)

    product_ids = [p.id for p in products]

    # Batch-load device counts per product in a single query
    device_count_rows = db.execute(
        select(
            Device.product_id,
            func.count().label("total"),
            func.count().filter(Device.status.in_(["available", "reserved", "maintenance"])).label("in_store"),
            func.count().filter(Device.status == "in_use").label("on_site"),
            func.count().filter(Device.condition == "damaged").label("damaged"),
        )
        .where(Device.product_id.in_(product_ids))
        .group_by(Device.product_id)
    ).all()
    device_counts = {row.product_id: row for row in device_count_rows}
    bulk_ids = [product.id for product in products if bulk_stock.is_bulk(product)]
    bulk_on_hand = bulk_stock.total_on_hand(db, bulk_ids)
    bulk_out = bulk_stock.out_totals(db, bulk_ids)
    bulk_packed = bulk_stock.packed_totals(db, bulk_ids)
    stock_owners = bulk_stock.own_owners(db, bulk_ids)
    owner_ids = {product.owner_crew_id for product in products if product.owner_crew_id is not None}
    owner_ids.update(owner_id for ids in stock_owners.values() for owner_id in ids)
    owners = {
        member.id: to_crew_summary(member)
        for member in db.scalars(select(CrewMember).where(CrewMember.id.in_(owner_ids))).all()
    } if owner_ids else {}

    # Batch-load all accessories
    all_accessories = list(db.scalars(
        select(ProductAccessory)
        .where(ProductAccessory.parent_product_id.in_(product_ids))
        .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
    ).all())
    accessories_by_product: dict[int, list[ProductAccessory]] = {}
    for acc in all_accessories:
        accessories_by_product.setdefault(acc.parent_product_id, []).append(acc)

    # Batch-load all components
    all_components = list(db.scalars(
        select(ProductComponent)
        .where(ProductComponent.parent_product_id.in_(product_ids))
        .order_by(ProductComponent.id)
    ).all())
    components_by_product: dict[int, list[ProductComponent]] = {}
    for comp in all_components:
        components_by_product.setdefault(comp.parent_product_id, []).append(comp)

    # Batch-load all supplier links
    all_supplier_rows = list(db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id.in_(product_ids))
    ).all())
    suppliers_by_product: dict[int, list[ProductSupplier]] = {}
    for sr in all_supplier_rows:
        suppliers_by_product.setdefault(sr.product_id, []).append(sr)

    # Pre-fetch all referenced products (for accessories/components)
    ref_product_ids = set()
    for acc in all_accessories:
        ref_product_ids.add(acc.accessory_product_id)
    for comp in all_components:
        ref_product_ids.add(comp.component_product_id)
    product_cache: dict[int, Product] = {}
    if ref_product_ids:
        ref_products = db.scalars(select(Product).where(Product.id.in_(ref_product_ids))).all()
        product_cache = {p.id: p for p in ref_products}

    # Pre-fetch all referenced companies (for suppliers)
    supplier_ids = {sr.supplier_id for sr in all_supplier_rows if sr.supplier_id}
    company_cache: dict[int, Company] = {}
    if supplier_ids:
        companies = db.scalars(select(Company).where(Company.id.in_(supplier_ids))).all()
        company_cache = {c.id: c for c in companies}

    # Pre-fetch referenced vendor catalog items (for supplier links)
    vendor_product_ids = {sr.vendor_product_id for sr in all_supplier_rows if sr.vendor_product_id}
    vendor_product_cache: dict[int, VendorProduct] = {}
    if vendor_product_ids:
        vps = db.scalars(select(VendorProduct).where(VendorProduct.id.in_(vendor_product_ids))).all()
        vendor_product_cache = {v.id: v for v in vps}

    results = []
    for product in products:
        counts = device_counts.get(product.id)
        accessories = accessories_by_product.get(product.id, [])
        components = components_by_product.get(product.id, [])
        supplier_rows = suppliers_by_product.get(product.id, [])

        eventory_packlists: list[dict[str, object]] = []
        if product.eventory_packlists_json:
            try:
                parsed = json.loads(product.eventory_packlists_json)
                if isinstance(parsed, list):
                    eventory_packlists = [item for item in parsed if isinstance(item, dict)]
            except Exception:
                eventory_packlists = []

        suppliers_list = []
        for sr in supplier_rows:
            sup = company_cache.get(sr.supplier_id)
            vp = vendor_product_cache.get(sr.vendor_product_id) if sr.vendor_product_id else None
            suppliers_list.append(ProductSupplierRead(
                id=sr.id,
                product_id=sr.product_id,
                supplier_id=sr.supplier_id,
                supplier_name=sup.name if sup else None,
                vendor_product_id=sr.vendor_product_id,
                vendor_product=VendorProductLinkRead.model_validate(vp) if vp else None,
                is_primary=sr.is_primary,
                lead_time_days=sr.lead_time_days,
                unit_cost=sr.unit_cost,
                notes=sr.notes,
                created_at=sr.created_at,
            ))

        results.append(ProductRead.model_validate({
            "id": product.id,
            "sku": product.sku,
            "name": product.name,
            "category": product.category,
            "category_id": product.category_id,
            "brand": product.brand,
            "manufacturer": product.manufacturer,
            "product_type": product.product_type,
            "tracking_mode": product.tracking_mode or "serialized",
            "inspect_on_return": bool(product.inspect_on_return),
            "is_public": product.is_public,
            "is_rental_product": product.is_rental_product,
            "supplier_name": product.supplier_name,
            "rental_price": product.rental_price,
            "external_source": product.external_source,
            "external_reference": product.external_reference,
            "weight_kg": product.weight_kg,
            "height_cm": product.height_cm,
            "width_cm": product.width_cm,
            "depth_cm": product.depth_cm,
            "specs": product.specs,
            "maintenance_interval_days": product.maintenance_interval_days,
            "power_consumption_watts": product.power_consumption_watts,
            "daily_rate": product.daily_rate,
            "replace_cost": product.replace_cost,
            "eventory_available_qty": product.eventory_available_qty,
            "created_at": product.created_at,
            "total_devices": int(counts.total) if counts else 0,
            "in_store_devices": int(counts.in_store) if counts else 0,
            "on_site_devices": int(counts.on_site) if counts else 0,
            "damaged_devices": int(counts.damaged) if counts else 0,
            "on_hand_quantity": bulk_on_hand.get(product.id, 0),
            "out_quantity": bulk_out.get(product.id, 0),
            "packed_quantity": bulk_packed.get(product.id, 0),
            "eventory_packlists": eventory_packlists,
            "accessories": [_to_product_accessory_read(db, row, product_cache) for row in accessories],
            "components": [_to_product_component_read(db, row, product_cache) for row in components],
            "suppliers": suppliers_list,
            "owner_crew_id": product.owner_crew_id,
            "owner": owners.get(product.owner_crew_id),
            "stock_owners": [owners[owner_id] for owner_id in stock_owners.get(product.id, [])],
        }))

    return PaginatedResponse(
        items=results,
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
        has_more=(pagination.skip + pagination.limit) < total,
    )


@router.get("/products/generate-sku")
def generate_product_sku(db: Session = Depends(get_db), prefix: str = "PRD-") -> dict[str, str]:
    cleaned_prefix = (prefix or "PRD-").strip()
    if not cleaned_prefix:
        cleaned_prefix = "PRD-"
    if len(cleaned_prefix) > 20:
        raise HTTPException(status_code=400, detail="Prefix is too long")
    return {"sku": _generate_next_product_sku(db, cleaned_prefix)}


@router.get("/products/{product_id}/purchase-info")
def product_purchase_info(
    product_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the best purchasable source for a catalog product: its primary
    supplier and the matching vendor catalog item (unit cost + currency).

    Used by the purchase-order builder to prefill a manual line when a user picks
    a product from the catalog.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    suppliers = db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product_id)
    ).all()
    ps = next((s for s in suppliers if s.is_primary), None) or (suppliers[0] if suppliers else None)
    # Prefer any supplier that explicitly links to a vendor catalog item, not
    # just the primary one, so the real price is found even when the linked
    # catalog item sits on a secondary supplier row.
    linked_ps = next((s for s in suppliers if s.vendor_product_id), None)
    if linked_ps is not None and (ps is None or ps.vendor_product_id is None):
        ps = linked_ps

    vps = db.scalars(select(VendorProduct).where(VendorProduct.is_active.is_(True))).all()
    vp = None
    # Prefer the vendor catalog item explicitly linked through ProductSupplier
    # (how scraper-linked products are associated) before falling back to SKU /
    # external reference / name matching.
    if ps and ps.vendor_product_id:
        linked = db.get(VendorProduct, ps.vendor_product_id)
        if linked:
            vp = linked
    if vp is None:
        # Without an explicit supplier link, only inherit a price from a confident
        # SKU / external-reference match — never a coincidental name twin.
        vp = _best_vendor_catalog_match(vps, product, name_match=ps is not None)

    return {
        "product_id": product_id,
        "supplier_id": ps.supplier_id if ps else None,
        "vendor_product_id": vp.id if vp else None,
        "vendor_id": vp.vendor_id if vp else None,
        "unit_cost": vp.unit_cost if vp and vp.unit_cost is not None else (ps.unit_cost if ps else None),
        "currency": vp.currency if vp and vp.currency else None,
        "min_stock_level": product.min_stock_level,
        "min_order_qty": product.min_order_qty,
    }


def _eventory_suggestions(
    product: Product,
    candidates: list[Product],
) -> list[EventoryRentalSuggestion]:
    source_name = " ".join(str(product.name or "").casefold().split())
    source_category = " ".join(str(product.category or "").casefold().split())
    ranked: list[tuple[int, float, Product]] = []
    for candidate in candidates:
        candidate_name = " ".join(str(candidate.name or "").casefold().split())
        candidate_category = " ".join(str(candidate.category or "").casefold().split())
        same_category = bool(source_category and source_category == candidate_category)
        name_similarity = SequenceMatcher(None, source_name, candidate_name).ratio()
        if same_category or name_similarity >= 0.5:
            ranked.append((int(same_category), name_similarity, candidate))

    ranked.sort(key=lambda item: (item[0], item[1], item[2].eventory_available_qty), reverse=True)
    return [
        EventoryRentalSuggestion(
            product_id=candidate.id,
            sku=candidate.sku,
            name=candidate.name,
            category=candidate.category or "",
            available_quantity=max(int(candidate.eventory_available_qty or 0), 0),
            external_reference=candidate.external_reference,
            match_reason="same_category" if same_category else "similar_name",
        )
        for same_category, _, candidate in ranked[:3]
    ]


@router.get("/rental-shortages", response_model=list[RentalShortageRead])
def get_rental_shortages(db: Session = Depends(get_db)) -> list[RentalShortageRead]:
    buffers = get_date_buffers(db)
    pre_days = buffers["pre_days"]
    post_days = buffers["post_days"]
    requirement_rows = db.execute(
        select(Job, JobRequirement, Product)
        .join(JobRequirement, JobRequirement.job_id == Job.id)
        .join(Product, Product.id == JobRequirement.product_id)
        .where(
            Job.status.notin_(["cancelled", "completed"]),
            Job.start_date.is_not(None),
            Job.end_date.is_not(None),
            Product.is_rental_product.is_(False),
        )
        .order_by(Job.start_date, Job.id, Product.name)
    ).all()
    eventory_products = list(db.scalars(
        select(Product)
        .where(
            Product.is_rental_product.is_(True),
            linked_to(Product, "product", "eventory", instance_id=None),
        )
        .order_by(Product.name, Product.id)
    ).all())

    requirements_by_job: dict[int, tuple[Job, dict[int, tuple[Product, int]]]] = {}
    for job, requirement, product in requirement_rows:
        if job.start_date is None or job.end_date is None:
            continue
        job_entry = requirements_by_job.setdefault(job.id, (job, {}))
        existing_product, quantity = job_entry[1].get(product.id, (product, 0))
        job_entry[1][product.id] = (
            existing_product,
            quantity + max(int(requirement.quantity_required or 0), 0),
        )

    fallback = default_site(db)
    fallback_id = fallback.id if fallback is not None else None

    def need(job: Job, product_ids: Collection[int], site_id: int | None) -> JobNeed:
        return JobNeed(
            job_id=job.id,
            product_ids=product_ids,
            start_date=job.start_date - timedelta(days=pre_days),
            end_date=job.end_date + timedelta(days=post_days),
            site_id=site_id,
        )

    entries = list(requirements_by_job.values())
    available = available_for_jobs(
        db, [need(job, list(grouped), job.site_id or fallback_id) for job, grouped in entries], buffers
    )
    subrented = accepted_subrentals(db, list(requirements_by_job))
    short: list[tuple[Job, Product, int, int]] = []
    for job, grouped in entries:
        for product_id, (product, required_quantity) in grouped.items():
            available_quantity = available[job.id][product_id] + subrented.get((job.id, product_id), 0)
            if required_quantity > available_quantity:
                short.append((job, product, required_quantity, available_quantity))

    # What the other sites could send, worked out only for the shortages.
    short_products: dict[int, tuple[Job, set[int]]] = {}
    for job, product, *_ in short:
        short_products.setdefault(job.id, (job, set()))[1].add(product.id)
    elsewhere: list[tuple[Site, dict[int, dict[int, int]]]] = []
    if short and is_multi_site(db):
        sites = db.scalars(
            select(Site).where(Site.is_active.is_(True)).order_by(Site.is_default.desc(), Site.name, Site.id)
        ).all()
        for site in sites:
            needs = [need(job, ids, site.id) for job, ids in short_products.values()]
            elsewhere.append((site, available_for_jobs(db, needs, buffers)))

    suggestions: dict[int, list[EventoryRentalSuggestion]] = {}
    shortages: list[RentalShortageRead] = []
    for job, product, required_quantity, available_quantity in short:
        if product.id not in suggestions:
            suggestions[product.id] = _eventory_suggestions(product, eventory_products)
        shortages.append(
            RentalShortageRead(
                job_id=job.id,
                job_code=job.job_code,
                product_id=product.id,
                sku=product.sku,
                name=product.name,
                category=product.category or "",
                required_quantity=required_quantity,
                available_quantity=available_quantity,
                shortage_quantity=required_quantity - available_quantity,
                start_date=job.start_date,
                end_date=job.end_date,
                buffered_start_date=job.start_date - timedelta(days=pre_days),
                buffered_end_date=job.end_date + timedelta(days=post_days),
                eventory_suggestions=suggestions[product.id],
                other_sites=[
                    OtherSiteHint(
                        site_id=site.id, site_name=site.name, available_quantity=by_job[job.id][product.id]
                    )
                    for site, by_job in elsewhere
                    if site.id != (job.site_id or fallback_id) and by_job[job.id][product.id] > 0
                ],
            )
        )
    return shortages


@router.get("/products/availability")
def get_products_availability(
    product_ids: list[str] = Query(..., description="Product IDs, comma-separated or repeated"),
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    site_id: int | None = Query(None, description="Count only this site's stock and jobs (with more than one site)"),
    db: Session = Depends(get_db),
) -> list[dict[str, int | date]]:
    """Return availability for multiple products over an inclusive date range."""
    parsed_ids: list[int] = []
    seen_ids: set[int] = set()
    for value in product_ids:
        for token in value.split(","):
            token = token.strip()
            if not token.isdecimal():
                raise HTTPException(
                    status_code=422, detail="product_ids must contain positive integers"
                )
            product_id = int(token)
            if product_id < 1 or product_id > 2_147_483_647:
                raise HTTPException(
                    status_code=422, detail="product_ids must contain valid product IDs"
                )
            if product_id not in seen_ids:
                parsed_ids.append(product_id)
                seen_ids.add(product_id)
    if not parsed_ids:
        raise HTTPException(status_code=422, detail="At least one product_id is required")
    return _calculate_product_availability(parsed_ids, start_date, end_date, db, site_id)


@router.get(
    "/products/with-availability",
    response_model=PaginatedResponse[ProductAvailabilityRead],
)
def list_products_with_availability(
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    site_id: int | None = Query(None, description="Count only this site's stock and jobs (with more than one site)"),
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
    search: str | None = Query(None, description="Filter by product name or SKU"),
    exclude_rental: bool = Query(False, description="Exclude rental products from the result"),
    brand: str | None = Query(None, description="Filter by brand (exact, case-insensitive)"),
    manufacturer: str | None = Query(None, description="Filter by manufacturer (exact, case-insensitive)"),
    category: str | None = Query(None, description="Filter by category (exact)"),
    category_id: int | None = Query(None, description="Filter by product category tree node id (includes descendants)"),
    min_inputs: int | None = Query(None, description="Minimum mixer input count (from specs.inputs)"),
    min_outputs: int | None = Query(None, description="Minimum mixer output/bus count (from specs.outputs)"),
) -> PaginatedResponse[ProductAvailabilityRead]:
    """Return a paginated product list with availability for an inclusive date range."""
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")

    products_page = list_products(
        db=db,
        pagination=pagination,
        search=search,
        exclude_rental=exclude_rental,
        brand=brand,
        manufacturer=manufacturer,
        category=category,
        category_id=category_id,
        min_inputs=min_inputs,
        min_outputs=min_outputs,
        # Pass the mixer filters explicitly as None: list_products is also used
        # as an internal helper, where FastAPI's Query(None) defaults would leak
        # the Query object (which is not None) and break the filters below.
        mixer_architecture=None,
        min_bus_slots=None,
        owner_crew_id=None,
        ids=None,
    )
    product_availability = (
        _calculate_product_availability(
            [product.id for product in products_page.items],
            start_date,
            end_date,
            db,
            site_id,
        )
        if products_page.items
        else []
    )
    availability_by_id = {item["product_id"]: item for item in product_availability}

    return PaginatedResponse[ProductAvailabilityRead](
        items=[
            ProductAvailabilityRead.model_validate(
                {**product.model_dump(), **availability_by_id[product.id]}
            )
            for product in products_page.items
        ],
        total=products_page.total,
        skip=products_page.skip,
        limit=products_page.limit,
        has_more=products_page.has_more,
    )


@router.get("/products/{product_id}", response_model=ProductRead)
def get_product(product_id: int, db: Session = Depends(get_db)) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return _to_product_read(db, product)


@router.get("/products/{product_id}/availability")
def get_product_availability(
    product_id: int,
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    site_id: int | None = Query(None, description="Count only this site's stock and jobs (with more than one site)"),
    db: Session = Depends(get_db),
) -> dict[str, int | date]:
    """Return the product's minimum available device quantity for an inclusive date range."""
    return _calculate_product_availability([product_id], start_date, end_date, db, site_id)[0]


@router.get("/products/{product_id}/availability/sites", response_model=list[SiteAvailabilityRead])
def get_product_availability_by_site(
    product_id: int,
    start_date: date = Query(..., description="First rental date (inclusive)"),
    end_date: date = Query(..., description="Last rental date (inclusive)"),
    db: Session = Depends(get_db),
) -> list[dict]:
    """The product's availability at each site, with units on their way to it. Empty with one site."""
    _calculate_product_availability([product_id], start_date, end_date, db)  # validates the product and dates
    return availability_by_site(db, [product_id], start_date, end_date, buffers=get_date_buffers(db)).get(product_id, [])


@router.post("/products", response_model=ProductRead)
def create_product(payload: ProductCreate, db: Session = Depends(get_db), current_user: User = Depends(require_editor)) -> ProductRead:
    data = payload.model_dump()
    _validate_product_type(data.get("product_type"))
    data["tracking_mode"] = _resolve_tracking_mode_or_error(
        db,
        None,
        requested=data.get("tracking_mode"),
        product_type=data.get("product_type"),
        is_rental_product=data.get("is_rental_product"),
    )

    if data.get("category_id") is not None:
        category = db.get(InventoryCategory, data["category_id"])
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        data["category"] = category.name
    product = Product(**data)
    db.add(product)
    db.commit()
    db.refresh(product)
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="product",
        entity_id=product.id,
        action="create",
        message_format="product_created",
        message_params={"sku": product.sku, "name": product.name},
        details={"sku": product.sku, "name": product.name},
    )
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "create", "id": product.id})
    db.commit()
    return _to_product_read(db, product)


# Fields copied verbatim (as-is) from the source product when cloning. Related
# rows (supplier links, accessories, components, required certifications) and
# stock/barcode/external linkage are handled separately or intentionally reset.
_PRODUCT_CLONE_FIELDS = (
    "brand", "manufacturer", "product_type", "tracking_mode", "inspect_on_return", "category", "category_id",
    "is_rental_product", "supplier_name", "rental_price", "weight_kg",
    "height_cm", "width_cm", "depth_cm", "maintenance_interval_days",
    "power_consumption_watts", "daily_rate", "replace_cost", "min_stock_level",
    "min_order_qty", "crew_skills", "crew_certifications", "crew_rate_type",
    "crew_hourly_rate", "is_public",
)

def _generate_unique_product_name(db: Session, base: str) -> str:
    """Return a name derived from `base` that is not already used. Tries
    "{base} (Copy)", then "{base} (Copy-2)", "{base} (Copy-3)", ... so repeated
    clones of the same product get a readable, incrementing suffix."""
    existing = set(db.scalars(select(Product.name)).all())
    candidate = f"{base} (Copy)"
    suffix = 2
    while candidate in existing:
        candidate = f"{base} (Copy-{suffix})"
        suffix += 1
    return candidate


@router.post("/products/{product_id}/clone", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def clone_product(
    product_id: int,
    payload: CloneProduct | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> ProductRead:
    """Create a new product that is a starting point for one similar to an
    existing product. Copies the product *definition* and the `specs` JSON only:
    a fresh unique SKU is auto-generated (the same way a normal new product gets
    one), the name gets a "(Copy)" / "(Copy-2)" ... suffix, stock is reset to
    zero, and barcode / external source & reference are cleared. Related rows
    (supplier links, accessories, components, certifications) are intentionally
    not copied, so the clone starts clean."""
    source = db.get(Product, product_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Product not found")

    data = {field: getattr(source, field) for field in _PRODUCT_CLONE_FIELDS}
    # Deep-copy the structured specs so edits to the clone don't mutate the source.
    if source.specs is not None:
        data["specs"] = json.loads(json.dumps(source.specs))
    # SKU: a brand-new, normally-generated unique value (e.g. "PRD-0042") unless
    # an explicit override is supplied. The clone is a distinct product, so it
    # does not inherit the source SKU.
    data["sku"] = (payload and payload.sku) or _generate_next_product_sku(db, "PRD-")
    # Name: override or "{name} (Copy)" / "{name} (Copy-2)" ...
    data["name"] = (payload and payload.name) or _generate_unique_product_name(db, source.name)
    # Reset stock; clear barcode and external linkage.
    data["eventory_available_qty"] = 0
    data["barcode"] = None

    product = Product(**data)
    db.add(product)
    db.commit()
    db.refresh(product)
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="product",
        entity_id=product.id,
        action="create",
        message_format="product_created",
        message_params={"sku": product.sku, "name": product.name},
        details={"sku": product.sku, "name": product.name, "cloned_from": source.id},
    )
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "create", "id": product.id})
    return _to_product_read(db, product)


@router.put("/products/{product_id}", response_model=ProductRead)
def update_product(product_id: int, payload: ProductUpdate, db: Session = Depends(get_db), current_user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    updates = payload.model_dump(exclude_unset=True)
    before = capture_before(product, updates)
    if "product_type" in updates:
        _validate_product_type(updates.get("product_type"))
    if {"tracking_mode", "product_type", "is_rental_product"} & updates.keys():
        updates["tracking_mode"] = _resolve_tracking_mode_or_error(
            db,
            product,
            requested=updates.get("tracking_mode"),
            product_type=updates.get("product_type"),
            is_rental_product=updates.get("is_rental_product"),
        )

    if "owner_crew_id" in updates and updates["owner_crew_id"] is not None:
        if db.get(CrewMember, updates["owner_crew_id"]) is None:
            raise HTTPException(status_code=404, detail="Owner not found")

    if "category_id" in updates and updates["category_id"] is not None:
        category = db.get(InventoryCategory, updates["category_id"])
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        updates["category"] = category.name

    for key, value in updates.items():
        setattr(product, key, value)

    db.commit()
    db.refresh(product)
    record_change(
        db,
        entity_type="product",
        entity_id=product.id,
        before=before,
        after=capture_before(product, list(before)),
        actor=current_user,
        meta=meta,
    )
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="product",
        entity_id=product.id,
        action="update",
        message_format="product_updated",
        message_params={"sku": product.sku, "name": product.name},
        details={"sku": product.sku, "name": product.name},
    )
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product.id})
    db.commit()
    return _to_product_read(db, product)


@router.post("/products/bulk-update", response_model=BulkOperationResult)
def bulk_update_products(
    payload: ProductBulkUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    updates = payload.patch.model_dump(exclude_unset=True)
    if not updates and payload.product_model is None:
        raise HTTPException(status_code=400, detail="No patch fields provided")

    if "product_type" in updates:
        _validate_product_type(updates.get("product_type"))

    if "owner_crew_id" in updates and updates["owner_crew_id"] is not None:
        if db.get(CrewMember, updates["owner_crew_id"]) is None:
            raise HTTPException(status_code=404, detail="Owner not found")

    if "category_id" in updates and updates["category_id"] is not None:
        category = db.get(InventoryCategory, updates["category_id"])
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        updates["category"] = category.name

    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Product).where(Product.id.in_(ids))).all())
    for row in rows:
        row_updates = dict(updates)
        if {"tracking_mode", "product_type", "is_rental_product"} & updates.keys():
            try:
                row_updates["tracking_mode"] = _resolve_tracking_mode_or_error(
                    db,
                    row,
                    requested=updates.get("tracking_mode"),
                    product_type=updates.get("product_type"),
                    is_rental_product=updates.get("is_rental_product"),
                )
            except ScanError as exc:  # nothing is saved, so say which product is in the way
                raise ScanError(exc.status_code, f"{row.name}: {exc.detail}", exc.code, exc.params) from exc
        for key, value in row_updates.items():
            setattr(row, key, value)

    retired = []
    if payload.product_model is not None:
        retired = choose_for_products(db, [row.id for row in rows], payload.product_model.base_model)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Someone else just changed one of these products, try again") from exc
    delete_stored(retired)
    if rows and updates:
        emit_realtime_event("inventory.updated", {"entity": "product", "action": "bulk_update", "count": len(rows)})
    if rows and payload.product_model is not None:
        emit_realtime_event("inventory.updated", {"entity": "product_model", "action": "bulk_set", "scope": "product", "count": len(rows)})
    return BulkOperationResult(updated=len(rows), skipped=max(len(ids) - len(rows), 0))


@router.post("/products/bulk-delete", response_model=BulkOperationResult)
def bulk_delete_products(
    payload: BulkDeleteRequest,
    delete_linked_devices: bool = Query(False),
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> BulkOperationResult:
    ids = sorted(set(payload.ids))
    rows = list(db.scalars(select(Product).where(Product.id.in_(ids))).all())

    for row in rows:
        _refuse_product_out_on_jobs(db, row)

    deleted = 0
    retired: list[str | None] = []
    skipped = max(len(ids) - len(rows), 0)
    for row in rows:
        linked_devices = db.scalar(select(func.count()).select_from(Device).where(Device.product_id == row.id)) or 0
        if linked_devices > 0:
            if not delete_linked_devices:
                skipped += 1
                continue
            linked_rows = list(db.scalars(select(Device).where(Device.product_id == row.id)).all())
            linked_ids = [linked.id for linked in linked_rows]
            # Clear case_device_id references pointing at these devices to avoid FK constraint violations
            if linked_ids:
                db.execute(
                    Device.__table__.update()
                    .where(Device.case_device_id.in_(linked_ids))
                    .values(case_device_id=None)
                )
            for linked in linked_rows:
                db.delete(linked)
        linked_requirements = list(
            db.scalars(select(JobRequirement).where(JobRequirement.product_id == row.id)).all()
        )
        for requirement in linked_requirements:
            db.delete(requirement)
        retired += forget_models(db, "product", [row.id])
        db.delete(row)
        deleted += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to bulk delete products due to linked records") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to bulk delete products") from exc
    delete_stored(retired)
    if deleted:
        emit_realtime_event("inventory.updated", {"entity": "product", "action": "bulk_delete", "count": deleted})
    return BulkOperationResult(deleted=deleted, skipped=skipped)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int,
    delete_linked_devices: bool = Query(False),
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> None:
    """Delete a single product. By default the request is rejected (409) when the
    product still has linked devices; pass `delete_linked_devices=true` to also
    remove those devices. Mirrors the bulk product delete."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    _refuse_product_out_on_jobs(db, product)
    linked_devices = db.scalar(select(func.count()).select_from(Device).where(Device.product_id == product.id)) or 0
    if linked_devices > 0 and not delete_linked_devices:
        raise HTTPException(
            status_code=409,
            detail="Product has linked devices; pass delete_linked_devices=true to remove it and its devices",
        )

    try:
        if linked_devices > 0:
            linked_rows = list(db.scalars(select(Device).where(Device.product_id == product.id)).all())
            linked_ids = [d.id for d in linked_rows]
            # Clear case_device_id references pointing at these devices to avoid FK violations.
            if linked_ids:
                db.execute(
                    Device.__table__.update()
                    .where(Device.case_device_id.in_(linked_ids))
                    .values(case_device_id=None)
                )
            for linked in linked_rows:
                db.delete(linked)
        # JobRequirement.product_id is ON DELETE CASCADE, so linked requirements
        # are removed automatically when the product is deleted.
        retired = forget_models(db, "product", [product_id])
        db.delete(product)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to delete product due to linked records") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to delete product") from exc
    delete_stored(retired)
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "delete", "id": product_id})


@router.get("/products/{product_id}/accessories", response_model=list[ProductAccessoryRead])
def list_product_accessories(product_id: int, db: Session = Depends(get_db)) -> list[ProductAccessoryRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    links = list(
        db.scalars(
            select(ProductAccessory)
            .where(ProductAccessory.parent_product_id == product_id)
            .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
        ).all()
    )
    return [_to_product_accessory_read(db, link) for link in links]


@router.put("/products/{product_id}/accessories", response_model=list[ProductAccessoryRead])
def upsert_product_accessories(
    product_id: int,
    payload: ProductAccessoryUpsertRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[ProductAccessoryRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    incoming_by_accessory: dict[int, tuple[int, bool]] = {}
    for item in payload.items:
        accessory_id = int(item.accessory_product_id)
        if accessory_id == product_id:
            raise HTTPException(status_code=400, detail="Product cannot reference itself as accessory")
        accessory = db.get(Product, accessory_id)
        if accessory is None:
            raise HTTPException(status_code=404, detail=f"Accessory product not found: {accessory_id}")
        incoming_by_accessory[accessory_id] = (max(int(item.quantity or 1), 1), bool(item.required))

    existing = list(
        db.scalars(select(ProductAccessory).where(ProductAccessory.parent_product_id == product_id)).all()
    )
    existing_by_accessory = {row.accessory_product_id: row for row in existing}

    for accessory_id, (quantity, required) in incoming_by_accessory.items():
        current = existing_by_accessory.get(accessory_id)
        if current is None:
            db.add(
                ProductAccessory(
                    parent_product_id=product_id,
                    accessory_product_id=accessory_id,
                    quantity=quantity,
                    required=required,
                )
            )
            continue
        current.quantity = quantity
        current.required = required

    for row in existing:
        if row.accessory_product_id not in incoming_by_accessory:
            db.delete(row)

    db.commit()
    links = list(
        db.scalars(
            select(ProductAccessory)
            .where(ProductAccessory.parent_product_id == product_id)
            .order_by(ProductAccessory.required.desc(), ProductAccessory.id)
        ).all()
    )
    emit_realtime_event("inventory.updated", {"entity": "product_accessory", "action": "upsert", "product_id": product_id})
    return [_to_product_accessory_read(db, link) for link in links]


@router.get("/products/{product_id}/components", response_model=list[ProductComponentRead])
def list_product_components(product_id: int, db: Session = Depends(get_db)) -> list[ProductComponentRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    links = list(
        db.scalars(
            select(ProductComponent)
            .where(ProductComponent.parent_product_id == product_id)
            .order_by(ProductComponent.id)
        ).all()
    )
    return [_to_product_component_read(db, link) for link in links]


@router.put("/products/{product_id}/components", response_model=list[ProductComponentRead])
def upsert_product_components(
    product_id: int,
    payload: ProductComponentUpsertRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> list[ProductComponentRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    incoming_by_component: dict[int, int] = {}
    for item in payload.items:
        component_id = int(item.component_product_id)
        if component_id == product_id:
            raise HTTPException(status_code=400, detail="Product cannot reference itself as component")
        component = db.get(Product, component_id)
        if component is None:
            raise HTTPException(status_code=404, detail=f"Component product not found: {component_id}")
        incoming_by_component[component_id] = max(int(item.quantity or 1), 1)

    existing = list(
        db.scalars(select(ProductComponent).where(ProductComponent.parent_product_id == product_id)).all()
    )
    existing_by_component = {row.component_product_id: row for row in existing}

    for component_id, quantity in incoming_by_component.items():
        current = existing_by_component.get(component_id)
        if current is None:
            db.add(
                ProductComponent(
                    parent_product_id=product_id,
                    component_product_id=component_id,
                    quantity=quantity,
                )
            )
            continue
        current.quantity = quantity

    for row in existing:
        if row.component_product_id not in incoming_by_component:
            db.delete(row)

    db.commit()
    links = list(
        db.scalars(
            select(ProductComponent)
            .where(ProductComponent.parent_product_id == product_id)
            .order_by(ProductComponent.id)
        ).all()
    )
    emit_realtime_event("inventory.updated", {"entity": "product_component", "action": "upsert", "product_id": product_id})
    return [_to_product_component_read(db, link) for link in links]
