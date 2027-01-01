import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import require_admin
from app.domain.auth.models import APIKey
from app.domain.auth.security import hash_api_key, hash_api_key_lookup
from app.domain.cases.settings import get_date_buffers
from app.domain.customers.models import Company
from app.domain.inventory import bulk_stock
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.models import Device, Product
from app.domain.partners.matching import compute_mapping_suggestions
from app.domain.partners.models import PartnerInvite
from app.domain.partners.schemas import (
    AvailabilityItem,
    AvailabilityRequest,
    CatalogProduct,
    CatalogSyncStart,
    CatalogSyncStatus,
    ConnectRequest,
    ConnectResponse,
    InviteCreate,
    InviteRead,
    LinkHealthRead,
    MappingSuggestionsRead,
    PairRequest,
    PartnerAvailabilityRead,
    PairResponse,
)
from app.domain.partners.service import (
    decode_invite,
    encode_invite,
    PartnerRequestError,
    link_status_for_error,
    load_integrations,
    own_instance_name,
    partner_api_base,
    partner_json_request,
    record_link_health,
    upsert_partner_instance,
    url_host,
    validate_partner_url,
)
from app.domain.partners.sync import (
    claim_catalog_sync,
    remote_sku_of,
    run_catalog_sync_in_background,
)
from app.domain.realtime.events import emit_realtime_event

INVITE_TTL = timedelta(hours=24)

# Unauthenticated: the one-time invite token is the credential.
public_router = APIRouter(prefix="/partner", tags=["partner pairing"])
# Callable with a scoped partner key (see PARTNER_KEY_ALLOWED_PREFIXES).
partner_router = APIRouter(prefix="/partner", tags=["partner api"], dependencies=[Depends(require_admin)])
# Admin-only management of this instance's partner links.
links_router = APIRouter(prefix="/partner-links", tags=["partner links"], dependencies=[Depends(require_admin)])


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _create_partner_key(db: Session, label: str) -> tuple[APIKey, str]:
    raw = secrets.token_urlsafe(48)
    key = APIKey(
        name=f"partner:{label[:60]}:{secrets.token_hex(3)}",
        api_key_lookup=hash_api_key_lookup(raw),
        api_key_hash=hash_api_key(raw),
        is_active=True,
        is_admin=True,
        scope="partner",
    )
    db.add(key)
    db.flush()
    return key, raw


def _revoke_key_by_name(db: Session, name: object) -> None:
    if not name:
        return
    old = db.scalar(select(APIKey).where(APIKey.name == str(name)))
    if old is not None:
        old.is_active = False


def _supplier_company(db: Session, name: str) -> Company:
    company = db.scalar(select(Company).where(Company.name == name, Company.is_rental_supplier.is_(True)))
    if company is None:
        company = Company(name=name, is_rental_supplier=True)
        db.add(company)
        db.flush()
    return company


def _emit_partner_changed(instance_id: str) -> None:
    emit_realtime_event("settings.updated", {"entity": "partner", "action": "pair", "id": instance_id})
    emit_realtime_event("auth.updated", {"entity": "api_key", "action": "create", "id": instance_id})


@links_router.post("/invites", response_model=InviteRead)
def create_invite(payload: InviteCreate, db: Session = Depends(get_db)) -> InviteRead:
    api_url = (payload.api_url or settings.api_base_url or "").strip()
    if not api_url:
        raise HTTPException(status_code=422, detail="This instance's public URL is required to create an invite")
    api_url = validate_partner_url(api_url, resolve=False)
    token = secrets.token_urlsafe(32)
    invite = PartnerInvite(token_hash=_token_hash(token), expires_at=datetime.now(UTC) + INVITE_TTL)
    db.add(invite)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "partner", "action": "invite", "id": invite.id})
    return InviteRead(
        code=encode_invite(api_url, token, own_instance_name(db, api_url)),
        expires_at=invite.expires_at,
    )


