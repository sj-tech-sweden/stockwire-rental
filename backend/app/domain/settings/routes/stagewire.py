"""Stagewire instances, customer search, job links and deep links."""

import hmac
import json
import logging
from types import SimpleNamespace
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.customers.models import Company
from app.domain.integrations.deeplink import (
    VENUE_LINKS_SCOPE,
    peek_deeplink_instance_id,
    sign_deeplink,
    sign_request,
    verify_deeplink,
)
from app.domain.jobs.models import Job
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.connection_tests import (
    _get_stagewire_instance_config,
    _stagewire_base_url,
    _test_stagewire_connection,
)
from app.domain.settings.outbound import _validate_url_port
from app.domain.settings.schemas import (
    IntegrationConnectionTestRead,
    StagewireDeeplinkRead,
    StagewireInboundRegisterBody,
    StagewireInstanceOut,
    StagewireInstancesUpdate,
    StagewireInstanceTestBody,
    StagewireVenueLinkRead,
    StockwireCustomerRead,
    StockwireCustomersRead,
)
from app.domain.settings.store import (
    DEFAULT_INTEGRATIONS,
    INTEGRATIONS_KEY,
    _get_or_create_setting,
    _normalize_instance_identifier,
    _normalize_stagewire_instances,
    _parse_integrations,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])
