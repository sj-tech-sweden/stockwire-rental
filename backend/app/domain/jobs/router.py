import json
import re
from datetime import date, timedelta
from urllib.request import Request
from uuid import uuid4
from urllib.parse import urljoin, urlparse
from urllib.error import HTTPError, URLError

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.domain.cases.settings import get_date_buffers
from app.api.pagination import PaginationParams, PaginatedResponse, paginate_query
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin, require_editor
from app.domain.auth.models import User
from app.domain.audit.service import record_activity
from app.domain.jobs import returns as job_returns
from app.domain.customers.models import Company
from app.domain.jobs.models import (
    Job,
    JobExternalLink,
    JobRequirement,
    PartnerSubrentalItem,
    PartnerSubrentalRequest,
)
from app.domain.inventory.availability import (
    accepted_subrental_quantity,
    calculate_product_availability,
)
from app.domain.inventory.models import Product, VendorProduct
from app.domain.partners.service import (
    PartnerRequestError,
    link_status_for_error,
    partner_json_request,
    record_link_health,
    url_host,
)
from app.domain.partners.sync import remote_sku_of
from app.domain.realtime.events import emit_realtime_event
from app.domain.history.service import (
    AutoSaveMeta,
    capture_before,
    get_autosave_meta,
    record_action,
    record_change,
)
from app.domain.integrations.outbound import push_job_to_twenty
from app.services.metrics import created_total, deleted_total, entities_count
from app.domain.jobs.schemas import (
    JobCreate,
    JobRead,
    JobRequirementBulkItem,
    JobRequirementBulkUpsert,
    JobRequirementCreate,
    JobRequirementCreateBody,
    JobRequirementRead,
    JobRequirementUpdate,
    JobUpdate,
    CreatePartnerSubrentalsRequest,
    PartnerSubrentalCreateRequest,
    PartnerSubrentalItemRead,
    PartnerSubrentalRequestRead,
    PartnerSubrentalSyncRequest,
    PartnerSubrentalSyncResponse,
    PartnerSubrentalUpdateRequest,
    PartnerSubrentalInboundRequest,
    PartnerSubrentalResponse,
)
from app.domain.projects.models import Project
from app.domain.settings.models import AppSetting
from app.domain.shared_schemas import ProductionPlannerSyncResponse
from app.domain.venues.models import Venue
from app.services.productionplanner import (
    ProductionPlannerClient,
    ProductionPlannerError,
    batch_task_labels,
)
from app.domain.settings.router import (
    _parse_integrations,
    _validate_outbound_integration_url,
    _fetch_eventory_token,
    _eventory_set_headers,
    _open_outbound_integration_request,
    INTEGRATIONS_KEY,
)
from app.config import settings

router = APIRouter(prefix="/jobs", tags=["jobs"], dependencies=[Depends(get_current_user)])
partner_subrental_router = APIRouter(
    prefix="/jobs/subrentals",
    tags=["partner subrentals"],
    dependencies=[Depends(require_admin)],
)


def _requirement_source(user: User) -> str:
    """Classify who created a requirement line.

    ``get_current_user`` synthesises an admin User for API keys with an
    ``api-key:<name>`` email. Integrations (Stagewire) authenticate that way, while
    editors use a JWT session. The distinction lets bulk saves keep integration
    lines that the UI never had in its local rows.
    """
    return "external" if user.email.startswith("api-key:") else "manual"


def _stockwire_instances(db: Session) -> list[dict[str, object]]:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == INTEGRATIONS_KEY))
    parsed = _parse_integrations(setting.value_json if setting else "{}")
    instances = parsed.get("stockwire_instances") if isinstance(parsed, dict) else []
    return [item for item in instances if isinstance(item, dict)] if isinstance(instances, list) else []


def _inbound_subrental_peer(
    db: Session,
    source_url: str | None,
    caller_key_name: str | None = None,
) -> dict[str, object]:
    """Resolve which configured partner an authenticated subrental request is from.

    Paired partners are identified by the scoped API key they call with. For
    manually configured partners, the sender's declared ``source_url`` selects the
    partner, and a single accepting partner needs no declaration.
    """
    enabled = [item for item in _stockwire_instances(db) if bool(item.get("enabled"))]
    candidates = [item for item in enabled if bool(item.get("accept_subrent_jobs"))]
    keyed = [
        item
        for item in enabled
        if caller_key_name and str(item.get("inbound_key_name") or "") == caller_key_name
    ]
    source_host = url_host(source_url)
    if keyed:
        candidates = keyed
    elif source_host:
        matched = [item for item in enabled if url_host(item.get("api_url")) == source_host]
        if len(matched) == 1:
            candidates = matched
        elif len(matched) > 1:
            raise HTTPException(status_code=409, detail="Partner configuration is ambiguous")
    if not candidates:
        raise HTTPException(status_code=403, detail="Subrental requests are disabled for this partner")
    if len(candidates) != 1:
        raise HTTPException(status_code=422, detail="Partner could not be identified; send source_url")
    peer = candidates[0]
    if not bool(peer.get("accept_subrent_jobs")):
        raise HTTPException(status_code=403, detail="Subrental requests are disabled for this partner")
    return peer


def _validate_stockwire_subrental_url(api_url: str, api_key: str) -> str:
    try:
        base_url = api_url.strip().rstrip("/")
        parsed = urlparse(base_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Stockwire API URL is invalid") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=422, detail="Stockwire API URL must be an absolute http(s) URL")
    if parsed.query or parsed.fragment:
        raise HTTPException(status_code=422, detail="Stockwire API URL must not contain a query or fragment")
    if api_key and parsed.scheme != "https" and not settings.allow_insecure_integration_hosts:
        raise HTTPException(status_code=422, detail="Stockwire API URL must use HTTPS when a subrental key is configured")
    _validate_outbound_integration_url(base_url, allow_custom_public_host=True)
    api_path = parsed.path.rstrip("/")
    api_prefix = "" if api_path.endswith("/api/v1") else "/api/v1"
    return f"{base_url}{api_prefix}/jobs/subrentals/incoming"


def _subrental_response(record: PartnerSubrentalRequest) -> PartnerSubrentalResponse:
    return PartnerSubrentalResponse(
        request_key=record.request_key,
        job_id=record.job_id,
        job_code=record.job.job_code,
        status=record.status,
        remote_job_id=record.remote_job_id,
    )


def _subrental_payload_json(payload: dict[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _stockwire_product_mapping(peer: dict[str, object], product_id: int) -> str | None:
    mappings = peer.get("product_mappings")
    if not isinstance(mappings, list):
        return None
    for mapping in mappings:
        if not isinstance(mapping, dict):
            continue
        try:
            mapped_product_id = int(mapping.get("local_product_id"))
        except (TypeError, ValueError):
            continue
        sku = str(mapping.get("remote_product_sku") or "").strip()
        if mapped_product_id == product_id and sku:
            return sku
    return None


def _record_subrental_failure(db: Session, record: PartnerSubrentalRequest, message: str) -> None:
    record.status = "failed"
    record.error_message = message[:2000]
    db.commit()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "failed", "id": record.id, "job_id": record.job_id},
    )


def _send_stockwire_subrental(
    db: Session,
    record: PartnerSubrentalRequest,
    endpoint: str,
    shared_key: str,
) -> PartnerSubrentalResponse:
    request = Request(
        endpoint,
        data=record.payload_json.encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-API-Key": shared_key,
            "Authorization": f"Bearer {shared_key}",
        },
        method="POST",
    )
    try:
        with _open_outbound_integration_request(
            request,
            timeout=20,
            allow_custom_public_host=True,
        ) as response:
            response_body = response.read(64 * 1024).decode("utf-8")
            data = json.loads(response_body or "{}")
    except HTTPError as exc:
        detail = f"Partner returned HTTP {exc.code}"
        if exc.fp:
            try:
                body = exc.fp.read(2048).decode("utf-8", errors="replace").strip()
                if body:
                    detail = f"{detail}: {body}"
            except OSError:
                # The error body is only extra context; keep the HTTP status detail if it can't be read.
                detail = f"{detail} (response body unavailable)"
        if exc.code in (401, 403):
            record_link_health(db, record.partner_instance_id, "key_rejected", detail)
        _record_subrental_failure(db, record, detail)
        raise HTTPException(status_code=502, detail=f"Subrental request failed: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        record_link_health(db, record.partner_instance_id, "unreachable", "Partner could not be reached")
        _record_subrental_failure(db, record, "Partner could not be reached")
        raise HTTPException(status_code=502, detail="Subrental partner could not be reached") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        _record_subrental_failure(db, record, "Partner returned an invalid response")
        raise HTTPException(status_code=502, detail="Subrental partner returned an invalid response") from exc

    if (
        not isinstance(data, dict)
        or str(data.get("request_key") or "") != record.request_key
        or data.get("status") != "accepted"
        or not data.get("job_id")
    ):
        _record_subrental_failure(db, record, "Partner returned an invalid acceptance response")
        raise HTTPException(status_code=502, detail="Subrental partner returned an invalid acceptance response")

    record.status = "accepted"
    record.remote_job_id = str(data["job_id"])
    record.error_message = None
    record_link_health(db, record.partner_instance_id, "connected")
    db.commit()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "accepted", "id": record.id, "job_id": record.job_id},
    )
    return _subrental_response(record)