@public_router.post("/pair", response_model=PairResponse)
def pair(payload: PairRequest, db: Session = Depends(get_db)) -> PairResponse:
    now = datetime.now(UTC)
    claimed = db.execute(
        update(PartnerInvite)
        .where(
            PartnerInvite.token_hash == _token_hash(payload.token),
            PartnerInvite.used_at.is_(None),
            PartnerInvite.expires_at > now,
        )
        .values(used_at=now)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=403, detail="Invalid or expired invite")
    try:
        partner_url = validate_partner_url(payload.api_url)
    except HTTPException:
        db.rollback()
        raise
    name = payload.instance_name.strip()
    company = _supplier_company(db, name)
    _, existing = load_integrations(db)
    host = url_host(partner_url)
    for item in existing["stockwire_instances"]:
        if isinstance(item, dict) and url_host(item.get("api_url")) == host:
            _revoke_key_by_name(db, item.get("inbound_key_name"))
    key, raw_key = _create_partner_key(db, name)
    entry = upsert_partner_instance(
        db,
        {
            "name": name,
            "enabled": True,
            "api_url": partner_url,
            "api_key": payload.api_key,
            "supplier_company_id": company.id,
            "remote_customer_id": None,
            "create_subrent_jobs": True,
            "accept_subrent_jobs": True,
            "inbound_key_name": key.name,
        },
    )
    db.commit()
    _emit_partner_changed(str(entry["id"]))
    return PairResponse(instance_name=own_instance_name(db, ""), api_key=raw_key)


@links_router.post("/connect", response_model=ConnectResponse)
def connect(payload: ConnectRequest, db: Session = Depends(get_db)) -> ConnectResponse:
    invite = decode_invite(payload.code)
    partner_url = validate_partner_url(invite["url"])
    own_url = validate_partner_url(payload.api_url, resolve=False)
    if url_host(own_url) == url_host(partner_url):
        raise HTTPException(status_code=422, detail="Cannot connect an instance to itself")
    own_name = (payload.instance_name or "").strip() or own_instance_name(db, own_url)

    _, existing = load_integrations(db)
    host = url_host(partner_url)
    for item in existing["stockwire_instances"]:
        if isinstance(item, dict) and url_host(item.get("api_url")) == host:
            _revoke_key_by_name(db, item.get("inbound_key_name"))
    key, raw_key = _create_partner_key(db, invite["name"] or host)
    try:
        result = partner_json_request(
            "POST",
            f"{partner_api_base(partner_url)}/partner/pair",
            "",
            {"token": invite["token"], "instance_name": own_name, "api_url": own_url, "api_key": raw_key},
        )
    except HTTPException:
        db.rollback()
        raise
    if not isinstance(result, dict) or not result.get("api_key"):
        db.rollback()
        raise HTTPException(status_code=502, detail="Partner returned an invalid pairing response")

    partner_name = str(result.get("instance_name") or invite["name"] or host).strip()
    company = _supplier_company(db, partner_name)
    entry = upsert_partner_instance(
        db,
        {
            "name": partner_name,
            "enabled": True,
            "api_url": partner_url,
            "api_key": str(result["api_key"]),
            "supplier_company_id": company.id,
            "remote_customer_id": None,
            "create_subrent_jobs": True,
            "accept_subrent_jobs": True,
            "inbound_key_name": key.name,
        },
    )
    db.commit()
    _emit_partner_changed(str(entry["id"]))
    return ConnectResponse(instance_id=str(entry["id"]), name=partner_name, api_url=partner_url)


@partner_router.get("/ping")
def ping(db: Session = Depends(get_db)) -> dict[str, object]:
    return {"ok": True, "instance_name": own_instance_name(db, "")}


@partner_router.get("/catalog", response_model=list[CatalogProduct])
def catalog(
    db: Session = Depends(get_db),
    skip: int = Query(0, ge=0),
    limit: int = Query(20000, ge=1, le=50000),
) -> list[CatalogProduct]:
    products = db.scalars(select(Product).order_by(Product.id).offset(skip).limit(limit)).all()
    quantities = {
        product_id: int(count)
        for product_id, count in db.execute(
            select(Device.product_id, func.count())
            .where(
                Device.product_id.in_([product.id for product in products]),
                Device.status.in_(["available", "reserved", "in_use"]),
                (Device.condition.is_(None)) | (Device.condition != "damaged"),
            )
            .group_by(Device.product_id)
        )
    }
    # Products counted by quantity have no devices: what is on the shelf and out on jobs.
    bulk_ids = [product.id for product in products if bulk_stock.is_bulk(product)]
    on_hand, out = bulk_stock.total_on_hand(db, bulk_ids), bulk_stock.out_totals(db, bulk_ids, active_jobs_only=True)
    packed = bulk_stock.packed_totals(db, bulk_ids)
    quantities.update(
        {
            product_id: on_hand.get(product_id, 0) + out.get(product_id, 0) + packed.get(product_id, 0)
            for product_id in bulk_ids
        }
    )
    return [
        CatalogProduct(
            sku=product.sku,
            name=product.name,
            category=product.category or "",
            brand=product.brand,
            manufacturer=product.manufacturer,
            barcode=product.barcode,
            daily_rate=float(product.daily_rate or 0),
            total_quantity=quantities.get(product.id, 0),
        )
        for product in products
    ]