public_router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/integrations/stagewire/{instance_id}/customers", response_model=StockwireCustomersRead)
def stagewire_customers_search(
    instance_id: str,
    q: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> StockwireCustomersRead:
    """Return stockwire-rental customers available to a linked Stagewire workspace.

    Unlike the stockwire supplier integration (which proxies a remote instance),
    Stagewire queries stockwire-rental for *its* customers so a Stagewire job can
    be tagged with the rental customer it belongs to.
    """
    _get_stagewire_instance_config(db, instance_id)  # validates the instance exists
    search_lower = (q or "").strip().lower()
    # Customers are companies flagged as customers since the legacy Customer model was removed.
    stmt = select(Company).where(Company.is_customer.is_(True))
    if search_lower:
        stmt = stmt.where(Company.name.ilike(f"%{search_lower}%"))
    stmt = stmt.order_by(Company.name).limit(50)
    customers = list(db.scalars(stmt).all())
    results = [
        StockwireCustomerRead(
            id=customer.id,
            name=customer.name,
            email=customer.email,
            phone=customer.phone,
            city=customer.city,
            country=customer.country,
        )
        for customer in customers
    ]
    return StockwireCustomersRead(customers=results, count=len(results))


def _active_stagewire_instance(db: Session) -> dict | None:
    """The first Stagewire instance that is enabled and has a URL and a key."""
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    return next(
        (
            i for i in (persisted.get("stagewire_instances") or [])
            if isinstance(i, dict) and i.get("enabled") and i.get("api_url") and i.get("api_key")
        ),
        None,
    )


@router.get("/integrations/stagewire/job-link/{job_id}")
def stagewire_job_link(job_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    """Signed URL that opens (or creates) the Stagewire job for this stockwire-rental job."""
    if db.get(Job, job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    instance = _active_stagewire_instance(db)
    if instance is None:
        raise HTTPException(status_code=400, detail="No enabled Stagewire instance is configured")
    token = sign_deeplink(
        str(instance["api_key"]),
        src="stockwire",
        job_id=job_id,
        instance_id=str(instance["id"]),
        ttl_seconds=60 * 60 * 24 * 7,
    )
    base = str(instance["api_url"]).rstrip("/")
    return {"url": f"{base}/api/v1/stockwire/deeplink/job?token={token}"}


@router.get("/integrations/stagewire/venue-links", response_model=list[StagewireVenueLinkRead])
def stagewire_venue_links(db: Session = Depends(get_db)) -> list[StagewireVenueLinkRead]:
    """The venues that are linked to a venue in Stagewire, with the page each one has there.

    Stagewire stores these links, so they are read from there each time. The list is empty when
    Stagewire isn't set up, can't be reached or is too old to answer: the venues work without it.
    """
    instance = _active_stagewire_instance(db)
    if instance is None:
        return []
    api_key = str(instance["api_key"])
    token = sign_request(api_key, scope=VENUE_LINKS_SCOPE, instance_id=str(instance["id"]))
    try:
        base_url = _stagewire_base_url(str(instance["api_url"]).strip(), api_key)
        response = httpx.get(
            f"{base_url}/api/v1/stockwire/deeplink/venues",
            headers={"Accept": "application/json", "Authorization": f"Bearer {token}"},
            timeout=5.0,
            follow_redirects=False,
        )
        response.raise_for_status()
        rows = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Could not read the linked venues from Stagewire: %s", exc)
        return []

    links: list[StagewireVenueLinkRead] = []
    for row in rows if isinstance(rows, list) else []:
        venue_id = str(row.get("stockwire_venue_id") or "") if isinstance(row, dict) else ""
        url = str(row.get("url") or "") if venue_id else ""
        # The URL becomes a link in the app, so only a web address may pass.
        if venue_id.isdecimal() and url.startswith(("https://", "http://")):
            links.append(
                StagewireVenueLinkRead(venue_id=int(venue_id), name=str(row.get("name") or ""), url=url)
            )
    return links


@router.get("/integrations/stagewire/deeplink", response_model=StagewireDeeplinkRead)
def resolve_stagewire_deeplink(
    token: str = Query(..., description="HMAC-signed deeplink token"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> StagewireDeeplinkRead:
    """Verify a Stagewire⇄stockwire-rental deeplink token and return the route.

    The token carries ``instance_id`` in its (unverified) payload so we can load
    the matching instance's API key and verify the HMAC. On success we return the
    in-app route to open the linked job.
    """
    instance_id = peek_deeplink_instance_id(token)
    if not instance_id:
        raise HTTPException(status_code=400, detail="Malformed deeplink token")
    instance = _get_stagewire_instance_config(db, instance_id)
    secret = str(instance.get("api_key") or "").strip()
    if not secret:
        raise HTTPException(status_code=400, detail="Stagewire instance has no API key configured")

    try:
        payload = verify_deeplink(secret, token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc))

    job_id = int(payload.get("job_id") or 0)
    src = str(payload.get("src") or "")
    # Route to the local job detail page for jobs that live on stockwire-rental.
    route = f"/jobs/{job_id}"
    return StagewireDeeplinkRead(
        src=src,
        job_id=job_id,
        instance_id=instance_id,
        route=route,
    )


def _stagewire_out(item: dict[str, object]) -> StagewireInstanceOut:
    return StagewireInstanceOut(
        id=str(item.get("id") or ""),
        name=str(item.get("name") or ""),
        enabled=bool(item.get("enabled")),
        api_url=item.get("api_url") if isinstance(item.get("api_url"), str) else None,
        has_api_key=bool(item.get("api_key")),
        default_customer_id=item.get("default_customer_id") if isinstance(item.get("default_customer_id"), int) else None,
    )


@router.get("/integrations/stagewire-instances", response_model=list[StagewireInstanceOut])
def list_stagewire_instances(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[StagewireInstanceOut]:
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    items = persisted.get("stagewire_instances") or []
    return [_stagewire_out(i) for i in items if isinstance(i, dict)]


@router.put("/integrations/stagewire-instances", response_model=list[StagewireInstanceOut])
def save_stagewire_instances(
    payload: StagewireInstancesUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[StagewireInstanceOut]:
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    persisted_list = persisted.get("stagewire_instances") or []
    if not isinstance(persisted_list, list):
        persisted_list = []
    normalized = _normalize_stagewire_instances(payload.instances, persisted_list)
    persisted["stagewire_instances"] = normalized
    setting.value_json = json.dumps(persisted)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "integrations", "action": "update", "id": None})
    return [_stagewire_out(i) for i in normalized]


@router.post(
    "/integrations/stagewire-instances/{instance_id}/test",
    response_model=IntegrationConnectionTestRead,
)
def test_stagewire_instance(
    instance_id: str,
    body: StagewireInstanceTestBody | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> IntegrationConnectionTestRead:
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    instances = persisted.get("stagewire_instances") or []
    match = next(
        (i for i in instances if isinstance(i, dict) and str(i.get("id")) == instance_id),
        None,
    )
    if match is None:
        raise HTTPException(status_code=404, detail="Stagewire instance not found")
    # Prefer unsaved draft values so the Test button validates edits before Save.
    api_url = (body.api_url if body and body.api_url is not None else match.get("api_url"))
    api_key = (body.api_key if body and body.api_key is not None else match.get("api_key"))
    request_like = SimpleNamespace(
        config=SimpleNamespace(api_url=api_url, api_key=api_key)
    )
    return _test_stagewire_connection(request_like, persisted)


@public_router.post(
    "/integrations/stagewire/register",
    response_model=StagewireInstanceOut,
    summary="Stagewire registers itself with stockwire-rental",
)
def register_stagewire_instance(
    body: StagewireInboundRegisterBody,
    db: Session = Depends(get_db),
) -> StagewireInstanceOut:
    """Inbound registration from Stagewire: update its instance (base_url + shared key)
    so stockwire-rental can call back and verify deeplinks.

    The shared key is entered in both systems by an admin, so registration only
    succeeds for an instance an admin already created here with that key (or,
    to rotate it, by presenting the stored key as ``current_api_key``). Unknown
    instances and instances without a stored key are refused."""
    api_key = (body.api_key or "").strip()
    if len(api_key) < 8:
        raise HTTPException(status_code=422, detail="api_key is too short")
    api_url = (body.base_url or "").strip()
    if not api_url:
        raise HTTPException(status_code=422, detail="base_url is required")
    _validate_url_port(api_url, "API URL")
    parsed = urlparse(api_url)
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=422, detail="Stagewire API URL must use http or https")

    instance_id = _normalize_instance_identifier(body.instance_id) or "stagewire-main"
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    instances = persisted.get("stagewire_instances") or []
    if not isinstance(instances, list):
        instances = []
    existing = next(
        (i for i in instances if isinstance(i, dict) and str(i.get("id") or "").strip() == instance_id),
        None,
    )
    stored_key = str(existing.get("api_key") or "").strip() if isinstance(existing, dict) else ""
    if not stored_key:
        raise HTTPException(
            status_code=403,
            detail=(
                "Unknown Stagewire instance. Add it with its shared key in stockwire-rental "
                "(Settings > Integrations > Stagewire) before registering."
            ),
        )
    # Re-registering requires the stored key, either as the key itself or (to rotate it)
    # as current_api_key.
    if not hmac.compare_digest(api_key.encode(), stored_key.encode()):
        if not hmac.compare_digest((body.current_api_key or "").strip().encode(), stored_key.encode()):
            raise HTTPException(
                status_code=403,
                detail=(
                    "This Stagewire instance already has a different key. Send current_api_key "
                    "with the stored key, or remove the instance in stockwire-rental first."
                ),
            )
    normalized = {
        "id": instance_id,
        "name": (body.name or "").strip() or instance_id,
        "enabled": True,
        "api_url": api_url,
        "api_key": api_key,
        "default_customer_id": body.default_customer_id
        if body.default_customer_id is not None
        else (existing.get("default_customer_id") if isinstance(existing, dict) else None),
    }
    new_list = [i for i in instances if str(i.get("id") or "").strip() != instance_id]
    new_list.append(normalized)
    persisted["stagewire_instances"] = new_list
    setting.value_json = json.dumps(persisted)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "integrations", "action": "update", "id": None})
    return _stagewire_out(normalized)


@public_router.get("/integrations/stagewire/open")
def open_stagewire_deeplink(
    token: str = Query(...), db: Session = Depends(get_db)
):
    """Browser entry point for a Stagewire deeplink: verify the token, redirect to the job.

    The Stagewire deeplink opens this rental *backend* URL directly in the browser. After
    verifying the signed token we 302-redirect to the rental frontend job page (using the
    backend's configured frontend base URL), so no separate frontend route is needed.
    """
    instance_id = peek_deeplink_instance_id(token)
    if not instance_id:
        raise HTTPException(status_code=400, detail="Malformed deeplink token")
    instance = _get_stagewire_instance_config(db, instance_id)
    secret = str(instance.get("api_key") or "").strip()
    if not secret:
        raise HTTPException(status_code=400, detail="Stagewire instance has no API key configured")
    try:
        payload = verify_deeplink(secret, token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if str(payload.get("src") or "") != "stagewire":
        raise HTTPException(status_code=400, detail="Invalid deeplink source")
    job_id = int(payload.get("job_id") or 0)
    if not job_id:
        raise HTTPException(status_code=400, detail="Deeplink has no job")
    redirect_url = f"{settings.effective_frontend_base_url}/jobs/{job_id}"
    return RedirectResponse(url=redirect_url, status_code=302)