@partner_subrental_router.post("/incoming", response_model=PartnerSubrentalResponse)
def create_incoming_subrental(
    payload: PartnerSubrentalInboundRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PartnerSubrentalResponse:
    email = str(current_user.email or "")
    caller_key_name = email.removeprefix("api-key:") if email.startswith("api-key:") else None
    peer = _inbound_subrental_peer(db, payload.source_url, caller_key_name)
    peer_id = str(peer.get("id") or "")
    company_id = peer.get("supplier_company_id")
    company = db.get(Company, company_id) if isinstance(company_id, int) else None
    if company is None:
        raise HTTPException(status_code=422, detail="A supplier company must be configured for this partner")

    normalized_items = sorted(
        (item.model_dump(mode="json") for item in payload.items),
        key=lambda item: str(item["product_sku"]).casefold(),
    )
    request_data = payload.model_dump(mode="json", exclude={"items"})
    request_data["items"] = normalized_items
    request_json = _subrental_payload_json(request_data)
    request_key = str(payload.request_key)
    existing = db.scalar(
        select(PartnerSubrentalRequest)
        .where(PartnerSubrentalRequest.request_key == request_key)
        .with_for_update()
    )
    if existing is not None:
        if (
            existing.direction != "inbound"
            or existing.partner_instance_id != peer_id
            or existing.payload_json != request_json
        ):
            raise HTTPException(status_code=409, detail="Subrental request key was already used")
        return _subrental_response(existing)

    # Items carry this instance's own SKUs (the sender maps its products to ours).
    mapped_items: list[tuple[Product, int, str]] = []
    mapped_product_ids: set[int] = set()
    for item in payload.items:
        product = db.scalar(select(Product).where(func.lower(Product.sku) == item.product_sku.casefold()))
        if product is None:
            raise HTTPException(status_code=422, detail=f"Unknown product SKU {item.product_sku}")
        if product.id in mapped_product_ids:
            raise HTTPException(status_code=422, detail="Multiple SKUs resolve to the same product")
        mapped_product_ids.add(product.id)
        mapped_items.append((product, item.quantity, item.product_sku))

    buffers = get_date_buffers(db)
    buffered_start = payload.start_date - timedelta(days=buffers["pre_days"])
    buffered_end = payload.end_date + timedelta(days=buffers["post_days"])
    availability = calculate_product_availability(
        db,
        [product.id for product, _, _ in mapped_items],
        buffered_start,
        buffered_end,
        buffers=buffers,
    )
    available_by_id = {int(row["product_id"]): int(row["available_quantity"]) for row in availability}
    for product, quantity, remote_sku in mapped_items:
        if quantity > available_by_id.get(product.id, 0):
            raise HTTPException(
                status_code=409,
                detail=f"Insufficient availability for partner SKU {remote_sku}",
            )

    safe_peer_id = re.sub(r"[^A-Za-z0-9]", "", peer_id).upper()[:8] or "PARTNER"
    job = Job(
        job_code=_generate_next_job_code(db, f"SUB-{safe_peer_id}-"),
        company_id=company.id,
        company_name=company.name,
        status="confirmed",
        start_date=payload.start_date,
        end_date=payload.end_date,
        description=f"Subrental for partner job {payload.source_job_code}",
        notes=f"Created from Stockwire partner job {payload.source_job_code}",
        external_source="stockwire_subrental",
        external_reference=f"{peer_id[:40]}:{request_key}",
        external_origin=peer_id[:80],
    )
    db.add(job)
    db.flush()
    for product, quantity, _ in mapped_items:
        db.add(
            JobRequirement(
                job_id=job.id,
                product_id=product.id,
                quantity_required=quantity,
                quantity_picked=0,
                is_scannable=True,
                source="external",
            )
        )

    record = PartnerSubrentalRequest(
        request_key=request_key,
        direction="inbound",
        partner_instance_id=peer_id,
        job_id=job.id,
        status="accepted",
        payload_json=request_json,
    )
    db.add(record)
    db.flush()
    for product, quantity, remote_sku in mapped_items:
        db.add(
            PartnerSubrentalItem(
                request_id=record.id,
                product_id=product.id,
                remote_product_sku=remote_sku,
                quantity=quantity,
            )
        )
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request with the same key won the race; return its result.
        db.rollback()
        existing = db.scalar(
            select(PartnerSubrentalRequest).where(PartnerSubrentalRequest.request_key == request_key)
        )
        if (
            existing is None
            or existing.direction != "inbound"
            or existing.partner_instance_id != peer_id
            or existing.payload_json != request_json
        ):
            raise HTTPException(status_code=409, detail="Subrental request key was already used") from None
        return _subrental_response(existing)
    db.refresh(record)
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "accepted", "id": record.id, "job_id": job.id},
    )
    return _subrental_response(record)


@router.post("/{job_id}/subrentals", response_model=PartnerSubrentalResponse)
def create_outgoing_subrental(
    job_id: int,
    payload: PartnerSubrentalCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> PartnerSubrentalResponse:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status in {"cancelled", "completed"} or not job.start_date or not job.end_date:
        raise HTTPException(status_code=409, detail="Job must have active rental dates to request a subrental")

    peer = next(
        (
            instance
            for instance in _stockwire_instances(db)
            if str(instance.get("id") or "") == payload.instance_id
            and bool(instance.get("enabled"))
            and bool(instance.get("create_subrent_jobs"))
        ),
        None,
    )
    if peer is None:
        raise HTTPException(status_code=403, detail="Subrental job creation is disabled for this partner")
    shared_key = str(peer.get("api_key") or "").strip()
    if not shared_key:
        raise HTTPException(status_code=422, detail="An API key must be configured for this partner")
    api_url = str(peer.get("api_url") or "").strip()
    if not api_url:
        raise HTTPException(status_code=422, detail="A Stockwire API URL must be configured for this partner")
    endpoint = _validate_stockwire_subrental_url(api_url, shared_key)

    product = db.get(Product, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    remote_sku = _stockwire_product_mapping(peer, product.id)
    if remote_sku is None:
        raise HTTPException(status_code=422, detail="Product has no mapping for this partner")
    required_quantity = db.scalar(
        select(func.coalesce(func.sum(JobRequirement.quantity_required), 0)).where(
            JobRequirement.job_id == job.id,
            JobRequirement.product_id == product.id,
        )
    )
    if not required_quantity:
        raise HTTPException(status_code=422, detail="Product is not a requirement on this job")

    request_key = str(payload.request_key)
    outbound_payload = {
        "request_key": request_key,
        "source_job_code": job.job_code,
        "source_url": (settings.api_base_url or "").strip() or None,
        "start_date": job.start_date.isoformat(),
        "end_date": job.end_date.isoformat(),
        "items": [{"product_sku": remote_sku, "quantity": payload.quantity}],
    }
    outbound_json = _subrental_payload_json(outbound_payload)
    record = db.scalar(
        select(PartnerSubrentalRequest)
        .where(PartnerSubrentalRequest.request_key == request_key)
        .with_for_update()
    )
    if record is not None:
        if (
            record.direction != "outbound"
            or record.partner_instance_id != payload.instance_id
            or record.job_id != job.id
            or record.payload_json != outbound_json
        ):
            raise HTTPException(status_code=409, detail="Subrental request key was already used")
        if record.status != "failed":
            return _subrental_response(record)
    else:
        buffers = get_date_buffers(db)
        availability = calculate_product_availability(
            db,
            [product.id],
            job.start_date - timedelta(days=buffers["pre_days"]),
            job.end_date + timedelta(days=buffers["post_days"]),
            buffers=buffers,
            exclude_job_id=job.id,
        )
        available_quantity = int(availability[0]["available_quantity"])
        accepted_quantity = accepted_subrental_quantity(db, job.id, product.id)
        pending_quantity = int(
            db.scalar(
                select(func.coalesce(func.sum(PartnerSubrentalItem.quantity), 0))
                .join(
                    PartnerSubrentalRequest,
                    PartnerSubrentalRequest.id == PartnerSubrentalItem.request_id,
                )
                .where(
                    PartnerSubrentalRequest.job_id == job.id,
                    PartnerSubrentalRequest.direction == "outbound",
                    PartnerSubrentalRequest.status == "pending",
                    PartnerSubrentalItem.product_id == product.id,
                )
            )
            or 0
        )
        remaining_shortage = max(
            int(required_quantity) - available_quantity - accepted_quantity - pending_quantity,
            0,
        )
        if payload.quantity > remaining_shortage:
            raise HTTPException(
                status_code=409,
                detail=f"Requested quantity exceeds the remaining shortage of {remaining_shortage}",
            )
        record = PartnerSubrentalRequest(
            request_key=request_key,
            direction="outbound",
            partner_instance_id=payload.instance_id,
            job_id=job.id,
            status="pending",
            payload_json=outbound_json,
        )
        db.add(record)
        db.flush()
        db.add(
            PartnerSubrentalItem(
                request_id=record.id,
                product_id=product.id,
                remote_product_sku=remote_sku,
                quantity=payload.quantity,
            )
        )

    record.status = "pending"
    record.error_message = None
    db.commit()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "pending", "id": record.id, "job_id": job.id},
    )
    return _send_stockwire_subrental(db, record, endpoint, shared_key)


