"""Stockwire partner servers: customer search."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.settings.connection_tests import _get_stockwire_instance_config
from app.domain.settings.outbound import (
    _ensure_public_response_peer,
    _is_disallowed_outbound_peer_error,
    _open_outbound_integration_request,
)
from app.domain.settings.schemas import (
    StockwireCustomerRead,
    StockwireCustomersRead,
)

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])


@router.get("/integrations/stockwire/{instance_id}/customers", response_model=StockwireCustomersRead)
def stockwire_customers_search(
    instance_id: str,
    q: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> StockwireCustomersRead:
    config = _get_stockwire_instance_config(db, instance_id)
    api_url = str(config.get("api_url") or "").strip().rstrip("/")
    api_key = str(config.get("api_key") or "").strip()

    if not api_url:
        raise HTTPException(status_code=400, detail="Stockwire instance API URL is not configured")

    # Validate and reconstruct URL from parsed components to prevent SSRF via URL manipulation
    parsed_url = urlparse(api_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise HTTPException(status_code=400, detail="Stockwire instance API URL is invalid")
    netloc = parsed_url.hostname
    if parsed_url.port:
        netloc = f"{netloc}:{parsed_url.port}"
    customers_url = f"{parsed_url.scheme}://{netloc}/api/v1/customers"
    headers: dict[str, str] = {
        "User-Agent": "stockwire-rental-integration/1.0",
        "Accept": "application/json",
    }
    if api_key:
        headers["X-API-Key"] = api_key

    req = Request(customers_url, headers=headers, method="GET")
    try:
        with _open_outbound_integration_request(req, timeout=10) as response:
            _ensure_public_response_peer(response, "Remote instance")
            status_code = int(getattr(response, "status", 0) or 0)
            if status_code == 401 or status_code == 403:
                raise HTTPException(status_code=502, detail="Remote instance rejected credentials. Check API key.")
            if status_code >= 400:
                raise HTTPException(status_code=502, detail=f"Remote instance returned status {status_code}")
            try:
                raw_customers = json.loads((response.read() or b"[]").decode("utf-8"))
            except Exception as exc:
                raise HTTPException(status_code=502, detail="Remote instance returned invalid JSON") from exc
    except HTTPError as exc:
        try:
            try:
                _ensure_public_response_peer(exc, "Remote instance")
            except HTTPException as peer_exc:
                raise HTTPException(status_code=502, detail=str(peer_exc.detail)) from peer_exc
            status_code = int(getattr(exc, "code", 0) or 0)
            if status_code == 401 or status_code == 403:
                raise HTTPException(status_code=502, detail="Remote instance rejected credentials. Check API key.")
            raise HTTPException(status_code=502, detail=f"Remote instance returned status {status_code}")
        finally:
            exc.close()
    except URLError as exc:
        if _is_disallowed_outbound_peer_error(exc):
            raise HTTPException(status_code=502, detail="Remote instance connected to a non-public IP address") from exc
        raise HTTPException(
            status_code=502,
            detail=f"Failed to reach remote instance: {exc.reason if hasattr(exc, 'reason') else str(exc)}",
        ) from exc

    if not isinstance(raw_customers, list):
        raise HTTPException(status_code=502, detail="Unexpected response format from remote instance")

    search_lower = (q or "").strip().lower()
    results: list[StockwireCustomerRead] = []
    for item in raw_customers:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        if search_lower and search_lower not in name.lower() and search_lower not in str(item.get("email") or "").lower():
            continue
        results.append(StockwireCustomerRead(
            id=int(item.get("id") or 0),
            name=name,
            email=str(item.get("email") or "").strip() or None,
            phone=str(item.get("phone") or "").strip() or None,
            city=str(item.get("city") or "").strip() or None,
            country=str(item.get("country") or "").strip() or None,
        ))
        if len(results) >= 50:
            break

    return StockwireCustomersRead(customers=results, count=len(results))