def _find_instance(db: Session, instance_id: str) -> dict:
    _, data = load_integrations(db)
    instance = next(
        (item for item in data["stockwire_instances"] if isinstance(item, dict) and str(item.get("id")) == instance_id),
        None,
    )
    if instance is None:
        raise HTTPException(status_code=404, detail="Partner not found")
    return instance


@links_router.post("/{instance_id}/check", response_model=LinkHealthRead)
def check_link(instance_id: str, db: Session = Depends(get_db)) -> LinkHealthRead:
    """Probe the partner with this instance's saved key and remember the result."""
    instance = _find_instance(db, instance_id)
    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    if not api_url or not api_key:
        status, message = "not_configured", "API URL and API key are required"
    else:
        try:
            result = partner_json_request(
                "GET", f"{partner_api_base(validate_partner_url(api_url))}/partner/ping", api_key
            )
            if isinstance(result, dict) and result.get("ok") is True:
                status, message = "connected", str(result.get("instance_name") or "") or None
            else:
                status, message = "unreachable", "Partner returned an unexpected response"
        except PartnerRequestError as exc:
            status, message = link_status_for_error(exc), str(exc.detail)
        except HTTPException as exc:
            status, message = "unreachable", str(exc.detail)
    changed = record_link_health(db, instance_id, status, message)
    db.commit()
    if changed:
        emit_realtime_event("settings.updated", {"entity": "partner", "action": "health", "id": instance_id})
    refreshed = _find_instance(db, instance_id)
    return LinkHealthRead(
        instance_id=instance_id,
        status=status,
        message=message,
        checked_at=refreshed.get("link_checked_at"),
        last_ok_at=refreshed.get("link_last_ok_at"),
    )


@partner_router.post("/availability", response_model=list[AvailabilityItem])
def availability(payload: AvailabilityRequest, db: Session = Depends(get_db)) -> list[AvailabilityItem]:
    """Quantities of our own products free for a date range (buffers applied); unknown SKUs are omitted.

    Company-wide on purpose: a partner asks the company, not one of its warehouses, and which site
    supplies the gear is for us to decide.
    """
    if payload.start_date > payload.end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")
    wanted = {sku.strip().casefold() for sku in payload.skus if sku.strip()}
    products = [
        product
        for product in db.scalars(select(Product).where(func.lower(Product.sku).in_(wanted))).all()
    ]
    if not products:
        return []
    rows = calculate_product_availability(
        db,
        [product.id for product in products],
        payload.start_date,
        payload.end_date,
        buffers=get_date_buffers(db),
    )
    by_id = {int(row["product_id"]): row for row in rows}
    return [
        AvailabilityItem(
            sku=product.sku,
            available_quantity=int(by_id[product.id]["available_quantity"]),
            total_quantity=int(by_id[product.id]["total_quantity"]),
        )
        for product in products
        if product.id in by_id
    ]


@links_router.post("/{instance_id}/sync-catalog", response_model=CatalogSyncStart)
def start_catalog_sync(
    instance_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)
) -> CatalogSyncStart:
    instance = _find_instance(db, instance_id)
    if not str(instance.get("api_url") or "").strip() or not str(instance.get("api_key") or "").strip():
        raise HTTPException(status_code=422, detail="Partner needs an API URL and API key")
    if not claim_catalog_sync(db, instance_id):
        return CatalogSyncStart(started=False, message="Sync already running for this partner")
    background_tasks.add_task(run_catalog_sync_in_background, instance_id)
    return CatalogSyncStart(started=True, message="Sync started")


@links_router.get("/{instance_id}/sync-catalog", response_model=CatalogSyncStatus)
def catalog_sync_status(instance_id: str, db: Session = Depends(get_db)) -> CatalogSyncStatus:
    instance = _find_instance(db, instance_id)
    return CatalogSyncStatus(
        running=bool(instance.get("catalog_sync_running")),
        started_at=instance.get("catalog_sync_started_at"),
        finished_at=instance.get("catalog_sync_finished_at"),
        imported=int(instance.get("catalog_last_imported") or 0),
        updated=int(instance.get("catalog_last_updated") or 0),
        skipped=int(instance.get("catalog_last_skipped") or 0),
        total=int(instance.get("catalog_last_total") or 0),
        message=instance.get("catalog_sync_message"),
    )