@router.get("/{job_id}/partner-subrentals", response_model=list[PartnerSubrentalRequestRead])
def list_partner_subrentals(job_id: int, db: Session = Depends(get_db)) -> list[PartnerSubrentalRequestRead]:
    records = db.scalars(
        select(PartnerSubrentalRequest)
        .where(PartnerSubrentalRequest.job_id == job_id)
        .options(selectinload(PartnerSubrentalRequest.items))
        .order_by(PartnerSubrentalRequest.id)
    ).all()
    return [
        PartnerSubrentalRequestRead(
            request_key=record.request_key,
            direction=record.direction,
            instance_id=record.partner_instance_id,
            status=record.status,
            remote_job_id=record.remote_job_id,
            error_message=record.error_message,
            items=[
                PartnerSubrentalItemRead(
                    product_id=item.product_id,
                    remote_product_sku=item.remote_product_sku,
                    quantity=item.quantity,
                )
                for item in record.items
            ],
        )
        for record in records
    ]


@router.post("/{job_id}/create-stockwire-subrentals", response_model=PartnerSubrentalResponse)
def create_stockwire_subrentals(
    job_id: int,
    payload: CreatePartnerSubrentalsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> PartnerSubrentalResponse:
    """Request the partner's rental products on this job from the partner (like an Eventory booking).

    Only the quantity not already requested (accepted or pending) is sent, so calling it
    again after raising a requirement requests just the difference.
    """
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status in {"cancelled", "completed"} or not job.start_date or not job.end_date:
        raise HTTPException(status_code=409, detail="Job must have active rental dates to request a subrental")

    peer = next(
        (
            instance
            for instance in _stockwire_instances(db)
            if str(instance.get("id") or "") == payload.instance_id
            and bool(instance.get("enabled"))
            and bool(instance.get("create_subrent_jobs"))
        ),
        None,
    )
    if peer is None:
        raise HTTPException(status_code=403, detail="Subrental job creation is disabled for this partner")
    shared_key = str(peer.get("api_key") or "").strip()
    if not shared_key:
        raise HTTPException(status_code=422, detail="An API key must be configured for this partner")
    api_url = str(peer.get("api_url") or "").strip()
    if not api_url:
        raise HTTPException(status_code=422, detail="A Stockwire API URL must be configured for this partner")
    endpoint = _validate_stockwire_subrental_url(api_url, shared_key)

    required: dict[int, int] = {}
    products: dict[int, Product] = {}
    for requirement in db.scalars(
        select(JobRequirement).where(JobRequirement.job_id == job.id).options(selectinload(JobRequirement.product))
    ).all():
        product = requirement.product
        if product is None or remote_sku_of(product, payload.instance_id) is None:
            continue
        products[product.id] = product
        required[product.id] = required.get(product.id, 0) + max(int(requirement.quantity_required or 0), 0)
    if not required:
        raise HTTPException(status_code=400, detail="No rental products from this partner on the job")

    already_requested: dict[int, int] = {}
    for product_id, quantity in db.execute(
        select(PartnerSubrentalItem.product_id, func.coalesce(func.sum(PartnerSubrentalItem.quantity), 0))
        .join(PartnerSubrentalRequest, PartnerSubrentalRequest.id == PartnerSubrentalItem.request_id)
        .where(
            PartnerSubrentalRequest.job_id == job.id,
            PartnerSubrentalRequest.direction == "outbound",
            PartnerSubrentalRequest.partner_instance_id == payload.instance_id,
            PartnerSubrentalRequest.status.in_(["accepted", "pending"]),
            PartnerSubrentalItem.product_id.in_(list(required)),
        )
        .group_by(PartnerSubrentalItem.product_id)
    ):
        already_requested[product_id] = int(quantity)
    outstanding = {
        product_id: quantity - already_requested.get(product_id, 0)
        for product_id, quantity in required.items()
        if quantity - already_requested.get(product_id, 0) > 0
    }
    if not outstanding:
        raise HTTPException(status_code=409, detail="Everything on this job has already been requested")

    items = [
        {"product_sku": remote_sku_of(products[product_id], payload.instance_id), "quantity": quantity}
        for product_id, quantity in sorted(outstanding.items())
    ]
    request_key = str(uuid4())
    outbound_payload = {
        "request_key": request_key,
        "source_job_code": job.job_code,
        "source_url": (settings.api_base_url or "").strip() or None,
        "start_date": job.start_date.isoformat(),
        "end_date": job.end_date.isoformat(),
        "items": items,
    }
    record = PartnerSubrentalRequest(
        request_key=request_key,
        direction="outbound",
        partner_instance_id=payload.instance_id,
        job_id=job.id,
        status="pending",
        payload_json=_subrental_payload_json(outbound_payload),
    )
    db.add(record)
    db.flush()
    for product_id, quantity in sorted(outstanding.items()):
        db.add(
            PartnerSubrentalItem(
                request_id=record.id,
                product_id=product_id,
                remote_product_sku=str(remote_sku_of(products[product_id], payload.instance_id)),
                quantity=quantity,
            )
        )
    db.commit()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "pending", "id": record.id, "job_id": job.id},
    )
    return _send_stockwire_subrental(db, record, endpoint, shared_key)


# ---- reducing / cancelling subrentals --------------------------------------------------


def _caller_key_name(current_user: User) -> str | None:
    email = str(current_user.email or "")
    return email.removeprefix("api-key:") if email.startswith("api-key:") else None


def _own_inbound_record(db: Session, request_key: str, current_user: User) -> PartnerSubrentalRequest:
    """The inbound subrental request the authenticated partner created (404 for anyone else's)."""
    peer = _inbound_subrental_peer(db, None, _caller_key_name(current_user))
    record = db.scalar(
        select(PartnerSubrentalRequest)
        .where(PartnerSubrentalRequest.request_key == request_key)
        .options(selectinload(PartnerSubrentalRequest.items))
        .with_for_update()
    )
    if record is None or record.direction != "inbound" or record.partner_instance_id != str(peer.get("id") or ""):
        raise HTTPException(status_code=404, detail="Subrental request not found")
    return record


@partner_subrental_router.patch("/incoming/{request_key}", response_model=PartnerSubrentalResponse)
def update_incoming_subrental(
    request_key: str,
    payload: PartnerSubrentalUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PartnerSubrentalResponse:
    """Reduce quantities of a subrental the partner requested. Increases need a new request."""
    record = _own_inbound_record(db, request_key, current_user)
    if record.status == "cancelled":
        raise HTTPException(status_code=409, detail="Subrental request is cancelled")
    job = record.job
    if job.status in {"cancelled", "completed"}:
        raise HTTPException(status_code=409, detail=f"Subrental job is {job.status}")

    items_by_sku = {item.remote_product_sku.casefold(): item for item in record.items}
    requirements = {
        row.product_id: row
        for row in db.scalars(select(JobRequirement).where(JobRequirement.job_id == job.id)).all()
    }
    plan: list[tuple[PartnerSubrentalItem, int]] = []
    for update in payload.items:
        item = items_by_sku.get(update.product_sku.casefold())
        if item is None:
            raise HTTPException(status_code=422, detail=f"SKU {update.product_sku} is not part of this request")
        if update.quantity > item.quantity:
            raise HTTPException(
                status_code=409,
                detail=f"Quantities can only be reduced; send a new request to add more of {update.product_sku}",
            )
        requirement = requirements.get(item.product_id)
        if requirement is not None and int(requirement.quantity_picked or 0) > update.quantity:
            raise HTTPException(
                status_code=409,
                detail=f"{update.product_sku}: {requirement.quantity_picked} already picked, cannot reduce to {update.quantity}",
            )
        if update.quantity < item.quantity:
            plan.append((item, update.quantity))

    for item, quantity in plan:
        requirement = requirements.get(item.product_id)
        if quantity == 0:
            if requirement is not None:
                db.delete(requirement)
            record.items.remove(item)
            db.delete(item)
        else:
            item.quantity = quantity
            if requirement is not None:
                requirement.quantity_required = quantity
    if not record.items:
        record.status = "cancelled"
        job.status = "cancelled"
    db.commit()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "update", "id": record.id, "job_id": job.id},
    )
    return _subrental_response(record)


