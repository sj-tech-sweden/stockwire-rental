"""Eventory API reads: the token request, the product catalogue and rental details.

Moved here from the settings router without changing what they do. The outbound-request safety
checks they use (``_open``, the public-peer and same-origin checks) still live in the settings
router, because the ProductionPlanner and partner code share them, and are reached through it
at call time.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request

from fastapi import HTTPException

from app.domain.integrations.eventory.protocol import _open, set_headers

logger = logging.getLogger(__name__)


def _settings():
    from app.domain.settings import outbound

    return outbound


def fetch_token(api_url: str, token_endpoint: str, username: str, password: str) -> str:
    base_origin = _settings()._url_origin(api_url)
    if base_origin is None:
        raise HTTPException(status_code=400, detail="Invalid API URL for token request")
    if base_origin[0] != "https":
        raise HTTPException(status_code=400, detail="API URL must use HTTPS for token requests")

    # Intentionally do not use user-provided token_endpoint as a request target.
    # Token probing is restricted to server-derived, same-origin endpoints.
    candidates = [
        urljoin(api_url.rstrip("/") + "/", "login-json"),
        urljoin(api_url.rstrip("/") + "/", "login"),
        urljoin(api_url.rstrip("/") + "/", "oauth/token"),
    ]

    last_error: Exception | None = None
    for candidate in candidates:
        if not _settings()._is_same_origin_url(candidate, base_origin):
            continue
        if not _settings()._is_public_http_url(candidate):
            raise HTTPException(
                status_code=400,
                detail="Token endpoint must be a valid public http(s) URL",
            )
        body = urlencode(
            {
                "grant_type": "password",
                "username": username,
                "password": password,
            }
        ).encode("utf-8")
        req = Request(
            candidate,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": "stockwire-rental-eventory-sync/1.0",
            },
            method="POST",
        )
        try:
            with _open(req, timeout=10) as resp:
                _settings()._ensure_public_response_peer(resp, "Token endpoint")
                payload = json.loads(resp.read().decode("utf-8") or "{}")
                if not isinstance(payload, dict):
                    raise ValueError("token response is not an object")
                token = str(
                    payload.get("access_token")
                    or payload.get("token")
                    or payload.get("jwt")
                    or payload.get("id_token")
                    or ""
                ).strip()
                if not token and isinstance(payload.get("data"), dict):
                    data = payload.get("data") or {}
                    token = str(
                        data.get("access_token")
                        or data.get("token")
                        or data.get("jwt")
                        or data.get("id_token")
                        or ""
                    ).strip()
                if token:
                    return token
                raise ValueError("token response contained no token field")
        except HTTPError as exc:
            try:
                _settings()._ensure_public_response_peer(exc, "Token endpoint")
            except HTTPException:
                exc.close()
                raise
            last_error = exc
            exc.close()
            continue
        except HTTPException:
            raise
        except URLError as exc:
            if _settings()._is_disallowed_outbound_peer_error(exc):
                raise HTTPException(status_code=502, detail="Token endpoint connected to a non-public IP address") from exc
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            continue

    raise HTTPException(status_code=502, detail=f"Eventory token request failed: {last_error}")


def fetch_products(
    config: dict[str, object],
    on_progress: Callable[[int, int, str], None] | None = None,
) -> list[dict[str, object]]:
    api_url = str(config.get("api_url") or "").strip()
    api_key = str(config.get("api_key") or "").strip()
    username = str(config.get("username") or "").strip()
    password = str(config.get("password") or "").strip()
    token_endpoint = str(config.get("token_endpoint") or "").strip()

    oauth_token = ""
    if username and password:
        oauth_token = fetch_token(api_url, token_endpoint, username, password)

    inventory_url = urljoin(api_url.rstrip("/") + "/", "inventory-rentals")
    headers = {
        "User-Agent": "stockwire-rental-eventory-sync/1.0",
        "Accept": "application/json",
    }
    set_headers(headers, oauth_token, api_key)

    req = Request(inventory_url, headers=headers, method="GET")
    try:
        with _open(req, timeout=15) as response:
            if int(getattr(response, "status", 0) or 0) != 200:
                raise HTTPException(status_code=502, detail=f"Eventory inventory endpoint returned status {getattr(response, 'status', 0)}")
            payload = json.loads(response.read().decode("utf-8") or "[]")
            if not isinstance(payload, list):
                raise HTTPException(status_code=502, detail="Eventory inventory response has unsupported format")
            leaf_total = _count_inventory_leaf_nodes(payload)
            if on_progress:
                try:
                    on_progress(0, max(leaf_total, 1), "Fetching Eventory rental details")
                except Exception:  # a progress callback must never break the fetch
                    logger.debug("Eventory progress callback failed", exc_info=True)
            return _flatten_inventory_nodes(api_url, headers, payload, on_progress=on_progress, progress_total=max(leaf_total, 1))
    except HTTPError as exc:
        if int(getattr(exc, "code", 0) or 0) == 404:
            return fetch_products_legacy(api_url, headers)
        raise HTTPException(status_code=502, detail=f"Eventory inventory request failed ({exc.code})") from exc
    except URLError as exc:
        raise HTTPException(status_code=502, detail=f"Eventory inventory request failed: {exc.reason if hasattr(exc, 'reason') else str(exc)}") from exc


def fetch_rental_detail(
    api_url: str, headers: dict[str, str], rental_id: str
) -> tuple[str | None, float, int, list[dict[str, object]]] | None:
    """Read one rental's description, daily rate, availability and packlists.

    Returns ``None`` when the detail could not be read, so a caller can tell a failed
    request apart from a rental that really has no rate or availability.
    """
    detail_url = urljoin(api_url.rstrip("/") + "/", f"rentals/{rental_id}")
    req = Request(detail_url, headers=headers, method="GET")
    try:
        with _open(req, timeout=10) as resp:
            if int(getattr(resp, "status", 0) or 0) != 200:
                return None
            data = json.loads(resp.read().decode("utf-8") or "{}")
            if not isinstance(data, dict):
                return None
            rental = resolve_rental_payload(data)
            resolved_daily_rate = _parse_daily_rate(rental)
            if resolved_daily_rate <= 0:
                resolved_daily_rate = _parse_daily_rate(data)

            resolved_available_qty = _parse_available_quantity(rental)
            if resolved_available_qty <= 0:
                resolved_available_qty = _parse_available_quantity(data)
            resolved_packlists = parse_packlists(data)
            return (
                str(rental.get("description") or "").strip() or None,
                resolved_daily_rate,
                resolved_available_qty,
                resolved_packlists,
            )
    except Exception:
        logger.warning("Could not read Eventory rental %s", rental_id, exc_info=True)
        return None


def fetch_products_legacy(api_url: str, headers: dict[str, str]) -> list[dict[str, object]]:
    endpoints = ["api/v1/products", "api/products", "products"]
    last_error: Exception | None = None
    for endpoint in endpoints:
        target = urljoin(api_url.rstrip("/") + "/", endpoint)
        req = Request(target, headers=headers, method="GET")
        try:
            with _open(req, timeout=15) as response:
                if int(getattr(response, "status", 0) or 0) != 200:
                    raise ValueError(f"status {getattr(response, 'status', 0)}")
                body = json.loads(response.read().decode("utf-8") or "[]")
                return _parse_legacy_products_response(body)
        except Exception as exc:
            last_error = exc
            continue

    raise HTTPException(status_code=502, detail=f"Failed to fetch Eventory products from all known endpoints: {last_error}")


def resolve_rental_payload(data: dict[str, object]) -> dict[str, object]:
    if isinstance(data.get("rental"), dict):
        return data.get("rental")  # type: ignore[return-value]

    if isinstance(data.get("data"), dict):
        wrapped = data.get("data")
        if isinstance(wrapped.get("rental"), dict):
            return wrapped.get("rental")  # type: ignore[return-value]
        return wrapped

    if isinstance(data.get("item"), dict):
        return data.get("item")  # type: ignore[return-value]

    return data


def parse_packlists(detail_payload: dict[str, object]) -> list[dict[str, object]]:
    output: list[dict[str, object]] = []
    sources: list[tuple[str, object]] = [
        ("active", detail_payload.get("activePackLists")),
        ("archived", detail_payload.get("archivedPackLists")),
    ]

    wrapped = detail_payload.get("data") if isinstance(detail_payload.get("data"), dict) else None
    if isinstance(wrapped, dict):
        sources.extend(
            [
                ("active", wrapped.get("activePackLists")),
                ("archived", wrapped.get("archivedPackLists")),
            ]
        )

    for source_name, rows in sources:
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            pack_list_id = str(item.get("packListId") or item.get("pack_list_id") or "").strip()
            if not pack_list_id:
                continue
            output.append(
                {
                    "pack_list_id": pack_list_id,
                    "pack_list_name": str(item.get("packListName") or item.get("pack_list_name") or "").strip() or None,
                    "job_id": str(item.get("jobId") or item.get("job_id") or "").strip() or None,
                    "job_name": str(item.get("jobName") or item.get("job_name") or "").strip() or None,
                    "quantity": max(0, int(item.get("quantity") or 0)),
                    "out": max(0, int(item.get("out") or 0)),
                    "start_date": str(item.get("startDate") or item.get("start_date") or "").strip() or None,
                    "end_date": str(item.get("endDate") or item.get("end_date") or "").strip() or None,
                    "job_status": str(item.get("jobStatus") or item.get("job_status") or "").strip() or None,
                    "source": source_name,
                }
            )

    return output


def _parse_available_quantity(row: object) -> int:
    if not isinstance(row, dict):
        return 0
    candidates = [
        row.get("available"),
        row.get("available_qty"),
        row.get("available_quantity"),
        row.get("qty_available"),
        row.get("quantity_available"),
        row.get("stockLevel"),
        row.get("stock_level"),
        row.get("availableStock"),
        row.get("available_stock"),
        row.get("totalAvailable"),
        row.get("numberAvailable"),
        row.get("quantity"),
        row.get("qty"),
        row.get("inStock"),
        row.get("stock"),
    ]

    stock_obj = row.get("stock") if isinstance(row.get("stock"), dict) else None
    if isinstance(stock_obj, dict):
        candidates.extend(
            [
                stock_obj.get("available"),
                stock_obj.get("available_qty"),
                stock_obj.get("available_quantity"),
                stock_obj.get("stockLevel"),
                stock_obj.get("stock_level"),
                stock_obj.get("level"),
                stock_obj.get("quantity"),
                stock_obj.get("qty"),
            ]
        )

    inventory_obj = row.get("inventory") if isinstance(row.get("inventory"), dict) else None
    if isinstance(inventory_obj, dict):
        candidates.extend(
            [
                inventory_obj.get("available"),
                inventory_obj.get("available_qty"),
                inventory_obj.get("available_quantity"),
                inventory_obj.get("stockLevel"),
                inventory_obj.get("stock_level"),
                inventory_obj.get("level"),
                inventory_obj.get("quantity"),
                inventory_obj.get("qty"),
            ]
        )

    for value in candidates:
        if value in (None, ""):
            continue
        try:
            return max(0, int(float(value)))
        except (TypeError, ValueError):
            continue
    return 0


def _parse_daily_rate(row: dict[str, object]) -> float:
    candidates = [
        row.get("dailyRate"),
        row.get("daily_rate"),
        row.get("pricePerDay"),
        row.get("price_per_day"),
        row.get("price"),
    ]
    for value in candidates:
        if value in (None, ""):
            continue
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            continue
    return 0.0


def _flatten_inventory_nodes(
    api_url: str,
    headers: dict[str, str],
    nodes: list[object],
    category_path: str = "",
    on_progress: Callable[[int, int, str], None] | None = None,
    progress_total: int = 0,
    progress_state: dict[str, int] | None = None,
) -> list[dict[str, object]]:
    output: list[dict[str, object]] = []
    state = progress_state if isinstance(progress_state, dict) else {"processed": 0}
    for item in nodes:
        if not isinstance(item, dict):
            continue
        children = item.get("children")
        if isinstance(children, list):
            node_name = str(item.get("name") or "").strip()
            child_path = node_name if not category_path else (f"{category_path} > {node_name}" if node_name else category_path)
            child_rows = _flatten_inventory_nodes(
                api_url,
                headers,
                children,
                child_path,
                on_progress=on_progress,
                progress_total=progress_total,
                progress_state=state,
            )
            output.extend(child_rows)
            continue

        external_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not external_id or not name:
            continue
        detail = fetch_rental_detail(api_url, headers, external_id)
        item_available_qty = _parse_available_quantity(item)
        if detail is None:
            # Price, availability and packlists are unknown, not zero: the sync keeps what it has.
            row: dict[str, object] = {
                "id": external_id,
                "name": name,
                "description": None,
                "category": category_path or None,
                "price": None,
                "quantity_available": None,
                "packlists": None,
                "detail_failed": True,
            }
        else:
            description, daily_rate, detail_available_qty, detail_packlists = detail
            row = {
                "id": external_id,
                "name": name,
                "description": description,
                "category": category_path or None,
                "price": daily_rate,
                "quantity_available": max(detail_available_qty, item_available_qty),
                "packlists": detail_packlists,
            }
        output.append(row)
        state["processed"] = max(0, int(state.get("processed") or 0)) + 1
        if on_progress and progress_total > 0:
            try:
                current = max(0, int(state.get("processed") or 0))
                on_progress(current, progress_total, f"Fetching Eventory rental details ({current}/{progress_total})")
            except Exception:  # a progress callback must never break the fetch
                logger.debug("Eventory progress callback failed", exc_info=True)
    return output


def _count_inventory_leaf_nodes(nodes: list[object]) -> int:
    count = 0
    for item in nodes:
        if not isinstance(item, dict):
            continue
        children = item.get("children")
        if isinstance(children, list):
            count += _count_inventory_leaf_nodes(children)
            continue
        external_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if external_id and name:
            count += 1
    return count


def _parse_legacy_products_response(body: object) -> list[dict[str, object]]:
    if isinstance(body, list):
        rows = body
    elif isinstance(body, dict):
        rows = None
        for key in ("data", "products", "items", "results"):
            if isinstance(body.get(key), list):
                rows = body.get(key)
                break
        if rows is None:
            raise HTTPException(status_code=502, detail="Unsupported legacy Eventory response format")
    else:
        raise HTTPException(status_code=502, detail="Unsupported legacy Eventory response format")

    output: list[dict[str, object]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        external_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not external_id or not name:
            continue
        output.append(
            {
                "id": external_id,
                "name": name,
                "description": str(item.get("description") or "").strip() or None,
                "category": str(item.get("category") or "").strip() or None,
                "price": max(0.0, float(item.get("price") or 0.0)),
                "quantity_available": _parse_available_quantity(item),
            }
        )
    return output


def apply_margin_price(rental_price: float, margin_percent: float) -> float:
    return round(rental_price * (1 + (margin_percent / 100.0)), 2)