def _remote_sku_for(instance: dict, product: Product) -> str | None:
    instance_id = str(instance.get("id"))
    synced = remote_sku_of(product, instance_id)
    if synced:
        return synced
    for mapping in instance.get("product_mappings", []):
        if isinstance(mapping, dict) and str(mapping.get("local_product_id")) == str(product.id):
            return str(mapping.get("remote_product_sku") or "").strip() or None
    return None


@links_router.get("/{instance_id}/availability", response_model=list[PartnerAvailabilityRead])
def partner_availability(
    instance_id: str,
    start_date: date,
    end_date: date,
    product_ids: list[str] = Query(..., description="Product IDs, comma-separated or repeated"),
    db: Session = Depends(get_db),
) -> list[PartnerAvailabilityRead]:
    """What the partner has free for these dates, for our products that are synced from or mapped to it."""
    instance = _find_instance(db, instance_id)
    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    if not api_url or not api_key:
        raise HTTPException(status_code=422, detail="Partner needs an API URL and API key")
    try:
        ids = sorted({int(part) for raw in product_ids for part in raw.split(",") if part.strip()})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="product_ids must be integers") from exc
    if not ids or len(ids) > 200:
        raise HTTPException(status_code=422, detail="Between 1 and 200 product ids are required")
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")

    sku_to_product: dict[str, Product] = {}
    for product in db.scalars(select(Product).where(Product.id.in_(ids))).all():
        sku = _remote_sku_for(instance, product)
        if sku:
            sku_to_product[sku.casefold()] = product
    if not sku_to_product:
        return []
    remote = partner_json_request(
        "POST",
        f"{partner_api_base(validate_partner_url(api_url))}/partner/availability",
        api_key,
        {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "skus": [product_sku for product_sku in {_remote_sku_for(instance, p) for p in sku_to_product.values()} if product_sku],
        },
    )
    if not isinstance(remote, list):
        raise HTTPException(status_code=502, detail="Partner returned an invalid availability response")
    result = []
    for row in remote:
        if not isinstance(row, dict):
            continue
        product = sku_to_product.get(str(row.get("sku") or "").casefold())
        if product is None:
            continue
        result.append(
            PartnerAvailabilityRead(
                product_id=product.id,
                remote_product_sku=str(row["sku"]),
                available_quantity=max(int(row.get("available_quantity") or 0), 0),
                total_quantity=max(int(row.get("total_quantity") or 0), 0),
            )
        )
    return result


@links_router.get("/{instance_id}/mapping-suggestions", response_model=MappingSuggestionsRead)
def mapping_suggestions(instance_id: str, db: Session = Depends(get_db)) -> MappingSuggestionsRead:
    _, data = load_integrations(db)
    instance = next(
        (item for item in data["stockwire_instances"] if isinstance(item, dict) and str(item.get("id")) == instance_id),
        None,
    )
    if instance is None:
        raise HTTPException(status_code=404, detail="Partner not found")
    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    if not api_url or not api_key:
        raise HTTPException(status_code=422, detail="Partner needs an API URL and API key")
    api_url = validate_partner_url(api_url)

    remote = partner_json_request("GET", f"{partner_api_base(api_url)}/partner/catalog", api_key)
    if not isinstance(remote, list):
        raise HTTPException(status_code=502, detail="Partner returned an invalid catalog")
    remote_products = [
        CatalogProduct(**{key: item.get(key) for key in CatalogProduct.model_fields if key in item})
        for item in remote
        if isinstance(item, dict) and item.get("sku") and item.get("name")
    ]
    local_products = [
        {
            "id": product.id,
            "sku": product.sku,
            "name": product.name,
            "category": product.category,
            "brand": product.brand,
            "manufacturer": product.manufacturer,
            "barcode": product.barcode,
        }
        for product in db.scalars(select(Product).order_by(Product.name)).all()
    ]
    mappings = [m for m in instance.get("product_mappings", []) if isinstance(m, dict)]
    result = compute_mapping_suggestions(
        local_products,
        [product.model_dump() for product in remote_products],
        mappings,
    )
    return MappingSuggestionsRead(
        instance_id=instance_id,
        instance_name=str(instance.get("name") or instance_id),
        auto=result["auto"],
        suggestions=result["suggestions"],
        remote_products=remote_products,
    )