@partner_subrental_router.post("/incoming/{request_key}/cancel", response_model=PartnerSubrentalResponse)
def cancel_incoming_subrental(
    request_key: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PartnerSubrentalResponse:
    record = _own_inbound_record(db, request_key, current_user)
    if record.status == "cancelled":
        return _subrental_response(record)
    job = record.job
    if job.status == "completed":
        raise HTTPException(status_code=409, detail="Subrental job is already completed")
    picked = db.scalar(
        select(func.coalesce(func.sum(JobRequirement.quantity_picked), 0)).where(JobRequirement.job_id == job.id)
    )
    if picked:
        raise HTTPException(status_code=409, detail="Equipment has already been picked for this subrental job")
    record.status = "cancelled"
    job.status = "cancelled"
    db.commit()
    emit_realtime_event(
        "jobs.updated",
        {"entity": "subrental_request", "action": "cancel", "id": record.id, "job_id": job.id},
    )
    return _subrental_response(record)


def _outbound_target(db: Session, instance_id: str) -> tuple[str, str] | None:
    """(endpoint, key) for reaching a partner, or None if it is no longer configured."""
    peer = next(
        (item for item in _stockwire_instances(db) if str(item.get("id") or "") == instance_id and item.get("enabled")),
        None,
    )
    if peer is None:
        return None
    key = str(peer.get("api_key") or "").strip()
    api_url = str(peer.get("api_url") or "").strip()
    if not key or not api_url:
        return None
    return _validate_stockwire_subrental_url(api_url, key), key


def _partner_subrental_call(
    db: Session, instance_id: str, method: str, url: str, key: str, body: dict | None = None
) -> dict:
    try:
        data = partner_json_request(method, url, key, body)
    except PartnerRequestError as exc:
        if exc.upstream_status not in (404, 409):  # those are answers about the request, not link problems
            record_link_health(db, instance_id, link_status_for_error(exc), str(exc.detail))
            db.commit()
        raise
    record_link_health(db, instance_id, "connected")
    return data if isinstance(data, dict) else {}


def _accepted_outbound_requests(db: Session, job_id: int, instance_id: str | None = None) -> list[PartnerSubrentalRequest]:
    query = (
        select(PartnerSubrentalRequest)
        .where(
            PartnerSubrentalRequest.job_id == job_id,
            PartnerSubrentalRequest.direction == "outbound",
            PartnerSubrentalRequest.status == "accepted",
        )
        .options(selectinload(PartnerSubrentalRequest.items))
        .order_by(PartnerSubrentalRequest.id.desc())
    )
    if instance_id is not None:
        query = query.where(PartnerSubrentalRequest.partner_instance_id == instance_id)
    return list(db.scalars(query).all())


def _cancel_instance_requests(db: Session, job: Job, instance_id: str, endpoint: str, key: str) -> int:
    cancelled = 0
    for record in _accepted_outbound_requests(db, job.id, instance_id):
        try:
            _partner_subrental_call(db, instance_id, "POST", f"{endpoint}/{record.request_key}/cancel", key)
        except PartnerRequestError as exc:
            if exc.upstream_status != 404:  # 404: the partner no longer has it, so it is cancelled
                raise
        record.status = "cancelled"
        record.error_message = None
        db.commit()
        cancelled += 1
    return cancelled


def _reduce_instance_requests(db: Session, job: Job, instance_id: str, endpoint: str, key: str) -> int:
    """Shrink accepted requests (newest first) down to what the job still needs from the partner."""
    requests = _accepted_outbound_requests(db, job.id, instance_id)
    product_ids = {item.product_id for request in requests for item in request.items}
    if not product_ids:
        return 0
    required = {
        product_id: int(quantity)
        for product_id, quantity in db.execute(
            select(JobRequirement.product_id, func.coalesce(func.sum(JobRequirement.quantity_required), 0))
            .where(JobRequirement.job_id == job.id, JobRequirement.product_id.in_(product_ids))
            .group_by(JobRequirement.product_id)
        )
    }
    buffers = get_date_buffers(db)
    desired: dict[int, int] = {}
    for product in db.scalars(select(Product).where(Product.id.in_(product_ids))).all():
        needed = required.get(product.id, 0)
        if remote_sku_of(product, instance_id) is None and job.start_date and job.end_date:
            # An own product covered by a shortage request: the partner only supplies what we lack.
            available = int(
                calculate_product_availability(
                    db,
                    [product.id],
                    job.start_date - timedelta(days=buffers["pre_days"]),
                    job.end_date + timedelta(days=buffers["post_days"]),
                    buffers=buffers,
                    exclude_job_id=job.id,
                )[0]["available_quantity"]
            )
            needed = max(needed - available, 0)
        desired[product.id] = needed

    surplus = {
        product_id: sum(item.quantity for request in requests for item in request.items if item.product_id == product_id)
        - desired.get(product_id, 0)
        for product_id in product_ids
    }
    touched = 0
    for record in requests:  # newest first
        changes = []
        for item in record.items:
            cut = min(max(surplus.get(item.product_id, 0), 0), item.quantity)
            if cut:
                surplus[item.product_id] -= cut
                changes.append((item, item.quantity - cut))
        if not changes:
            continue
        data = _partner_subrental_call(
            db,
            instance_id,
            "PATCH",
            f"{endpoint}/{record.request_key}",
            key,
            {"items": [{"product_sku": item.remote_product_sku, "quantity": quantity} for item, quantity in changes]},
        )
        for item, quantity in changes:
            if quantity == 0:
                record.items.remove(item)
                db.delete(item)
            else:
                item.quantity = quantity
        if not record.items or data.get("status") == "cancelled":
            record.status = "cancelled"
        record.error_message = None
        db.commit()
        touched += 1
    return touched


def _cancel_job_partner_subrentals(db: Session, job: Job, *, strict: bool) -> None:
    """Cancel every accepted partner request of a job (when the job is cancelled or deleted).

    ``strict`` (deleting) refuses to proceed if the partner cannot be told, so no orphaned
    subrent job is left behind; otherwise failures are recorded on the request for a retry.
    """
    instance_ids = sorted({record.partner_instance_id for record in _accepted_outbound_requests(db, job.id)})
    for instance_id in instance_ids:
        try:
            target = _outbound_target(db, instance_id)
            if target is None:
                continue  # partner no longer configured: nothing we can reach
            _cancel_instance_requests(db, job, instance_id, *target)
        except HTTPException as exc:
            db.rollback()
            if strict:
                raise HTTPException(
                    status_code=409,
                    detail=f"The partner subrental could not be cancelled ({exc.detail}). Try again or cancel the job instead.",
                ) from exc
            for record in _accepted_outbound_requests(db, job.id, instance_id):
                record.error_message = f"Could not cancel at partner: {exc.detail}"[:2000]
            db.commit()


@router.post("/{job_id}/sync-stockwire-subrentals", response_model=PartnerSubrentalSyncResponse)
def sync_stockwire_subrentals(
    job_id: int,
    payload: PartnerSubrentalSyncRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> PartnerSubrentalSyncResponse:
    """Tell the partner about reduced quantities, or cancel its subrent job if this job is cancelled."""
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    target = _outbound_target(db, payload.instance_id)
    if target is None:
        raise HTTPException(status_code=422, detail="Partner is not configured for subrentals")
    reduced = cancelled = 0
    if job.status == "cancelled":
        cancelled = _cancel_instance_requests(db, job, payload.instance_id, *target)
    else:
        reduced = _reduce_instance_requests(db, job, payload.instance_id, *target)
    if reduced or cancelled:
        emit_realtime_event("jobs.updated", {"entity": "subrental_request", "action": "sync", "job_id": job.id})
    return PartnerSubrentalSyncResponse(reduced=reduced, cancelled=cancelled)


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, str]:
    return {"module": "jobs", "status": "scaffolded"}


@router.get("", response_model=PaginatedResponse[JobRead])
def list_jobs(
    db: Session = Depends(get_db),
    project_id: int | None = None,
    search: str | None = Query(None, description="Match job code, description or venue"),
    external_source: str | None = Query(None, description="With external_reference: the job another app linked"),
    external_reference: str | None = Query(None, description="With external_source: the other app's id"),
    pagination: PaginationParams = Depends(),
) -> PaginatedResponse[JobRead]:
    stmt = select(Job).options(selectinload(Job.external_links), selectinload(Job.links)).order_by(Job.id)
    source = (external_source or "").strip()
    reference = (external_reference or "").strip()
    if source or reference:
        if not (source and reference):
            raise HTTPException(status_code=422, detail="external_source and external_reference must be given together")
        linked = select(JobExternalLink.job_id).where(
            JobExternalLink.source == source, JobExternalLink.reference == reference
        )
        stmt = stmt.where(
            or_(
                Job.id.in_(linked),
                (Job.external_source == source) & (Job.external_reference == reference),
            )
        )
    if project_id is not None:
        stmt = stmt.where(Job.project_id == project_id)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(Job.job_code.ilike(like), Job.description.ilike(like), Job.venue_name.ilike(like))
        )
    items, total = paginate_query(db, stmt, pagination.skip, pagination.limit)
    return PaginatedResponse(
        items=items,
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
        has_more=(pagination.skip + pagination.limit) < total,
    )


