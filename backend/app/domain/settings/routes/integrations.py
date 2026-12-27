"""Integration plugins: their settings and the connection test."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.integrations.eventory.client import fetch_token
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.connection_tests import (
    _test_stagewire_connection,
    _test_stockwire_connection,
)
from app.domain.settings.outbound import (
    _canonicalize_allowed_integration_url,
    _ensure_allowed_integration_host,
    _ensure_public_response_peer,
    _is_disallowed_outbound_peer_error,
    _open_outbound_integration_request,
    _validate_outbound_integration_url,
    _validate_url_port,
)
from app.domain.settings.schemas import (
    EventoryInstanceConfig,
    IntegrationConnectionTestRead,
    IntegrationConnectionTestRequest,
    IntegrationPluginConfig,
    IntegrationsRead,
    IntegrationsUpdate,
    ProductionPlannerConfig,
)
from app.domain.settings.store import (
    ALLOWED_INTEGRATION_PLUGINS,
    DEFAULT_INTEGRATIONS,
    INTEGRATIONS_KEY,
    PARTNER_SERVER_FIELDS,
    _get_or_create_setting,
    _merge_sync_metadata,
    _normalize_eventory_instance,
    _normalize_instance_identifier,
    _normalize_plugin_config,
    _normalize_stagewire_instances,
    _parse_integrations,
    same_server,
)

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])


@router.get("/integrations", response_model=IntegrationsRead)
def get_integrations(db: Session = Depends(get_db)) -> IntegrationsRead:
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    data = _parse_integrations(setting.value_json)

    # Ensure llm is always a dict
    if "llm" not in data or not isinstance(data["llm"], dict):
        data["llm"] = {}

    try:
        return IntegrationsRead(**data)
    except Exception:
        # If parsing fails, return with defaults
        return IntegrationsRead(
            eventory_instances=data.get("eventory_instances", []),
            productionplanner=data.get("productionplanner", {}),
            llm=data.get("llm", {}),
            stockwire_instances=data.get("stockwire_instances", []),
            stagewire_instances=data.get("stagewire_instances", []),
        )


@router.put("/integrations", response_model=IntegrationsRead)
def update_integrations(
    payload: IntegrationsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> IntegrationsRead:
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    persisted_instances = persisted.get("eventory_instances") if isinstance(persisted, dict) else []
    persisted_by_id = {
        str(item.get("id") or "").strip(): item
        for item in (persisted_instances or [])
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    eventory_instances = payload.eventory_instances or [
        EventoryInstanceConfig(id="eventory-main", name="Eventory Main", supplier_name="Eventory")
    ]
    normalized_instances: list[dict[str, object]] = []
    for instance in eventory_instances:
        _validate_url_port(str(instance.api_url or "").strip(), "API URL")
        token_endpoint = str(instance.token_endpoint or "").strip()
        if token_endpoint:
            _validate_url_port(token_endpoint, "Token endpoint")
        previous = persisted_by_id.get(str(instance.id or "").strip() or "eventory-main")
        normalized = _merge_sync_metadata(_normalize_eventory_instance(instance), previous)
        # Credentials are not sent to clients, so a blank value on save means
        # "keep the stored one" (same as the Stockwire/ProductionPlanner keys).
        if isinstance(previous, dict):
            for secret in ("api_key", "password"):
                if not str(normalized.get(secret) or "").strip() and previous.get(secret):
                    normalized[secret] = previous[secret]
        normalized_instances.append(normalized)

    persisted_pp = persisted.get("productionplanner") if isinstance(persisted, dict) else {}
    if not isinstance(persisted_pp, dict):
        persisted_pp = {}
    pp_config = payload.productionplanner
    if pp_config is None:
        pp_config = ProductionPlannerConfig(**persisted_pp)
    pp_base_url = str(pp_config.base_url or "https://api.productionplanner.io/v1").strip()
    _validate_url_port(pp_base_url, "ProductionPlanner Base URL")
    if urlparse(pp_base_url).scheme != "https":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="ProductionPlanner Base URL must use HTTPS",
        )
    _ensure_allowed_integration_host("productionplanner", pp_base_url)
    pp_base_url = _canonicalize_allowed_integration_url("productionplanner", pp_base_url)
    incoming_pp_api_key = str(pp_config.api_key or "").strip() or None
    persisted_pp_api_key = str(persisted_pp.get("api_key") or "").strip() or None
    pp_api_key = incoming_pp_api_key if incoming_pp_api_key is not None else persisted_pp_api_key
    productionplanner = {
        "enabled": bool(pp_config.enabled),
        "api_key": pp_api_key,
        "base_url": pp_base_url,
    }

    # Process stockwire instances
    persisted_stockwire = persisted.get("stockwire_instances") if isinstance(persisted, dict) else []
    if not isinstance(persisted_stockwire, list):
        persisted_stockwire = []
    persisted_stockwire_by_id = {
        str(item.get("id") or "").strip(): item
        for item in persisted_stockwire
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    normalized_stockwire: list[dict[str, object]] = []
    for sw_instance in (payload.stockwire_instances or []):
        api_url = str(sw_instance.api_url or "").strip()
        if api_url:
            _validate_url_port(api_url, "API URL")
            parsed_sw = urlparse(api_url)
            if parsed_sw.scheme not in {"http", "https"}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Stockwire API URL must use http or https",
                )
        instance_id = _normalize_instance_identifier(sw_instance.id) or "stockwire-main"
        # Preserve persisted API key if not provided
        persisted_sw = persisted_stockwire_by_id.get(instance_id) or {}
        incoming_api_key = str(sw_instance.api_key or "").strip() or None
        persisted_api_key = str(persisted_sw.get("api_key") or "").strip() or None
        api_key = incoming_api_key if incoming_api_key is not None else persisted_api_key
        normalized_stockwire.append({
            "id": instance_id,
            "name": str(sw_instance.name or "").strip() or instance_id,
            "enabled": bool(sw_instance.enabled),
            "api_url": api_url or None,
            "api_key": api_key,
            "has_api_key": bool(api_key),
            # Managed by partner pairing; never taken from the client.
            "inbound_key_name": persisted_sw.get("inbound_key_name"),
            **{field: persisted_sw[field] for field in PARTNER_SERVER_FIELDS if persisted_sw.get(field) is not None},
            "supplier_company_id": sw_instance.supplier_company_id,
            "remote_customer_id": str(sw_instance.remote_customer_id or "").strip() or None,
            "create_subrent_jobs": bool(sw_instance.create_subrent_jobs),
            "accept_subrent_jobs": bool(sw_instance.accept_subrent_jobs),
            "catalog_sync_interval_minutes": sw_instance.catalog_sync_interval_minutes,
            "product_mappings": [
                {
                    "local_product_id": mapping.local_product_id,
                    "remote_product_sku": mapping.remote_product_sku.strip(),
                }
                for mapping in sw_instance.product_mappings
                if mapping.remote_product_sku.strip()
            ],
        })

    # Process stagewire instances (Stagewire stage-plot integration — distinct
    # from the stockwire supplier/customer sync feature above).
    persisted_stagewire = persisted.get("stagewire_instances") if isinstance(persisted, dict) else []
    if not isinstance(persisted_stagewire, list):
        persisted_stagewire = []
    if "stagewire_instances" in payload.model_fields_set:
        normalized_stagewire = _normalize_stagewire_instances(
            payload.stagewire_instances or [], persisted_stagewire
        )
    else:
        normalized_stagewire = persisted_stagewire

    persisted_llm = persisted.get("llm") if isinstance(persisted.get("llm"), dict) else {}
    llm = {
        "base_url": persisted_llm.get("base_url") or "http://localhost:11434/v1",
        "api_key": persisted_llm.get("api_key", "ollama"),
        "model": persisted_llm.get("model") or "qwen2.5-coder",
    }
    if payload.llm:
        base_url = str(payload.llm.base_url or "").strip() or llm["base_url"]
        # Blank keeps the stored key: it is not sent to clients. But never send it to another server.
        kept_key = llm["api_key"] if same_server(base_url, llm["base_url"]) else ""
        llm = {
            "base_url": base_url,
            "api_key": str(payload.llm.api_key or "").strip() or kept_key,
            "model": str(payload.llm.model or "").strip() or llm["model"],
        }

    data = {
        "eventory_instances": normalized_instances,
        "productionplanner": productionplanner,
        "llm": llm,
        "stockwire_instances": normalized_stockwire,
        "stagewire_instances": normalized_stagewire,
    }
    setting.value_json = json.dumps(data)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "integrations", "action": "update", "id": None})

    # Ensure llm is always a dict for the response
    if "llm" not in data or not isinstance(data["llm"], dict):
        data["llm"] = {}

    try:
        return IntegrationsRead(**{**data, "productionplanner": {**productionplanner, "has_api_key": bool(pp_api_key)}})
    except Exception:
        return IntegrationsRead(
            eventory_instances=data.get("eventory_instances", []),
            productionplanner=data.get("productionplanner", {}),
            llm=data.get("llm", {}),
            stockwire_instances=data.get("stockwire_instances", []),
        )


@router.post("/integrations/{plugin}/test", response_model=IntegrationConnectionTestRead)
def test_integration_connection(
    plugin: str,
    payload: IntegrationConnectionTestRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> IntegrationConnectionTestRead:
    plugin_key = str(plugin or "").strip().lower()
    if plugin_key not in ALLOWED_INTEGRATION_PLUGINS:
        raise HTTPException(status_code=404, detail=f"Unknown integration plugin: {plugin}")

    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    persisted_config = {}
    if plugin_key == "eventory":
        instances = persisted.get("eventory_instances") if isinstance(persisted, dict) else []
        if isinstance(instances, list) and instances:
            wanted = _normalize_instance_identifier(payload.instance_id) if payload.instance_id else None
            persisted_config = next(
                (i for i in instances if isinstance(i, dict) and wanted and _normalize_instance_identifier(i.get("id")) == wanted),
                instances[0],
            )
    elif plugin_key == "productionplanner":
        persisted_pp = persisted.get("productionplanner") if isinstance(persisted, dict) else {}
        if isinstance(persisted_pp, dict):
            persisted_config = persisted_pp
            if "base_url" in persisted_config and not persisted_config.get("api_url"):
                persisted_config = {**persisted_config, "api_url": persisted_config["base_url"]}
    elif plugin_key == "stockwire":
        return _test_stockwire_connection(payload, persisted)
    elif plugin_key == "stagewire":
        return _test_stagewire_connection(payload, persisted)

    incoming_config = payload.config or IntegrationPluginConfig(**persisted_config)
    normalized = _normalize_plugin_config(incoming_config)

    api_url = str(normalized.get("api_url") or "").strip()
    api_key = str(normalized.get("api_key") or "").strip()
    if plugin_key in {"productionplanner", "eventory"} and not api_key:
        api_key = str(persisted_config.get("api_key") or "").strip()
    if plugin_key == "eventory" and not str(normalized.get("password") or "").strip():
        # Stored credentials are not sent to clients; a blank field means "use the saved one".
        normalized["password"] = str(persisted_config.get("password") or "").strip() or None

    if plugin_key == "productionplanner" and not api_key:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="ProductionPlanner API key is required. Please enter and save your API key first.",
        )

    if not api_url:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL is required to test connection",
        )

    try:
        api_url = _validate_outbound_integration_url(api_url)
        _ensure_allowed_integration_host(plugin_key, api_url)
        api_url = _canonicalize_allowed_integration_url(plugin_key, api_url)
    except HTTPException as exc:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message=str(exc.detail),
        )
    parsed = urlparse(api_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must be an absolute http(s) URL",
        )

    headers = {
        "User-Agent": "stockwire-rental-settings-test/1.0",
        "Accept": "application/json, text/plain, */*",
    }

    access_token = None
    username = str(normalized.get("username") or "").strip()
    password = str(normalized.get("password") or "").strip()
    token_endpoint = str(normalized.get("token_endpoint") or "").strip()

    if parsed.scheme != "https":
        if username or password:
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message="API URL must use HTTPS when username/password are configured",
            )
        if api_key:
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message="API URL must use HTTPS when API key is configured",
            )

    if username and password:
        try:
            access_token = fetch_token(api_url, token_endpoint, username, password)
        except HTTPException as exc:
            # Allow API-key-only connectivity tests even if OAuth token probing fails.
            if not api_key:
                return IntegrationConnectionTestRead(
                    ok=False,
                    plugin=plugin_key,
                    message=f"Token request failed: {exc.detail}",
                )

    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    elif api_key:
        headers["X-API-Key"] = api_key
        headers["Authorization"] = f"Bearer {api_key}"


    if plugin_key == "productionplanner":
        projects_url = api_url.rstrip("/") + "/projects"
        auth_variants = [
            {
                "Authorization": f"Bearer {api_key}",
                "X-API-Key": api_key,
                "Accept": "application/json",
            },
            {
                "X-API-Key": api_key,
                "Accept": "application/json",
            },
            {
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
        ]
        try:
            pp_response = None
            for index, test_headers in enumerate(auth_variants):
                pp_response = httpx.get(
                    projects_url,
                    headers=test_headers,
                    timeout=8.0,
                    follow_redirects=False,
                )
                if pp_response.status_code < 400:
                    break
                if index == 0 and pp_response.status_code not in {401, 403, 500}:
                    break
            if pp_response.status_code < 400:
                return IntegrationConnectionTestRead(
                    ok=True,
                    plugin=plugin_key,
                    message=f"Connected to ProductionPlanner (status {pp_response.status_code})",
                )
            body_snippet = ""
            try:
                body_snippet = pp_response.text[:200].strip()
            except UnicodeDecodeError:
                pass  # the message just goes without a body snippet
            error_detail = f"status {pp_response.status_code}"
            try:
                body_json = pp_response.json()
                if isinstance(body_json, dict):
                    api_msg = (
                        body_json.get("message")
                        or body_json.get("detail")
                        or body_json.get("error")
                        or body_json.get("msg")
                    )
                    if api_msg:
                        error_detail = str(api_msg)
                    elif body_snippet:
                        error_detail = f"status {pp_response.status_code}: {body_snippet}"
            except ValueError:
                if body_snippet:
                    error_detail = f"status {pp_response.status_code}: {body_snippet}"
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message=f"ProductionPlanner returned {error_detail}",
            )
        except httpx.HTTPError as exc:
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message=f"Connection error: {exc}",
            )
    req = Request(api_url, headers=headers, method="HEAD")
    try:
        with _open_outbound_integration_request(req, timeout=5) as response:
            _ensure_public_response_peer(response, "API URL")
            status_code = int(getattr(response, "status", 0) or 0)
            return IntegrationConnectionTestRead(
                ok=status_code < 500,
                plugin=plugin_key,
                message=f"Connection established (status {status_code})",
                status_code=status_code,
            )
    except HTTPException as exc:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message=str(exc.detail),
        )
    except HTTPError as exc:
        try:
            try:
                _ensure_public_response_peer(exc, "API URL")
            except HTTPException as peer_exc:
                return IntegrationConnectionTestRead(
                    ok=False,
                    plugin=plugin_key,
                    message=str(peer_exc.detail),
                )
            status_code = int(getattr(exc, "code", 0) or 0)
            return IntegrationConnectionTestRead(
                ok=status_code < 500,
                plugin=plugin_key,
                message=f"Connection reached endpoint (status {status_code})",
                status_code=status_code,
            )
        finally:
            exc.close()
    except URLError as exc:
        if _is_disallowed_outbound_peer_error(exc):
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message="API URL connected to a non-public IP address",
            )
        get_req = Request(api_url, headers=headers, method="GET")
        try:
            with _open_outbound_integration_request(get_req, timeout=5) as response:
                _ensure_public_response_peer(response, "API URL")
                status_code = int(getattr(response, "status", 0) or 0)
                return IntegrationConnectionTestRead(
                    ok=status_code < 500,
                    plugin=plugin_key,
                    message=f"Connection established (GET status {status_code})",
                    status_code=status_code,
                )
        except HTTPException as get_peer_exc:
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message=str(get_peer_exc.detail),
            )
        except HTTPError as get_exc:
            try:
                try:
                    _ensure_public_response_peer(get_exc, "API URL")
                except HTTPException as get_peer_exc:
                    return IntegrationConnectionTestRead(
                        ok=False,
                        plugin=plugin_key,
                        message=str(get_peer_exc.detail),
                    )
                status_code = int(getattr(get_exc, "code", 0) or 0)
                return IntegrationConnectionTestRead(
                    ok=status_code < 500,
                    plugin=plugin_key,
                    message=f"Connection reached endpoint (GET status {status_code})",
                    status_code=status_code,
                )
            finally:
                get_exc.close()
        except URLError as get_exc:
            if _is_disallowed_outbound_peer_error(get_exc):
                return IntegrationConnectionTestRead(
                    ok=False,
                    plugin=plugin_key,
                    message="API URL connected to a non-public IP address",
                )
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message=f"Connection failed: {get_exc.reason if hasattr(get_exc, 'reason') else str(get_exc)}",
            )
        except Exception as get_exc:
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message=f"Connection failed: {get_exc.reason if hasattr(get_exc, 'reason') else str(get_exc)}",
            )