@router.get("/generate-code")
def generate_job_code(db: Session = Depends(get_db), prefix: str = "JOB-") -> dict[str, str]:
    cleaned_prefix = prefix.strip() or "JOB-"
    if len(cleaned_prefix) > 20:
        raise HTTPException(status_code=400, detail="Prefix is too long")
    return {"job_code": _generate_next_job_code(db, cleaned_prefix)}


@router.post("", response_model=JobRead)
def create_job(payload: JobCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: User = Depends(require_editor)) -> Job:
    data = payload.model_dump()
    link_source, link_reference = data.pop("external_source"), data.pop("external_reference")
    if link_source:
        existing = _job_by_external_link(db, link_source, link_reference)
        if existing is not None:
            return _retried_create_or_conflict(existing, data, link_source, link_reference)
    job = Job(**_prepare_job_payload(data, db))
    if link_source:
        job.external_links.append(JobExternalLink(source=link_source, reference=link_reference))
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        # Two retries raced: the other one made the job, so answer with it.
        db.rollback()
        existing = _job_by_external_link(db, link_source, link_reference) if link_source else None
        if existing is not None:
            return _retried_create_or_conflict(existing, data, link_source, link_reference)
        raise
    db.refresh(job)
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="job",
        entity_id=job.id,
        action="create",
        message_format="job_created",
        message_params={"jobCode": job.job_code},
        details={"job_code": job.job_code},
    )
    emit_realtime_event("jobs.updated", {"entity": "job", "action": "create", "id": job.id})
    created_total.labels(entity="job").inc()
    entities_count.labels(entity="job").inc()
    db.commit()
    background_tasks.add_task(push_job_to_twenty, job.id)
    return job


@router.put("/{job_id}", response_model=JobRead)
def update_job(job_id: int, payload: JobUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    data = payload.model_dump(exclude_unset=True)
    link_source = data.pop("external_source", None)
    link_reference = data.pop("external_reference", None)
    before = capture_before(job, data)
    previous_status = job.status
    if data.get("status") in job_returns.CLOSED_JOB_STATUSES and previous_status not in job_returns.CLOSED_JOB_STATUSES:
        # Closing a job must not leave gear in limbo: anything still out has to be
        # marked missing or expected later first (POST /returns/jobs/{id}/close).
        job_returns.settle_before_close(db, job, data["status"], None, current_user.id)
    prepared = _prepare_job_payload(data, db)
    for key, value in prepared.items():
        setattr(job, key, value)
    try:
        # Inside the try: its queries flush the changes above, which can fail too.
        if link_source:
            _set_external_link(db, job, link_source, link_reference)
        db.commit()
    except IntegrityError:
        db.rollback()
        # Only a racing link to the same reference is a clear conflict; anything else
        # fails as it did before links existed.
        if link_source and _job_by_external_link(db, link_source, link_reference) not in (None, job):
            raise HTTPException(
                status_code=409, detail=f"{link_source} reference {link_reference} is linked to another job"
            ) from None
        raise
    db.refresh(job)
    if previous_status != "cancelled" and job.status == "cancelled":
        _cancel_job_partner_subrentals(db, job, strict=False)
    record_change(
        db,
        entity_type="job",
        entity_id=job.id,
        before=before,
        after=capture_before(job, list(set(before) | set(prepared))),
        actor=current_user,
        meta=meta,
    )
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="job",
        entity_id=job.id,
        action="update",
        message_format="job_updated",
        message_params={"jobCode": job.job_code},
        details={"job_code": job.job_code},
    )
    emit_realtime_event("jobs.updated", {"entity": "job", "action": "update", "id": job.id})
    db.commit()
    background_tasks.add_task(push_job_to_twenty, job.id)
    return job


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_editor)) -> None:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    job_code = job.job_code
    # Deleting would leave whatever is out in use with no job to scan it back in to.
    units_out = db.scalar(
        select(func.coalesce(func.sum(JobRequirement.quantity_picked), 0)).where(JobRequirement.job_id == job.id)
    )
    if units_out:
        raise HTTPException(
            status_code=409,
            detail=f"{units_out} items are still out on job {job_code}; scan them in before deleting it",
        )
    # Missing or expected-later follow-ups would be lost with the job.
    if job_returns.has_open_follow_ups(db, job.id):
        raise HTTPException(
            status_code=409,
            detail=f"Job {job_code} has open return follow-ups; find or write them off before deleting it",
        )
    _cancel_job_partner_subrentals(db, job, strict=True)
    db.delete(job)
    db.commit()
    record_activity(
        db,
        user_id=current_user.id,
        entity_type="job",
        entity_id=job_id,
        action="delete",
        message_format="job_deleted",
        message_params={"jobCode": job_code},
        details={"job_code": job_code},
    )
    emit_realtime_event("jobs.updated", {"entity": "job", "action": "delete", "id": job_id})
    deleted_total.labels(entity="job").inc()
    entities_count.labels(entity="job").dec()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _generate_next_job_code(db: Session, prefix: str = "JOB-") -> str:
    existing_codes = db.scalars(select(Job.job_code).where(Job.job_code.like(f"{prefix}%"))).all()
    max_number = 0
    width = 4

    for code in existing_codes:
        if not code:
            continue
        suffix = code[len(prefix):]
        if not re.fullmatch(r"\d+", suffix):
            continue
        max_number = max(max_number, int(suffix))
        width = max(width, len(suffix))

    return f"{prefix}{max_number + 1:0{width}d}"


def _job_by_external_link(db: Session, source: str, reference: str) -> Job | None:
    return db.scalar(
        select(Job).join(JobExternalLink).where(JobExternalLink.source == source, JobExternalLink.reference == reference)
    )


def _retried_create_or_conflict(existing: Job, data: dict, source: str, reference: str) -> Job:
    """A create whose link already names a job: a retry gets that job back.

    It counts as a retry only with the same job code (a client like Stagewire
    derives the code from its own id); a different job is refused, not dropped.
    """
    if (data.get("job_code") or "").strip() == existing.job_code:
        return existing
    raise HTTPException(status_code=409, detail=f"{source} reference {reference} is linked to job {existing.job_code}")


def _set_external_link(db: Session, job: Job, source: str, reference: str) -> None:
    """Point the job's link for ``source`` at ``reference`` (one link per source).

    An app's id names one job, so when the app links it to this job (e.g. Stagewire
    relinks its job to another rental job) the link moves here from the old job.
    """
    owner = _job_by_external_link(db, source, reference)
    if owner is not None and owner.id != job.id:
        stale = next(row for row in owner.external_links if row.source == source)
        owner.external_links.remove(stale)
        db.flush()
    link = next((row for row in job.external_links if row.source == source), None)
    if link is None:
        job.external_links.append(JobExternalLink(source=source, reference=reference))
    else:
        link.reference = reference


def _prepare_job_payload(data: dict, db: Session) -> dict:
    prepared = dict(data)

    if "job_code" in prepared and prepared["job_code"] is not None:
        prepared["job_code"] = prepared["job_code"].strip()
        if not prepared["job_code"]:
            raise HTTPException(status_code=400, detail="Job code is required")

    for field in ("description", "company_name", "venue_name", "notes"):
        if field in prepared:
            prepared[field] = _clean_text(prepared[field])

    if "invoice_paid" in prepared:
        invoice_paid = bool(prepared.get("invoice_paid"))
        if invoice_paid and not prepared.get("invoice_paid_at"):
            prepared["invoice_paid_at"] = date.today()
        if not invoice_paid and "invoice_paid_at" not in prepared:
            prepared["invoice_paid_at"] = None
    elif prepared.get("invoice_paid_at"):
        prepared["invoice_paid"] = True

    if "company_id" in prepared:
        company_id = prepared["company_id"]
        if company_id is not None:
            company = db.get(Company, company_id)
            if company is None:
                raise HTTPException(status_code=404, detail="Company not found")
            prepared["company_name"] = company.name
        elif "company_name" not in prepared:
            prepared["company_name"] = None

    if "project_id" in prepared:
        project_id = prepared["project_id"]
        if project_id is not None:
            project = db.get(Project, project_id)
            if project is None:
                raise HTTPException(status_code=404, detail="Project not found")

    if "venue_id" in prepared:
        venue_id = prepared["venue_id"]
        if venue_id is not None:
            venue = db.get(Venue, venue_id)
            if venue is None:
                raise HTTPException(status_code=404, detail="Venue not found")
            prepared["venue_name"] = venue.name
        elif "venue_name" not in prepared:
            prepared["venue_name"] = None

    return prepared


async def _get_productionplanner_client(db: Session) -> ProductionPlannerClient | None:
    """Get ProductionPlanner client configured from database settings."""
    from app.domain.settings.router import _get_or_create_setting, DEFAULT_INTEGRATIONS
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    parsed = _parse_integrations(setting.value_json)
    pp_config = parsed.get("productionplanner", {}) if isinstance(parsed, dict) else {}
    if not pp_config.get("enabled"):
        return None
    api_key = pp_config.get("api_key") or settings.productionplanner_api_key
    base_url = pp_config.get("base_url") or settings.productionplanner_base_url
    return ProductionPlannerClient(api_key=api_key, base_url=base_url)


async def _sync_job_to_productionplanner(job: Job, db: Session) -> ProductionPlannerSyncResponse:
    """Sync a job to ProductionPlanner as a project."""
    client = await _get_productionplanner_client(db)
    if client is None:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner integration is disabled",
        )
    if not client.api_key:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner API key not configured",
        )
    project_name = f"{job.job_code} - {job.company_name or job.venue_name or 'Job'}"
    description_parts = []
    if job.description:
        description_parts.append(job.description)
    if job.venue_name:
        description_parts.append(f"Venue: {job.venue_name}")
    if job.location_in_venue:
        description_parts.append(f"Location: {job.location_in_venue}")
    if job.project_id:
        linked_project = db.get(Project, job.project_id)
        if linked_project:
            description_parts.append(f"Project: {linked_project.name}")

    description = "\n\n".join(description_parts) if description_parts else ""

    async with client:
        if job.productionplanner_project_id:
            await client.update_project(
                job.productionplanner_project_id,
                name=project_name,
                description=description,
            )
            pp_project_id = job.productionplanner_project_id
            date_entries: list[tuple[str, str]] = []
            if job.start_date:
                date_entries.append((job.start_date.isoformat(), "Job Start"))
            if job.end_date and job.end_date != job.start_date:
                date_entries.append((job.end_date.isoformat(), "Job End"))
            await client.sync_project_dates(pp_project_id, date_entries)
        else:
            pp_project = await client.create_project(
                name=project_name,
                description=description,
                timezone="UTC",
            )
            pp_project_id = pp_project.get("data", {}).get("id")
            if not pp_project_id:
                return ProductionPlannerSyncResponse(
                    success=False,
                    message="Failed to create project in ProductionPlanner",
                )

            if job.start_date:
                await client.add_date(
                    pp_project_id, job.start_date.isoformat(), "Job Start"
                )
            if job.end_date and job.end_date != job.start_date:
                await client.add_date(
                    pp_project_id, job.end_date.isoformat(), "Job End"
                )

            if job.venue_id:
                venue = db.get(Venue, job.venue_id)
                if venue:
                    details = []
                    if venue.address:
                        details.append(venue.address)
                    if venue.city:
                        details.append(venue.city)
                    if venue.country:
                        details.append(venue.country)
                    await client.add_location(
                        pp_project_id, venue.name, "physical", ", ".join(details)
                    )

            task_labels = [
                f"{req.product.name} x{req.quantity_required}"
                for req in job.requirements
                if req.quantity_required > 0 and req.product
            ]
            for task_label in batch_task_labels(task_labels):
                await client.add_task(pp_project_id, task_label)

    job.productionplanner_project_id = pp_project_id
    db.commit()

    return ProductionPlannerSyncResponse(
        success=True,
        message="Successfully synced to ProductionPlanner",
        productionplanner_project_id=pp_project_id,
        productionplanner_url=f"https://app.productionplanner.io/projects/{pp_project_id}",
    )


@router.post("/{job_id}/sync-productionplanner", response_model=ProductionPlannerSyncResponse)
async def sync_job_to_productionplanner(
    job_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_editor)
) -> ProductionPlannerSyncResponse:
    """Create or update a ProductionPlanner project from this job."""
    job = db.scalar(
        select(Job)
        .where(Job.id == job_id)
        .options(selectinload(Job.requirements).selectinload(JobRequirement.product))
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    try:
        result = await _sync_job_to_productionplanner(job, db)
        if result.success:
            record_activity(
                db,
                user_id=current_user.id,
                entity_type="job",
                entity_id=job.id,
                action="sync_productionplanner",
                message_format="job_synced_productionplanner",
                message_params={"jobCode": job.job_code},
                details={"productionplanner_project_id": result.productionplanner_project_id},
            )
        return result
    except ProductionPlannerError as e:
        return ProductionPlannerSyncResponse(success=False, message=e.message)
    except Exception:
        raise


@router.get("/{job_id}/productionplanner", response_model=ProductionPlannerSyncResponse)
async def get_job_productionplanner_info(
    job_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
) -> ProductionPlannerSyncResponse:
    """Get ProductionPlanner project info for this job (overview at a glance)."""
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if not job.productionplanner_project_id:
        return ProductionPlannerSyncResponse(
            success=False,
            message="Job not yet synced to ProductionPlanner",
        )

    pp_project_id = job.productionplanner_project_id
    pp_project_url = f"https://app.productionplanner.io/projects/{pp_project_id}" if pp_project_id else None

    client = await _get_productionplanner_client(db)
    if client is None:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner integration is disabled",
            productionplanner_project_id=pp_project_id,
            productionplanner_url=pp_project_url,
        )
    if not client.api_key:
        return ProductionPlannerSyncResponse(
            success=False,
            message="ProductionPlanner API key not configured",
            productionplanner_project_id=pp_project_id,
            productionplanner_url=pp_project_url,
        )

    async with client:
        try:
            project = await client.get_project(job.productionplanner_project_id)
            data = project.get("data", {})
            return ProductionPlannerSyncResponse(
                success=True,
                message=f"Project: {data.get('name', 'Unknown')}",
                productionplanner_project_id=pp_project_id,
                productionplanner_url=pp_project_url,
            )
        except ProductionPlannerError as e:
            return ProductionPlannerSyncResponse(
                success=False,
                message=f"Failed to fetch project: {e.message}",
                productionplanner_project_id=pp_project_id,
                productionplanner_url=pp_project_url,
            )


@router.get("/requirements", response_model=list[JobRequirementRead])
def list_requirements(
    db: Session = Depends(get_db),
    job_id: int | None = Query(default=None, description="Only this job's requirements"),
) -> list[JobRequirement]:
    stmt = select(JobRequirement).order_by(JobRequirement.id)
    if job_id is not None:
        stmt = stmt.where(JobRequirement.job_id == job_id)
    return list(db.scalars(stmt).all())


@router.post("/requirements", response_model=JobRequirementRead)
def create_requirement(payload: JobRequirementCreate, db: Session = Depends(get_db), user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)) -> JobRequirement:
    req = JobRequirement(**payload.model_dump(), source=_requirement_source(user))
    db.add(req)
    db.commit()
    db.refresh(req)
    record_action(
        db,
        entity_type="job_requirement",
        entity_id=req.id,
        action="create",
        payload=payload.model_dump(mode="json"),
        actor=user,
        meta=meta,
    )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "requirement", "action": "create", "id": req.id, "job_id": req.job_id})
    return req


@router.delete("/requirements/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(
    requirement_id: int, db: Session = Depends(get_db), user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)
) -> Response:
    req = db.get(JobRequirement, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Job requirement not found")
    job_id = req.job_id
    payload = capture_before(req, req.__table__.columns.keys())
    db.delete(req)
    db.commit()
    record_action(
        db,
        entity_type="job_requirement",
        entity_id=requirement_id,
        action="delete",
        payload=payload,
        actor=user,
        meta=meta,
    )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "requirement", "action": "delete", "id": requirement_id, "job_id": job_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/requirements/{requirement_id}", response_model=JobRequirementRead)
def update_requirement(
    requirement_id: int, payload: JobRequirementUpdate, db: Session = Depends(get_db), user: User = Depends(require_editor), meta: AutoSaveMeta | None = Depends(get_autosave_meta)
) -> JobRequirement:
    req = db.get(JobRequirement, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Job requirement not found")
    data = payload.model_dump(exclude_unset=True)
    before = capture_before(req, data)
    for key, value in data.items():
        setattr(req, key, value)
    db.commit()
    db.refresh(req)
    record_change(
        db,
        entity_type="job_requirement",
        entity_id=req.id,
        before=before,
        after=capture_before(req, list(before)),
        actor=user,
        meta=meta,
    )
    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "requirement", "action": "update", "id": req.id, "job_id": req.job_id})
    return req


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: int, db: Session = Depends(get_db)) -> Job:
    """Return a single job by id (used by the job detail page and quote builder)."""
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.put("/{job_id}/requirements/bulk", response_model=list[JobRequirementRead])
def bulk_upsert_requirements(job_id: int, payload: JobRequirementBulkUpsert, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> list[JobRequirement]:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    incoming = payload.items or []

    def _item_key(item):
        return (item.product_id, item.vendor_product_id)

    incoming_by_key: dict[tuple[int | None, int | None], JobRequirementBulkItem] = {}
    for item in incoming:
        if item.quantity_required < 0 or item.quantity_picked < 0:
            raise HTTPException(status_code=400, detail="quantities cannot be negative")
        if item.product_id is not None:
            product = db.get(Product, item.product_id)
            if product is None:
                raise HTTPException(status_code=404, detail=f"Product not found: {item.product_id}")
        if item.vendor_product_id is not None:
            vendor_product = db.get(VendorProduct, item.vendor_product_id)
            if vendor_product is None:
                raise HTTPException(status_code=404, detail=f"Vendor product not found: {item.vendor_product_id}")
        incoming_by_key[_item_key(item)] = item

    existing = list(db.scalars(select(JobRequirement).where(JobRequirement.job_id == job_id)).all())
    existing_by_key = {_item_key(req): req for req in existing}

    # Picked counts belong to scanning, not to this editor: the job page sends
    # the counts it loaded, which are stale as soon as the warehouse scans, and
    # writing them back erased scan progress. They are never taken from here.
    for key, item in incoming_by_key.items():
        existing_req = existing_by_key.get(key)
        unit_price = item.unit_price if item.unit_price is not None else (existing_req.unit_price if existing_req else None)
        if existing_req is None:
            db.add(
                JobRequirement(
                    job_id=job_id,
                    product_id=item.product_id,
                    vendor_product_id=item.vendor_product_id,
                    unit_price=unit_price,
                    quantity_required=item.quantity_required,
                    quantity_picked=0,
                    is_scannable=item.is_scannable,
                    notes=item.notes,
                )
            )
            continue

        existing_req.product_id = item.product_id
        existing_req.vendor_product_id = item.vendor_product_id
        existing_req.unit_price = unit_price
        existing_req.quantity_required = item.quantity_required
        existing_req.is_scannable = item.is_scannable
        existing_req.notes = item.notes

    for req in existing:
        if _item_key(req) in incoming_by_key:
            continue
        # An editor's stale tab submits only the rows it loaded. Requirements pushed by
        # an integration (Stagewire) are not in that set even though they exist on the
        # server, so they must survive; the integration owns their lifecycle.
        if req.source == "external":
            continue
        # Devices are out on this line (scanned while the page was open, possibly
        # a product added by the scan itself): keep it so they can be scanned
        # back in against it. Removing a line on purpose sets its quantity to 0.
        if int(req.quantity_picked or 0) > 0:
            continue
        db.delete(req)

    db.commit()
    emit_realtime_event("jobs.updated", {"entity": "requirement", "action": "bulk_upsert", "job_id": job_id})
    return list(db.scalars(select(JobRequirement).where(JobRequirement.job_id == job_id).order_by(JobRequirement.id)).all())


@router.post("/{job_id}/requirements", response_model=JobRequirementRead)
def create_job_requirement(
    job_id: int,
    payload: JobRequirementCreateBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_editor),
) -> JobRequirement:
    """Add a single requirement to a job (Stagewire gear push-back).

    Accepts a product reference by ``product_id`` or ``sku`` (resolved to a
    product_id), mirroring Stagewire's ``StockwireAdditionItem``. The requirement
    records the *need* for the gear; it does not create a rental booking.
    """
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    product_id = payload.product_id
    if product_id is None and payload.sku:
        sku = str(payload.sku or "").strip()
        product = db.scalars(select(Product).where(Product.sku.ilike(sku))).first()
        if product is None:
            raise HTTPException(status_code=404, detail=f"Product not found for SKU: {payload.sku}")
        product_id = product.id
    if product_id is not None:
        if db.get(Product, product_id) is None:
            raise HTTPException(status_code=404, detail=f"Product not found: {product_id}")
    if payload.vendor_product_id is not None:
        if db.get(VendorProduct, payload.vendor_product_id) is None:
            raise HTTPException(status_code=404, detail=f"Vendor product not found: {payload.vendor_product_id}")

    req = JobRequirement(
        job_id=job_id,
        product_id=product_id,
        vendor_product_id=payload.vendor_product_id,
        unit_price=payload.unit_price,
        quantity_required=payload.quantity_required,
        quantity_picked=payload.quantity_picked,
        is_scannable=payload.is_scannable,
        notes=payload.notes,
        label=payload.label,
        source=_requirement_source(user),
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    emit_realtime_event("jobs.updated", {"entity": "requirement", "action": "create", "id": req.id, "job_id": job_id})
    return req


# ── Eventory Rental Job Creation ─────────────────────────────────────────────


class CreateEventoryRentalsRequest(BaseModel):
    instance_id: str


@router.post("/{job_id}/create-eventory-rentals", response_model=JobRead)
def create_eventory_rentals(
    job_id: int,
    payload: CreateEventoryRentalsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> JobRead:
    job = db.execute(
        select(Job).where(Job.id == job_id).with_for_update()
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    integrations = _parse_integrations(_get_integrations_json(db))
    instances = integrations.get("eventory_instances", [])
    instance = next((i for i in instances if i.get("id") == payload.instance_id), None)
    if not instance:
        raise HTTPException(status_code=404, detail="Eventory instance not found")

    if not instance.get("create_jobs"):
        raise HTTPException(status_code=400, detail="Job creation is disabled for this Eventory instance")

    rental_customer_id = str(instance.get("rental_customer_id") or "").strip()
    if not rental_customer_id:
        raise HTTPException(status_code=400, detail="Rental customer ID is not configured for this Eventory instance")

    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    username = str(instance.get("username") or "").strip()
    password = str(instance.get("password") or "").strip()
    token_endpoint = str(instance.get("token_endpoint") or "").strip()

    oauth_token = ""
    if username and password:
        oauth_token = _fetch_eventory_token(api_url, token_endpoint, username, password)

    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    _eventory_set_headers(headers, oauth_token, api_key)

    requirements = list(db.scalars(
        select(JobRequirement)
        .where(JobRequirement.job_id == job_id)
        .options(selectinload(JobRequirement.product))
    ).all())

    instance_id = payload.instance_id
    rental_reqs = [
        r for r in requirements
        if r.product
        and r.product.is_rental_product
        and r.product.external_reference
        and r.product.external_reference.startswith(f"{instance_id}:")
    ]

    if not rental_reqs:
        raise HTTPException(status_code=400, detail="No Eventory rental products found for this instance")

    if not job.start_date or not job.end_date:
        raise HTTPException(
            status_code=400,
            detail="Job must have start and end dates to create an Eventory booking. Please set dates on the job first.",
        )

    eventory_job_id = _create_eventory_job(
        api_url, headers, job, rental_customer_id
    )

    pack_list_id = _create_eventory_pack_list(
        api_url, headers, eventory_job_id, job.job_code
    )

    for req in rental_reqs:
        external_ref = req.product.external_reference or ""
        eventory_rental_id = external_ref.split(":", 1)[1] if ":" in external_ref else ""
        if not eventory_rental_id:
            continue
        _create_eventory_pack_list_rental(
            api_url, headers, pack_list_id, eventory_rental_id, req.quantity_required
        )

    eventory_ids = json.loads(job.eventory_job_ids or "{}") if job.eventory_job_ids else {}
    eventory_ids[instance_id] = eventory_job_id
    job.eventory_job_ids = json.dumps(eventory_ids)
    db.commit()
    db.refresh(job)

    emit_realtime_event("jobs.updated", {"entity": "job", "action": "update", "id": job_id})
    return JobRead.model_validate(job)


@router.post("/{job_id}/update-eventory-rentals", response_model=JobRead)
def update_eventory_rentals(
    job_id: int,
    payload: CreateEventoryRentalsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> JobRead:
    job = db.execute(
        select(Job).where(Job.id == job_id).with_for_update()
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if not job.start_date or not job.end_date:
        raise HTTPException(
            status_code=400,
            detail="Job must have start and end dates to update an Eventory booking.",
        )

    eventory_ids = json.loads(job.eventory_job_ids or "{}") if job.eventory_job_ids else {}
    eventory_job_id = eventory_ids.get(payload.instance_id)
    if not eventory_job_id:
        raise HTTPException(status_code=400, detail="No Eventory booking found for this instance. Create one first.")

    integrations = _parse_integrations(_get_integrations_json(db))
    instances = integrations.get("eventory_instances", [])
    instance = next((i for i in instances if i.get("id") == payload.instance_id), None)
    if not instance:
        raise HTTPException(status_code=404, detail="Eventory instance not found")

    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    username = str(instance.get("username") or "").strip()
    password = str(instance.get("password") or "").strip()
    token_endpoint = str(instance.get("token_endpoint") or "").strip()

    oauth_token = ""
    if username and password:
        oauth_token = _fetch_eventory_token(api_url, token_endpoint, username, password)

    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    _eventory_set_headers(headers, oauth_token, api_key)

    requirements = list(db.scalars(
        select(JobRequirement)
        .where(JobRequirement.job_id == job_id)
        .options(selectinload(JobRequirement.product))
    ).all())

    instance_id = payload.instance_id
    rental_reqs = [
        r for r in requirements
        if r.product
        and r.product.is_rental_product
        and r.product.external_reference
        and r.product.external_reference.startswith(f"{instance_id}:")
    ]

    _update_eventory_job(api_url, headers, eventory_job_id, job)

    pack_list_id = _get_or_create_eventory_pack_list(
        api_url, headers, eventory_job_id, job.job_code
    )

    _sync_eventory_pack_list_rentals(
        api_url, headers, pack_list_id, rental_reqs, instance_id
    )

    emit_realtime_event("jobs.updated", {"entity": "job", "action": "update", "id": job_id})
    return JobRead.model_validate(job)


class VerifyEventoryRequest(BaseModel):
    instance_id: str
    eventory_job_id: str


class VerifyEventoryResponse(BaseModel):
    exists: bool


@router.post("/verify-eventory-job", response_model=VerifyEventoryResponse)
def verify_eventory_job(
    payload: VerifyEventoryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> VerifyEventoryResponse:
    integrations = _parse_integrations(_get_integrations_json(db))
    instances = integrations.get("eventory_instances", [])
    instance = next((i for i in instances if i.get("id") == payload.instance_id), None)
    if not instance:
        return VerifyEventoryResponse(exists=False)

    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    username = str(instance.get("username") or "").strip()
    password = str(instance.get("password") or "").strip()
    token_endpoint = str(instance.get("token_endpoint") or "").strip()

    oauth_token = ""
    if username and password:
        try:
            oauth_token = _fetch_eventory_token(api_url, token_endpoint, username, password)
        except Exception:
            return VerifyEventoryResponse(exists=False)

    headers = {"Accept": "application/json"}
    _eventory_set_headers(headers, oauth_token, api_key)

    job_url = urljoin(api_url.rstrip("/") + "/", f"jobs/{payload.eventory_job_id}")
    req = Request(job_url, headers=headers, method="GET")
    try:
        with _open_outbound_integration_request(req, timeout=10) as resp:
            status_code = getattr(resp, "status", 200)
            if status_code == 200:
                data = json.loads(resp.read().decode("utf-8") or "{}")
                return VerifyEventoryResponse(exists=bool(data.get("id")))
            return VerifyEventoryResponse(exists=False)
    except Exception:
        # Network or parsing error — treat as not found
        return VerifyEventoryResponse(exists=False)


def _get_integrations_json(db: Session) -> str:
    from app.domain.settings.models import AppSetting
    setting = db.execute(select(AppSetting).where(AppSetting.key == INTEGRATIONS_KEY)).scalar_one_or_none()
    return setting.value_json or "{}" if setting else "{}"


def _create_eventory_job(api_url: str, headers: dict, job: Job, customer_id: str) -> str:
    job_url = urljoin(api_url.rstrip("/") + "/", "jobs")
    body = json.dumps({
        "name": job.job_code,
        "customer_id": customer_id,
        "startDate": job.start_date.isoformat() if job.start_date else None,
        "endDate": job.end_date.isoformat() if job.end_date else None,
        "status": "quotation",
        "note": f"Created from Stockwire job {job.job_code}",
    }).encode("utf-8")
    req = Request(job_url, data=body, headers=headers, method="POST")
    try:
        with _open_outbound_integration_request(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            job_id = str(data.get("id") or "").strip()
            if not job_id:
                raise HTTPException(status_code=502, detail=f"Eventory API returned no job ID: {data}")
            return job_id
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable — use reason phrase instead
                pass
        raise HTTPException(
            status_code=502,
            detail=f"Eventory job creation failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except (URLError, Exception) as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Eventory job: {exc}")


def _create_eventory_pack_list(api_url: str, headers: dict, eventory_job_id: str, job_code: str) -> str:
    pl_url = urljoin(api_url.rstrip("/") + "/", "pack-lists")
    body = json.dumps({
        "name": f"Stockwire - {job_code}",
        "job_id": eventory_job_id,
    }).encode("utf-8")
    req = Request(pl_url, data=body, headers=headers, method="POST")
    try:
        with _open_outbound_integration_request(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            pl_id = str(data.get("id") or "").strip()
            if not pl_id:
                raise HTTPException(status_code=502, detail=f"Eventory API returned no pack list ID: {data}")
            return pl_id
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable
                pass
        raise HTTPException(
            status_code=502,
            detail=f"Eventory pack list creation failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except (URLError, Exception) as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Eventory pack list: {exc}")


def _create_eventory_pack_list_rental(
    api_url: str, headers: dict, pack_list_id: str, rental_id: str, quantity: int
) -> None:
    plr_url = urljoin(api_url.rstrip("/") + "/", "pack-list-rentals")
    body = json.dumps({
        "packList_id": pack_list_id,
        "rental_id": rental_id,
        "quantity": quantity,
    }).encode("utf-8")
    req = Request(plr_url, data=body, headers=headers, method="POST")
    try:
        with _open_outbound_integration_request(req, timeout=15) as resp:
            status_code = getattr(resp, "status", 200)
            if status_code and status_code >= 400:
                error_body = ""
                try:
                    error_body = resp.read().decode("utf-8", errors="replace")
                except Exception:
                    # Response body may be unreadable
                    pass
                raise HTTPException(
                    status_code=502,
                    detail=f"Eventory pack list rental failed (HTTP {status_code}): {error_body}"
                )
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable
                pass
        raise HTTPException(
            status_code=502,
            detail=f"Eventory pack list rental failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except (URLError, Exception) as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Eventory pack list rental: {exc}")


def _update_eventory_job(api_url: str, headers: dict, eventory_job_id: str, job: Job) -> None:
    job_url = urljoin(api_url.rstrip("/") + "/", f"jobs/{eventory_job_id}")
    body = json.dumps({
        "name": job.job_code,
        "startDate": job.start_date.isoformat() if job.start_date else None,
        "endDate": job.end_date.isoformat() if job.end_date else None,
    }).encode("utf-8")
    req = Request(job_url, data=body, headers=headers, method="PUT")
    try:
        with _open_outbound_integration_request(req, timeout=15) as resp:
            pass
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable
                pass
        raise HTTPException(
            status_code=502,
            detail=f"Eventory job update failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except (URLError, Exception) as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update Eventory job: {exc}")


def _get_or_create_eventory_pack_list(api_url: str, headers: dict, eventory_job_id: str, job_code: str) -> str:
    list_url = urljoin(api_url.rstrip("/") + "/", "jobs/list")
    req = Request(list_url, headers=headers, method="GET")
    try:
        with _open_outbound_integration_request(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "[]")
            if isinstance(data, list):
                for item in data:
                    if str(item.get("id") or "") == eventory_job_id:
                        pack_lists = item.get("packLists") or []
                        if pack_lists:
                            return str(pack_lists[0].get("id") or "")
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        pass

    return _create_eventory_pack_list(api_url, headers, eventory_job_id, job_code)


def _sync_eventory_pack_list_rentals(
    api_url: str, headers: dict, pack_list_id: str, rental_reqs: list, instance_id: str
) -> None:
    list_url = urljoin(api_url.rstrip("/") + "/", f"pack-lists/details/{pack_list_id}")
    req = Request(list_url, headers=headers, method="GET")
    existing_rentals = {}
    try:
        with _open_outbound_integration_request(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            for item in data.get("rentals") or []:
                rental_id = str(item.get("rental_id") or item.get("id") or "")
                if rental_id:
                    existing_rentals[rental_id] = str(item.get("id") or "")
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        pass

    desired_rental_ids = set()
    for req in rental_reqs:
        external_ref = req.product.external_reference or ""
        eventory_rental_id = external_ref.split(":", 1)[1] if ":" in external_ref else ""
        if eventory_rental_id:
            desired_rental_ids.add(eventory_rental_id)

    for rental_id, plr_id in existing_rentals.items():
        if rental_id not in desired_rental_ids:
            _delete_eventory_pack_list_rental(api_url, headers, plr_id)

    for req in rental_reqs:
        external_ref = req.product.external_reference or ""
        eventory_rental_id = external_ref.split(":", 1)[1] if ":" in external_ref else ""
        if not eventory_rental_id:
            continue
        if eventory_rental_id in existing_rentals:
            plr_id = existing_rentals[eventory_rental_id]
            _update_eventory_pack_list_rental(api_url, headers, plr_id, req.quantity_required)
        else:
            _create_eventory_pack_list_rental(
                api_url, headers, pack_list_id, eventory_rental_id, req.quantity_required
            )


def _delete_eventory_pack_list_rental(api_url: str, headers: dict, plr_id: str) -> None:
    url = urljoin(api_url.rstrip("/") + "/", f"pack-list-rentals/{plr_id}")
    req = Request(url, headers=headers, method="DELETE")
    try:
        with _open_outbound_integration_request(req, timeout=10) as resp:
            pass
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        pass


def _update_eventory_pack_list_rental(api_url: str, headers: dict, plr_id: str, quantity: int) -> None:
    url = urljoin(api_url.rstrip("/") + "/", f"pack-list-rentals/{plr_id}")
    body = json.dumps({"quantity": quantity}).encode("utf-8")
    req = Request(url, data=body, headers=headers, method="PUT")
    try:
        with _open_outbound_integration_request(req, timeout=10) as resp:
            pass
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        pass
