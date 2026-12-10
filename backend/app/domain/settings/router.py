import hmac
import json
import ipaddress
from types import SimpleNamespace
import re
import socket
import threading
from collections.abc import Callable
from datetime import datetime
from http.client import HTTPConnection, HTTPSConnection
from importlib import metadata
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPHandler, HTTPSHandler, ProxyHandler
import os
from pathlib import Path

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
import redis
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import SessionLocal, get_db
from app.domain.auth.deps import get_current_user, require_admin, require_editor
from app.domain.auth.models import User
from app.domain.history.service import (
    AutoSaveMeta,
    get_autosave_meta,
    record_change,
)
from app.domain.inventory.models import Product, ProductSupplier, Zone
from app.domain.customers.models import Company
from app.domain.settings.models import AppSetting
from app.domain.auth.sso import default_sso_settings_payload, normalize_sso_settings_payload
from app.domain.realtime.events import emit_realtime_event
from app.domain.integrations.deeplink import peek_deeplink_instance_id, sign_deeplink, verify_deeplink
from app.domain.jobs.models import Job
from app.domain.settings.schemas import (
    AuthSSOSettingsRead,
    StagewireInstanceOut,
    StagewireInstancesUpdate,
    StagewireInstanceTestBody,
    StagewireInboundRegisterBody,
    AuthSSOSettingsUpdate,
    DEFAULT_BRAND_OPTIONS,
    DEFAULT_BRAND_LINKS,
    DEFAULT_BRAND_MANUFACTURER_MAP,
    DEFAULT_CATEGORY_PREFILL_PATHS,
    DEFAULT_LOCATION_TYPES,
    DEFAULT_MANUFACTURER_OPTIONS,
    DEFAULT_MANUFACTURER_LINKS,
    AppVersionRead,
    CategoryPrefillPathsRead,
    CategoryPrefillPathsUpdate,
    EventoryProductRead,
    EventoryProductsRead,
    EventorySyncStartRead,
    EventorySyncStatusRead,
    EventorySyncRead,
    EventoryInstanceConfig,
    IntegrationConnectionTestRead,
    IntegrationConnectionTestRequest,
    IntegrationPluginConfig,
    IntegrationsRead,
    IntegrationsUpdate,
    LabelTemplateRead,
    LabelTemplateUpsert,
    LabelTemplateCanvas,
    LabelTemplateElement,
    LocationTypeOptionsRead,
    LocationTypeOptionsUpdate,
    ProductDefaultsRead,
    ProductDefaultsUpdate,
    SmtpSettingsRead,
    SmtpSettingsUpdate,
    ProductionPlannerConfig,
    StockwireInstanceConfig,
    StockwireCustomerRead,
    StockwireCustomersRead,
    StagewireDeeplinkRead,
)
from app.domain.storage.models import AssetFile
from app.domain.storage.schemas import CompanyProfileRead, CompanyProfileUpdate

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])

# Browser-facing routes that authenticate via a signed token instead of a session.
public_router = APIRouter(prefix="/settings", tags=["settings"])

# Restrict outbound integration tests to known, trusted API hosts.
# Keep this list aligned with supported integration providers.
ALLOWED_OUTBOUND_INTEGRATION_HOSTS = {
    "api.eventory.se",
    "api.eventory.cc",
    "api.productionplanner.io",
}

LOCATION_TYPES_KEY = "inventory.location_types"
CATEGORY_PREFILL_PATHS_KEY = "inventory.category_prefill_paths"
PRODUCT_DEFAULTS_KEY = "inventory.product_defaults"
INTEGRATIONS_KEY = "integrations.plugins"
# Server-maintained partner link health (see app.domain.partners.service).
LINK_HEALTH_FIELDS = ("link_status", "link_checked_at", "link_last_ok_at", "link_message")
CATALOG_SYNC_FIELDS = (
    "catalog_sync_running",
    "catalog_sync_started_at",
    "catalog_sync_finished_at",
    "catalog_sync_message",
    "catalog_last_sync_at",
    "catalog_last_imported",
    "catalog_last_updated",
    "catalog_last_skipped",
    "catalog_last_total",
)
PARTNER_SERVER_FIELDS = LINK_HEALTH_FIELDS + CATALOG_SYNC_FIELDS
AUTH_SSO_SETTINGS_KEY = "auth.sso"
COMPANY_PROFILE_KEY = "company.profile"
LABEL_TEMPLATES_KEY = "labels.templates"
EMAIL_SMTP_KEY = "email.smtp"
DEFAULT_EVENTORY_API_URL = "https://api.eventory.se"

DEFAULT_INTEGRATIONS = {
    "eventory_instances": [
        {
            "id": "eventory-main",
            "name": "Eventory Main",
            "enabled": False,
            "api_url": DEFAULT_EVENTORY_API_URL,
            "api_key": None,
            "username": None,
            "password": None,
            "token_endpoint": None,
            "supplier_name": "Eventory",
            "sync_interval_minutes": 0,
            "price_margin_percent": 0,
            "create_jobs": False,
            "rental_customer_id": "",
            "auto_scan_out_on_receive": False,
            "auto_scan_in_on_return": False,
            "last_sync_at": None,
            "last_sync_imported": 0,
            "last_sync_updated": 0,
            "last_sync_skipped": 0,
            "last_sync_total": 0,
            "sync_running": False,
            "sync_started_at": None,
            "sync_finished_at": None,
            "sync_progress_current": 0,
            "sync_progress_total": 0,
            "sync_progress_percent": 0,
            "sync_message": None,
        }
    ],
    "productionplanner": {
        "enabled": False,
        "api_key": None,
        "base_url": "https://api.productionplanner.io/v1",
    },
    "stockwire_instances": [],
}
ALLOWED_INTEGRATION_PLUGINS = {"eventory", "productionplanner", "stockwire", "stagewire"}
ALLOWED_SYNC_INTERVALS = {0, 15, 30, 60, 120, 240, 480, 1440}
EVENTORY_SYNC_LOCK = threading.Lock()
EVENTORY_SYNC_RUNNING: set[str] = set()

GITHUB_RELEASES_API_URL = "https://api.github.com/repos/sj-tech-sweden/stockwire-rental/releases/latest"


def _get_backend_version() -> str:
    try:
        return metadata.version("stockwire-rental-backend")
    except metadata.PackageNotFoundError:
        return "unknown"


def _get_image_tag() -> str | None:
    # Prefer explicit environment variable set at container runtime
    env_tag = os.environ.get("IMAGE_TAG", "").strip()
    if env_tag and env_tag != "unknown":
        return env_tag

    # Fall back to reading /app/VERSION written at build time
    try:
        version_file = Path("/app/VERSION")
        if version_file.exists():
            txt = version_file.read_text(encoding="utf-8").strip()
            if txt and txt != "unknown":
                return txt
    except (OSError, UnicodeDecodeError):
        pass

    return None


def _sanitize_release_url(value: str | None) -> str | None:
    """Allow only HTTPS GitHub release links and drop everything else."""
    if not value:
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https":
        return None
    if parsed.hostname not in {"github.com", "www.github.com"}:
        return None
    if parsed.username or parsed.password:
        return None
    return value


def _get_postgres_version(db: Session) -> str | None:
    try:
        return db.execute(text("SHOW server_version")).scalar_one_or_none()
    except SQLAlchemyError:
        return None


def _get_valkey_version() -> str | None:
    client = None
    try:
        from app.config import settings

        client = redis.Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
        )
        info = client.info("server")
        # Valkey reports its server version via the Redis-compatible `redis_version` field.
        return str(info.get("redis_version") or "").strip() or None
    except (redis.RedisError, OSError):
        return None
    finally:
        if client is not None:
            client.close()


@router.get("/version", response_model=AppVersionRead)
def get_version(
    check_updates: bool = False,
    db: Session = Depends(get_db),
) -> AppVersionRead:
    """Return the current application version and, optionally, the latest available release."""
    backend_version = _get_backend_version()
    result = AppVersionRead(
        version=backend_version,
        backend_version=backend_version,
        postgres_version=_get_postgres_version(db),
        valkey_version=_get_valkey_version(),
    )
    # include image tag if available (written during Docker build or passed at runtime)
    result.image_tag = _get_image_tag()
    if not check_updates:
        return result

    try:
        req = Request(
            GITHUB_RELEASES_API_URL,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "stockwire-rental"},
        )
        with build_opener().open(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())

        latest_tag = str(data.get("tag_name") or "").strip().removeprefix("v")
        release_notes = str(data.get("body") or "").strip() or None
        release_url = _sanitize_release_url(str(data.get("html_url") or "").strip() or None)

        result.latest_version = latest_tag or None
        result.latest_release_notes = release_notes
        result.latest_release_url = release_url
        result.up_to_date = (latest_tag == (result.image_tag or backend_version)) if latest_tag else None
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        # Network errors or unexpected responses — return without update info
        pass

    return result



@router.get("/location-types", response_model=LocationTypeOptionsRead)
def get_location_types(db: Session = Depends(get_db)) -> LocationTypeOptionsRead:
    setting = _get_or_create_setting(db, LOCATION_TYPES_KEY, DEFAULT_LOCATION_TYPES)
    configured_options = _normalize_options_lower(_parse_string_list(setting.value_json, DEFAULT_LOCATION_TYPES))
    used_zone_types = _get_used_zone_types(db)
    options = _merge_unique_lower(configured_options, used_zone_types)
    return LocationTypeOptionsRead(options=options)


@router.put("/location-types", response_model=LocationTypeOptionsRead)
def update_location_types(
    payload: LocationTypeOptionsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> LocationTypeOptionsRead:
    setting = _get_or_create_setting(db, LOCATION_TYPES_KEY, DEFAULT_LOCATION_TYPES)
    options = _normalize_options_lower(payload.options)
    setting.value_json = json.dumps(options)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "location_types", "action": "update", "id": None})
    return LocationTypeOptionsRead(options=options)


@router.get("/category-prefill", response_model=CategoryPrefillPathsRead)
def get_category_prefill_paths(db: Session = Depends(get_db)) -> CategoryPrefillPathsRead:
    setting = _get_or_create_setting(db, CATEGORY_PREFILL_PATHS_KEY, DEFAULT_CATEGORY_PREFILL_PATHS)
    paths = _normalize_category_paths(_parse_nested_string_list(setting.value_json, DEFAULT_CATEGORY_PREFILL_PATHS))
    return CategoryPrefillPathsRead(paths=paths)


@router.put("/category-prefill", response_model=CategoryPrefillPathsRead)
def update_category_prefill_paths(
    payload: CategoryPrefillPathsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> CategoryPrefillPathsRead:
    setting = _get_or_create_setting(db, CATEGORY_PREFILL_PATHS_KEY, DEFAULT_CATEGORY_PREFILL_PATHS)
    paths = _normalize_category_paths(payload.paths)
    setting.value_json = json.dumps(paths)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "category_prefill", "action": "update", "id": None})
    return CategoryPrefillPathsRead(paths=paths)


@router.get("/product-defaults", response_model=ProductDefaultsRead)
def get_product_defaults(db: Session = Depends(get_db)) -> ProductDefaultsRead:
    setting = _get_or_create_setting(
        db,
        PRODUCT_DEFAULTS_KEY,
        {
            "brand_options": DEFAULT_BRAND_OPTIONS,
            "manufacturer_options": DEFAULT_MANUFACTURER_OPTIONS,
            "default_brand": DEFAULT_BRAND_OPTIONS[0],
            "default_manufacturer": DEFAULT_MANUFACTURER_OPTIONS[0],
            "brand_manufacturer_map": DEFAULT_BRAND_MANUFACTURER_MAP,
            "brand_links": DEFAULT_BRAND_LINKS,
            "manufacturer_links": DEFAULT_MANUFACTURER_LINKS,
        },
    )
    data = _parse_product_defaults(setting.value_json)
    return ProductDefaultsRead(**data)


@router.put("/product-defaults", response_model=ProductDefaultsRead)
def update_product_defaults(
    payload: ProductDefaultsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> ProductDefaultsRead:
    setting = _get_or_create_setting(
        db,
        PRODUCT_DEFAULTS_KEY,
        {
            "brand_options": DEFAULT_BRAND_OPTIONS,
            "manufacturer_options": DEFAULT_MANUFACTURER_OPTIONS,
            "default_brand": DEFAULT_BRAND_OPTIONS[0],
            "default_manufacturer": DEFAULT_MANUFACTURER_OPTIONS[0],
            "brand_manufacturer_map": DEFAULT_BRAND_MANUFACTURER_MAP,
            "brand_links": DEFAULT_BRAND_LINKS,
            "manufacturer_links": DEFAULT_MANUFACTURER_LINKS,
        },
    )

    brand_options = _normalize_options_keep_case(payload.brand_options, DEFAULT_BRAND_OPTIONS)
    manufacturer_options = _normalize_options_keep_case(payload.manufacturer_options, DEFAULT_MANUFACTURER_OPTIONS)
    default_brand = _normalize_default_option(payload.default_brand, brand_options)
    default_manufacturer = _normalize_default_option(payload.default_manufacturer, manufacturer_options)
    brand_manufacturer_map = _normalize_brand_manufacturer_map(payload.brand_manufacturer_map, brand_options, manufacturer_options)
    brand_links = _normalize_links(payload.brand_links, brand_options)
    manufacturer_links = _normalize_links(payload.manufacturer_links, manufacturer_options)

    data = {
        "brand_options": brand_options,
        "manufacturer_options": manufacturer_options,
        "default_brand": default_brand,
        "default_manufacturer": default_manufacturer,
        "brand_manufacturer_map": brand_manufacturer_map,
        "brand_links": brand_links,
        "manufacturer_links": manufacturer_links,
    }

    setting.value_json = json.dumps(data)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "product_defaults", "action": "update", "id": None})
    return ProductDefaultsRead(**data)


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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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

    data = {
        "eventory_instances": normalized_instances,
        "productionplanner": productionplanner,
        "llm": {
            "base_url": str(payload.llm.base_url).strip() if payload.llm and payload.llm.base_url else persisted.get("llm", {}).get("base_url", "http://localhost:11434/v1"),
            # Blank keeps the stored key: it is not sent to clients.
            "api_key": str(payload.llm.api_key).strip() if payload.llm and str(payload.llm.api_key or "").strip() else persisted.get("llm", {}).get("api_key", "ollama"),
            "model": str(payload.llm.model).strip() if payload.llm and payload.llm.model else persisted.get("llm", {}).get("model", "qwen2.5-coder"),
        } if payload.llm else persisted.get("llm", {"base_url": "http://localhost:11434/v1", "api_key": "ollama", "model": "qwen2.5-coder"}),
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


@router.get("/auth-sso", response_model=AuthSSOSettingsRead)
def get_auth_sso_settings(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> AuthSSOSettingsRead:
    setting = _get_or_create_setting(db, AUTH_SSO_SETTINGS_KEY, default_sso_settings_payload())
    try:
        parsed = json.loads(setting.value_json or "{}")
    except Exception:
        parsed = {}
    normalized = normalize_sso_settings_payload(parsed)
    return AuthSSOSettingsRead(**normalized)


@router.put("/auth-sso", response_model=AuthSSOSettingsRead)
def update_auth_sso_settings(
    payload: AuthSSOSettingsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> AuthSSOSettingsRead:
    setting = _get_or_create_setting(db, AUTH_SSO_SETTINGS_KEY, default_sso_settings_payload())
    normalized = normalize_sso_settings_payload(payload.model_dump())
    setting.value_json = json.dumps(normalized)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "auth_sso", "action": "update", "id": None})
    return AuthSSOSettingsRead(**normalized)


def _is_smtp_env_managed() -> bool:
    return bool((settings.smtp_host or "").strip() or (settings.resend_api_key or "").strip())


def default_smtp_settings_payload() -> dict[str, Any]:
    return {
        "host": settings.smtp_host or "",
        "port": settings.smtp_port,
        "username": settings.smtp_user or "",
        "password": settings.smtp_password or "",
        "from_email": settings.smtp_from_email or "",
        "from_name": settings.smtp_from_name or "",
        "use_tls": settings.smtp_use_tls,
        "resend_api_key": settings.resend_api_key or "",
    }


def _get_stored_smtp_value(db: Session, key: str) -> str:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == EMAIL_SMTP_KEY))
    if setting and setting.value_json:
        try:
            parsed = json.loads(setting.value_json)
            return str(parsed.get(key) or "")
        except Exception:
            pass
    return ""


def _get_effective_smtp_config(db: Session) -> dict[str, Any]:
    if _is_smtp_env_managed():
        payload = default_smtp_settings_payload()
        payload["env_managed"] = True
        return payload
    setting = _get_or_create_setting(db, EMAIL_SMTP_KEY, default_smtp_settings_payload())
    try:
        parsed = json.loads(setting.value_json or "{}")
    except Exception:
        parsed = {}
    payload = {
        "host": str(parsed.get("host") or ""),
        "port": int(parsed.get("port") or settings.smtp_port),
        "username": str(parsed.get("username") or ""),
        "password": str(parsed.get("password") or ""),
        "from_email": str(parsed.get("from_email") or settings.smtp_from_email),
        "from_name": str(parsed.get("from_name") or settings.smtp_from_name),
        "use_tls": bool(parsed.get("use_tls", settings.smtp_use_tls)),
        "resend_api_key": str(parsed.get("resend_api_key") or ""),
        "env_managed": False,
    }
    return payload


@router.get("/email-smtp", response_model=SmtpSettingsRead)
def get_email_smtp_settings(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SmtpSettingsRead:
    return SmtpSettingsRead(**_get_effective_smtp_config(db))


@router.put("/email-smtp", response_model=SmtpSettingsRead)
def update_email_smtp_settings(
    payload: SmtpSettingsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> SmtpSettingsRead:
    if _is_smtp_env_managed():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email settings are managed by environment variables and cannot be updated via the API.",
        )
    setting = _get_or_create_setting(db, EMAIL_SMTP_KEY, default_smtp_settings_payload())
    data = payload.model_dump()
    if not data.get("password"):
        data["password"] = _get_stored_smtp_value(db, "password")
    if not data.get("resend_api_key"):
        data["resend_api_key"] = _get_stored_smtp_value(db, "resend_api_key")
    setting.value_json = json.dumps(data)
    db.commit()
    result = data
    result["env_managed"] = False
    emit_realtime_event("settings.updated", {"entity": "smtp", "action": "update", "id": None})
    return SmtpSettingsRead(**result)


class SmtpTestRequest(BaseModel):
    to: str


@router.post("/email-smtp/test", status_code=status.HTTP_200_OK)
def test_email_smtp(
    payload: SmtpTestRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    from app.services.email import EmailMessage, send_email

    to = payload.to.strip()
    if not to or "@" not in to:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Valid recipient email is required")

    err = send_email(
        EmailMessage(
            to=to,
            subject="Test Email from Stockwire Rental",
            text_body="This is a test email to verify your SMTP configuration.",
            html_body="<p>This is a test email to verify your SMTP configuration.</p>",
        ),
        db=db,
    )
    if err is None:
        return {"ok": True, "message": "Test email sent"}
    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to send test email: {err}")


class FxRatesRead(BaseModel):
    base: str = "EUR"
    rates: dict[str, float] = {}


class FxRatesUpdate(BaseModel):
    base: str
    rates: dict[str, float]


FX_RATES_KEY = "fx_rates"


@router.get("/fx-rates", response_model=FxRatesRead)
def get_fx_rates(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> FxRatesRead:
    """Return FX rates used to convert vendor prices into a common report currency.

    ``rates`` maps an ISO currency code to its value in the ``base`` currency
    (e.g. base="EUR", rates={"SEK": 0.087} means 1 SEK == 0.087 EUR).
    """
    setting = db.scalar(select(AppSetting).where(AppSetting.key == FX_RATES_KEY))
    data: dict[str, object] = {"base": "EUR", "rates": {}}
    if setting and setting.value_json:
        try:
            parsed = json.loads(setting.value_json)
            if isinstance(parsed, dict):
                data = {
                    "base": str(parsed.get("base", "EUR")),
                    "rates": {str(k).upper(): float(v) for k, v in (parsed.get("rates") or {}).items()},
                }
        except Exception:
            # Malformed persisted rates: fall back to the safe default above.
            pass
    return FxRatesRead(**data)


@router.post("/fx-rates/refresh", response_model=FxRatesRead)
def refresh_fx_rates_endpoint(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> FxRatesRead:
    """Fetch the latest rates from the provider and persist them."""
    from app.domain.purchasing.fx_sync import refresh_fx_rates

    data = refresh_fx_rates(db)
    if data is None:
        raise HTTPException(status_code=502, detail="Unable to fetch FX rates from provider")
    emit_realtime_event("settings.updated", {"entity": "fx_rates", "action": "update", "id": None})
    return FxRatesRead(**data)


@router.put("/fx-rates", response_model=FxRatesRead)
def update_fx_rates(
    payload: FxRatesUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> FxRatesRead:
    """Persist FX rates for cross-currency supplier comparison."""
    base = (payload.base or "EUR").strip().upper() or "EUR"
    rates = {str(k).upper(): float(v) for k, v in (payload.rates or {}).items() if v is not None}
    data = {"base": base, "rates": rates}
    setting = db.scalar(select(AppSetting).where(AppSetting.key == FX_RATES_KEY))
    if setting is None:
        setting = AppSetting(key=FX_RATES_KEY, value_json="{}")
        db.add(setting)
    setting.value_json = json.dumps(data)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "fx_rates", "action": "update", "id": None})
    return FxRatesRead(**data)


@router.get("/company-profile", response_model=CompanyProfileRead)
def get_company_profile(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> CompanyProfileRead:
    setting = _get_or_create_setting(
        db,
        COMPANY_PROFILE_KEY,
        {
            "company_name": None,
            "default_language": "en",
            "logo_file_id": None,
            "logo_light_wide_file_id": None,
            "logo_light_small_file_id": None,
            "logo_dark_wide_file_id": None,
            "logo_dark_small_file_id": None,
            "currency": "SEK",
            "vat_number": None,
            "address_line1": None,
            "address_line2": None,
            "postal_code": None,
            "city": None,
            "country": None,
            "default_country": None,
            "contact_email": None,
            "contact_phone": None,
            "website": None,
        },
    )
    try:
        parsed = json.loads(setting.value_json or "{}")
    except Exception:
        parsed = {}

    company_name = parsed.get("company_name") if isinstance(parsed, dict) else None
    def resolve_logo_field(field_name: str) -> tuple[int | None, str | None]:
        file_id = parsed.get(field_name) if isinstance(parsed, dict) else None
        if not isinstance(file_id, int) or file_id <= 0:
            return None, None
        logo_file = db.get(AssetFile, file_id)
        if not logo_file or logo_file.is_deleted:
            return None, None
        return file_id, f"/api/v1/storage/files/{logo_file.id}/download"

    logo_file_id, logo_url = resolve_logo_field("logo_file_id")
    logo_light_wide_file_id, logo_light_wide_url = resolve_logo_field("logo_light_wide_file_id")
    logo_light_small_file_id, logo_light_small_url = resolve_logo_field("logo_light_small_file_id")
    logo_dark_wide_file_id, logo_dark_wide_url = resolve_logo_field("logo_dark_wide_file_id")
    logo_dark_small_file_id, logo_dark_small_url = resolve_logo_field("logo_dark_small_file_id")

    return CompanyProfileRead(
        company_name=company_name,
        default_language=(parsed.get("default_language") if isinstance(parsed, dict) else None) or "en",
        logo_file_id=logo_file_id,
        logo_url=logo_url,
        logo_light_wide_file_id=logo_light_wide_file_id,
        logo_light_wide_url=logo_light_wide_url,
        logo_light_small_file_id=logo_light_small_file_id,
        logo_light_small_url=logo_light_small_url,
        logo_dark_wide_file_id=logo_dark_wide_file_id,
        logo_dark_wide_url=logo_dark_wide_url,
        logo_dark_small_file_id=logo_dark_small_file_id,
        logo_dark_small_url=logo_dark_small_url,
        currency=parsed.get("currency") if isinstance(parsed, dict) else None,
        vat_number=parsed.get("vat_number") if isinstance(parsed, dict) else None,
        address_line1=parsed.get("address_line1") if isinstance(parsed, dict) else None,
        address_line2=parsed.get("address_line2") if isinstance(parsed, dict) else None,
        postal_code=parsed.get("postal_code") if isinstance(parsed, dict) else None,
        city=parsed.get("city") if isinstance(parsed, dict) else None,
        country=parsed.get("country") if isinstance(parsed, dict) else None,
        default_country=parsed.get("default_country") if isinstance(parsed, dict) else None,
        contact_email=parsed.get("contact_email") if isinstance(parsed, dict) else None,
        contact_phone=parsed.get("contact_phone") if isinstance(parsed, dict) else None,
        website=parsed.get("website") if isinstance(parsed, dict) else None,
    )


@router.put("/company-profile", response_model=CompanyProfileRead)
def update_company_profile(
    payload: CompanyProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    meta: AutoSaveMeta | None = Depends(get_autosave_meta),
) -> CompanyProfileRead:
    def validate_logo_field(field_name: str, file_id: int | None) -> tuple[int | None, str | None]:
        if file_id is None:
            return None, None
        logo_file = db.get(AssetFile, file_id)
        if not logo_file or logo_file.is_deleted:
            raise HTTPException(status_code=400, detail=f"{field_name} does not reference an existing file")
        return file_id, f"/api/v1/storage/files/{logo_file.id}/download"

    logo_file_id, logo_url = validate_logo_field("logo_file_id", payload.logo_file_id)
    logo_light_wide_file_id, logo_light_wide_url = validate_logo_field("logo_light_wide_file_id", payload.logo_light_wide_file_id)
    logo_light_small_file_id, logo_light_small_url = validate_logo_field("logo_light_small_file_id", payload.logo_light_small_file_id)
    logo_dark_wide_file_id, logo_dark_wide_url = validate_logo_field("logo_dark_wide_file_id", payload.logo_dark_wide_file_id)
    logo_dark_small_file_id, logo_dark_small_url = validate_logo_field("logo_dark_small_file_id", payload.logo_dark_small_file_id)

    setting = _get_or_create_setting(
        db,
        COMPANY_PROFILE_KEY,
        {
            "company_name": None,
            "default_language": "en",
            "logo_file_id": None,
            "logo_light_wide_file_id": None,
            "logo_light_small_file_id": None,
            "logo_dark_wide_file_id": None,
            "logo_dark_small_file_id": None,
            "currency": "SEK",
            "vat_number": None,
            "address_line1": None,
            "address_line2": None,
            "postal_code": None,
            "city": None,
            "country": None,
            "contact_email": None,
            "contact_phone": None,
            "website": None,
        },
    )
    before_profile = json.loads(setting.value_json or "{}")

    normalized_name = payload.company_name.strip() if isinstance(payload.company_name, str) else None
    normalized_default_language = payload.default_language.strip().lower() if isinstance(payload.default_language, str) else None
    if normalized_default_language not in {"en", "sv"}:
        normalized_default_language = "en"
    normalized_currency = payload.currency.strip().upper() if isinstance(payload.currency, str) else None
    normalized_vat = payload.vat_number.strip() if isinstance(payload.vat_number, str) else None
    normalized_address1 = payload.address_line1.strip() if isinstance(payload.address_line1, str) else None
    normalized_address2 = payload.address_line2.strip() if isinstance(payload.address_line2, str) else None
    normalized_postal = payload.postal_code.strip() if isinstance(payload.postal_code, str) else None
    normalized_city = payload.city.strip() if isinstance(payload.city, str) else None
    normalized_country = payload.country.strip() if isinstance(payload.country, str) else None
    normalized_default_country = payload.default_country.strip() if isinstance(payload.default_country, str) else None
    normalized_email = payload.contact_email.strip() if isinstance(payload.contact_email, str) else None
    normalized_phone = payload.contact_phone.strip() if isinstance(payload.contact_phone, str) else None
    normalized_website = payload.website.strip() if isinstance(payload.website, str) else None

    setting.value_json = json.dumps(
        {
            "company_name": normalized_name or None,
            "default_language": normalized_default_language,
            "logo_file_id": logo_file_id,
            "logo_light_wide_file_id": logo_light_wide_file_id,
            "logo_light_small_file_id": logo_light_small_file_id,
            "logo_dark_wide_file_id": logo_dark_wide_file_id,
            "logo_dark_small_file_id": logo_dark_small_file_id,
            "currency": normalized_currency or "SEK",
            "vat_number": normalized_vat or None,
            "address_line1": normalized_address1 or None,
            "address_line2": normalized_address2 or None,
            "postal_code": normalized_postal or None,
            "city": normalized_city or None,
            "country": normalized_country or None,
            "default_country": normalized_default_country or None,
            "contact_email": normalized_email or None,
            "contact_phone": normalized_phone or None,
            "website": normalized_website or None,
        }
    )
    db.commit()
    record_change(
        db,
        entity_type="company_profile",
        entity_id=1,
        before=before_profile,
        after=json.loads(setting.value_json or "{}"),
        actor=current_user,
        meta=meta,
    )
    db.commit()

    emit_realtime_event("settings.updated", {"entity": "company_profile", "action": "update", "id": None})
    return CompanyProfileRead(
        company_name=normalized_name or None,
        default_language=normalized_default_language,
        logo_file_id=logo_file_id,
        logo_url=logo_url,
        logo_light_wide_file_id=logo_light_wide_file_id,
        logo_light_wide_url=logo_light_wide_url,
        logo_light_small_file_id=logo_light_small_file_id,
        logo_light_small_url=logo_light_small_url,
        logo_dark_wide_file_id=logo_dark_wide_file_id,
        logo_dark_wide_url=logo_dark_wide_url,
        logo_dark_small_file_id=logo_dark_small_file_id,
        logo_dark_small_url=logo_dark_small_url,
        currency=normalized_currency or "SEK",
        vat_number=normalized_vat or None,
        address_line1=normalized_address1 or None,
        address_line2=normalized_address2 or None,
        postal_code=normalized_postal or None,
        city=normalized_city or None,
        country=normalized_country or None,
        default_country=normalized_default_country or None,
        contact_email=normalized_email or None,
        contact_phone=normalized_phone or None,
        website=normalized_website or None,
    )


@router.get("/label-templates", response_model=list[LabelTemplateRead])
def list_label_templates(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[LabelTemplateRead]:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)
    visible = [item for item in templates if _can_view_label_template(item, current_user)]
    return [LabelTemplateRead(**item) for item in visible]


@router.post("/label-templates", response_model=LabelTemplateRead)
def create_label_template(
    payload: LabelTemplateUpsert,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> LabelTemplateRead:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)

    new_template = _normalize_label_template_payload(payload, current_user)
    templates.insert(0, new_template)
    setting.value_json = json.dumps(templates)
    db.commit()

    emit_realtime_event(
        "settings.updated",
        {
            "entity": "label_template",
            "action": "create",
            "id": new_template["id"],
        },
    )
    return LabelTemplateRead(**new_template)


@router.put("/label-templates/{template_id}", response_model=LabelTemplateRead)
def update_label_template(
    template_id: str,
    payload: LabelTemplateUpsert,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> LabelTemplateRead:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)

    normalized_id = str(template_id or "").strip()
    if not normalized_id:
        raise HTTPException(status_code=400, detail="Template id is required")

    index = next((idx for idx, item in enumerate(templates) if item.get("id") == normalized_id), -1)
    if index < 0:
        raise HTTPException(status_code=404, detail="Label template not found")

    existing = templates[index]
    if not _can_edit_label_template(existing, current_user):
        raise HTTPException(status_code=403, detail="Insufficient permissions to edit this template")

    updated = _normalize_label_template_payload(payload, current_user, existing=existing)
    templates[index] = updated
    setting.value_json = json.dumps(templates)
    db.commit()

    emit_realtime_event(
        "settings.updated",
        {
            "entity": "label_template",
            "action": "update",
            "id": updated["id"],
        },
    )
    return LabelTemplateRead(**updated)


@router.delete("/label-templates/{template_id}")
def delete_label_template(
    template_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict[str, bool]:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)

    normalized_id = str(template_id or "").strip()
    if not normalized_id:
        raise HTTPException(status_code=400, detail="Template id is required")

    index = next((idx for idx, item in enumerate(templates) if item.get("id") == normalized_id), -1)
    if index < 0:
        raise HTTPException(status_code=404, detail="Label template not found")

    existing = templates[index]
    if not _can_edit_label_template(existing, current_user):
        raise HTTPException(status_code=403, detail="Insufficient permissions to delete this template")

    removed_id = existing.get("id")
    templates.pop(index)
    setting.value_json = json.dumps(templates)
    db.commit()

    emit_realtime_event(
        "settings.updated",
        {
            "entity": "label_template",
            "action": "delete",
            "id": removed_id,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
            access_token = _fetch_eventory_token(api_url, token_endpoint, username, password)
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
                pass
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


@router.get("/integrations/eventory/{instance_id}/products", response_model=EventoryProductsRead)
def eventory_products_preview(
    instance_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> EventoryProductsRead:
    config = _get_eventory_instance_config(db, instance_id)
    products = _fetch_eventory_products(config)
    normalized = [
        EventoryProductRead(
            id=str(item.get("id") or ""),
            name=str(item.get("name") or ""),
            description=str(item.get("description") or "").strip() or None,
            category=str(item.get("category") or "").strip() or None,
            price=float(item.get("price") or 0),
            quantity_available=max(0, int(item.get("quantity_available") or 0)),
        )
        for item in products
        if str(item.get("id") or "").strip() and str(item.get("name") or "").strip()
    ]
    return EventoryProductsRead(products=normalized, count=len(normalized))


@router.post("/integrations/eventory/{instance_id}/sync", response_model=EventorySyncStartRead)
def eventory_sync(
    instance_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> EventorySyncStartRead:
    target = str(instance_id or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Eventory instance id is required")

    _get_eventory_instance_config(db, target)

    with EVENTORY_SYNC_LOCK:
        if target in EVENTORY_SYNC_RUNNING:
            return EventorySyncStartRead(started=False, message="Sync already running for this Eventory instance")
        EVENTORY_SYNC_RUNNING.add(target)

    _set_eventory_sync_runtime_status(
        db,
        target,
        {
            "sync_running": True,
            "sync_started_at": datetime.utcnow().isoformat() + "Z",
            "sync_finished_at": None,
            "sync_progress_current": 0,
            "sync_progress_total": 0,
            "sync_progress_percent": 0,
            "sync_message": "Sync started",
        },
    )
    background_tasks.add_task(_run_eventory_sync_in_background, target)
    return EventorySyncStartRead(started=True, message="Sync started")


@router.get("/integrations/eventory/{instance_id}/sync", response_model=EventorySyncStatusRead)
def eventory_sync_status(
    instance_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> EventorySyncStatusRead:
    config = _get_eventory_instance_config(db, instance_id)
    current = max(0, int(config.get("sync_progress_current") or 0))
    total = max(0, int(config.get("sync_progress_total") or 0))
    percent = max(0, min(100, int(config.get("sync_progress_percent") or 0)))
    if total > 0:
        percent = max(percent, min(100, int(round((current / total) * 100))))

    return EventorySyncStatusRead(
        running=bool(config.get("sync_running") or False),
        progress_current=current,
        progress_total=total,
        progress_percent=percent,
        started_at=str(config.get("sync_started_at") or "").strip() or None,
        finished_at=str(config.get("sync_finished_at") or "").strip() or None,
        imported=max(0, int(config.get("last_sync_imported") or 0)),
        updated=max(0, int(config.get("last_sync_updated") or 0)),
        skipped=max(0, int(config.get("last_sync_skipped") or 0)),
        total=max(0, int(config.get("last_sync_total") or 0)),
        message=str(config.get("sync_message") or "").strip() or None,
    )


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
    stmt = select(Customer)
    if search_lower:
        stmt = stmt.where(Customer.name.ilike(f"%{search_lower}%"))
    stmt = stmt.order_by(Customer.name).limit(50)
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


@router.get("/integrations/stagewire/job-link/{job_id}")
def stagewire_job_link(job_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    """Signed URL that opens (or creates) the Stagewire job for this stockwire-rental job."""
    if db.get(Job, job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    instances = [
        i for i in (persisted.get("stagewire_instances") or [])
        if isinstance(i, dict) and i.get("enabled") and i.get("api_url") and i.get("api_key")
    ]
    if not instances:
        raise HTTPException(status_code=400, detail="No enabled Stagewire instance is configured")
    instance = instances[0]
    token = sign_deeplink(
        str(instance["api_key"]),
        src="stockwire",
        job_id=job_id,
        instance_id=str(instance["id"]),
        ttl_seconds=60 * 60 * 24 * 7,
    )
    base = str(instance["api_url"]).rstrip("/")
    return {"url": f"{base}/api/v1/stockwire/deeplink/job?token={token}"}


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


def _run_eventory_sync_in_background(instance_id: str) -> None:
    db = SessionLocal()
    try:
        _run_eventory_sync(db, instance_id)
    except Exception as exc:
        _set_eventory_sync_runtime_status(
            db,
            instance_id,
            {
                "sync_running": False,
                "sync_finished_at": datetime.utcnow().isoformat() + "Z",
                "sync_message": f"Sync failed: {str(exc)}",
            },
        )
    finally:
        with EVENTORY_SYNC_LOCK:
            EVENTORY_SYNC_RUNNING.discard(instance_id)
        db.close()


def _run_eventory_sync(db: Session, instance_id: str) -> EventorySyncRead:
    config = _get_eventory_instance_config(db, instance_id)

    _set_eventory_sync_runtime_status(
        db,
        instance_id,
        {
            "sync_running": True,
            "sync_progress_current": 0,
            "sync_progress_total": 100,
            "sync_progress_percent": 0,
            "sync_message": "Preparing Eventory sync",
        },
    )

    def on_fetch_progress(current: int, total: int, message: str) -> None:
        safe_total = max(1, int(total or 1))
        safe_current = max(0, int(current or 0))
        fetch_percent = max(0, min(60, int(round((safe_current / safe_total) * 60))))
        _set_eventory_sync_runtime_status(
            db,
            instance_id,
            {
                "sync_running": True,
                "sync_progress_current": fetch_percent,
                "sync_progress_total": 100,
                "sync_progress_percent": fetch_percent,
                "sync_message": message or "Fetching Eventory rental details",
            },
        )

    products = _fetch_eventory_products(config, on_progress=on_fetch_progress)

    imported = 0
    updated = 0
    skipped = 0
    processed = 0
    total = len(products)
    now = datetime.utcnow()
    supplier_name = str(config.get("supplier_name") or "").strip() or "Eventory"
    margin = max(0.0, float(config.get("price_margin_percent") or 0.0))

    supplier_company = db.scalar(
        select(Company).where(Company.name == supplier_name)
    )
    if supplier_company is None:
        supplier_company = Company(
            name=supplier_name,
            is_rental_supplier=True,
        )
        db.add(supplier_company)
        db.flush()

    _set_eventory_sync_runtime_status(
        db,
        instance_id,
        {
            "sync_running": True,
            "sync_progress_current": 60 if total > 0 else 100,
            "sync_progress_total": 100,
            "sync_progress_percent": 60 if total > 0 else 100,
            "sync_message": f"Syncing {total} products",
        },
    )

    for item in products:
        external_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not external_id or not name:
            skipped += 1
            processed += 1
            if total > 0:
                db_phase_percent = 60 + int(round((processed / total) * 40))
                _set_eventory_sync_runtime_status(
                    db,
                    instance_id,
                    {
                        "sync_progress_current": max(0, min(100, db_phase_percent)),
                        "sync_progress_total": 100,
                        "sync_progress_percent": max(0, min(100, db_phase_percent)),
                        "sync_message": f"Syncing products ({processed}/{total})",
                    },
                )
            continue

        category = str(item.get("category") or "").strip() or "general"
        rental_price = max(0.0, float(item.get("price") or 0.0))
        eventory_available_qty = max(0, int(item.get("quantity_available") or 0))
        packlists = item.get("packlists") if isinstance(item.get("packlists"), list) else []
        external_reference = f"{instance_id}:{external_id}"
        sku = f"EVT-{instance_id.upper()}-{external_id}"[:64]

        existing = db.scalar(
            select(Product).where(
                Product.external_source == "eventory",
                Product.external_reference == external_reference,
            )
        )
        if existing is None:
            existing = db.scalar(select(Product).where(Product.sku == sku))

        target_daily_rate = _apply_margin_price(rental_price, margin) if margin > 0 else rental_price

        if existing is None:
            row = Product(
                sku=sku,
                name=name,
                category=category,
                product_type="rental",
                is_rental_product=True,
                supplier_name=supplier_name,
                rental_price=rental_price,
                eventory_available_qty=eventory_available_qty,
                eventory_packlists_json=json.dumps(packlists, ensure_ascii=True),
                daily_rate=target_daily_rate,
                external_source="eventory",
                external_reference=external_reference,
                created_at=now,
            )
            db.add(row)
            db.flush()
            ps_link = ProductSupplier(
                product_id=row.id,
                supplier_id=supplier_company.id,
                is_primary=True,
            )
            db.add(ps_link)
            imported += 1
        else:
            existing.name = name
            existing.category = category
            existing.product_type = "rental"
            existing.is_rental_product = True
            existing.supplier_name = supplier_name
            existing.rental_price = rental_price
            existing.eventory_available_qty = eventory_available_qty
            existing.eventory_packlists_json = json.dumps(packlists, ensure_ascii=True)
            if margin > 0:
                existing.daily_rate = target_daily_rate
            existing.external_source = "eventory"
            existing.external_reference = external_reference
            existing_link = db.scalar(
                select(ProductSupplier).where(
                    ProductSupplier.product_id == existing.id,
                    ProductSupplier.supplier_id == supplier_company.id,
                )
            )
            if existing_link is None:
                ps_link = ProductSupplier(
                    product_id=existing.id,
                    supplier_id=supplier_company.id,
                    is_primary=True,
                )
                db.add(ps_link)
            updated += 1

        processed += 1
        if processed % 20 == 0:
            db.commit()
        if total > 0:
            db_phase_percent = 60 + int(round((processed / total) * 40))
            _set_eventory_sync_runtime_status(
                db,
                instance_id,
                {
                    "sync_progress_current": max(0, min(100, db_phase_percent)),
                    "sync_progress_total": 100,
                    "sync_progress_percent": max(0, min(100, db_phase_percent)),
                    "sync_message": f"Syncing products ({processed}/{total})",
                },
            )

    db.commit()
    _record_eventory_sync_status(
        db,
        instance_id,
        imported=imported,
        updated=updated,
        skipped=skipped,
        total=total,
    )
    message = f"Sync complete: {imported} imported, {updated} updated, {skipped} skipped"
    _set_eventory_sync_runtime_status(
        db,
        instance_id,
        {
            "sync_running": False,
            "sync_finished_at": datetime.utcnow().isoformat() + "Z",
            "sync_progress_current": 100,
            "sync_progress_total": 100,
            "sync_progress_percent": 100,
            "sync_message": message,
        },
    )
    emit_realtime_event(
        "inventory.updated",
        {
            "entity": "product",
            "action": "eventory_sync",
            "instance_id": instance_id,
            "imported": imported,
            "updated": updated,
            "skipped": skipped,
            "total": total,
        },
    )
    emit_realtime_event(
        "settings.updated",
        {
            "entity": "integration",
            "action": "eventory_sync_status",
            "instance_id": instance_id,
            "running": False,
            "progress_current": 100,
            "progress_total": 100,
            "progress_percent": 100,
        },
    )
    return EventorySyncRead(imported=imported, updated=updated, skipped=skipped, total=total, message=message)


def _get_or_create_setting(db: Session, key: str, default_value: object) -> AppSetting:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == key))
    if setting is None:
        setting = AppSetting(key=key, value_json=json.dumps(default_value))
        db.add(setting)
        db.commit()
        db.refresh(setting)
    return setting


def _parse_string_list(raw: str | None, fallback: list[str]) -> list[str]:
    if not raw:
        return fallback.copy()
    try:
        data = json.loads(raw)
    except Exception:
        return fallback.copy()
    if isinstance(data, list):
        return [str(item) for item in data]
    return fallback.copy()


def _parse_nested_string_list(raw: str | None, fallback: list[list[str]]) -> list[list[str]]:
    if not raw:
        return [path[:] for path in fallback]
    try:
        data = json.loads(raw)
    except Exception:
        return [path[:] for path in fallback]
    if not isinstance(data, list):
        return [path[:] for path in fallback]

    output: list[list[str]] = []
    for item in data:
        if not isinstance(item, list):
            continue
        output.append([str(part) for part in item])
    return output or [path[:] for path in fallback]


def _normalize_options_lower(options: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in options:
        value = str(item or "").strip().lower()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized or DEFAULT_LOCATION_TYPES.copy()


def _normalize_options_keep_case(options: list[str], fallback: list[str]) -> list[str]:
    normalized: list[str] = []
    seen_lower: set[str] = set()
    for item in options:
        value = str(item or "").strip()
        if not value:
            continue
        lower = value.lower()
        if lower in seen_lower:
            continue
        seen_lower.add(lower)
        normalized.append(value)
    return normalized or fallback.copy()


def _normalize_default_option(value: str | None, options: list[str]) -> str | None:
    if not options:
        return None
    requested = str(value or "").strip()
    if not requested:
        return options[0]

    requested_lower = requested.lower()
    for option in options:
        if option.lower() == requested_lower:
            return option
    return options[0]


def _normalize_category_paths(paths: list[list[str]]) -> list[list[str]]:
    normalized: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for path in paths:
        if not isinstance(path, list):
            continue
        parts = [str(part or "").strip() for part in path]
        parts = [part for part in parts if part]
        if not parts:
            continue
        dedupe_key = tuple(part.lower() for part in parts)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        normalized.append(parts)

    return normalized or [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]


def _merge_unique_lower(primary: list[str], secondary: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for values in (primary, secondary):
        for item in values:
            value = str(item or "").strip().lower()
            if not value or value in seen:
                continue
            seen.add(value)
            merged.append(value)
    return merged or DEFAULT_LOCATION_TYPES.copy()


def _get_used_zone_types(db: Session) -> list[str]:
    rows = db.scalars(select(Zone.zone_type)).all()
    normalized: list[str] = []
    seen: set[str] = set()
    for row in rows:
        value = str(row or "").strip().lower()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized


def _safe_interval_minutes(value: object) -> int:
    try:
        return max(0, min(int(value or 0), 10080))
    except (TypeError, ValueError):
        return 0


def _parse_integrations(raw: str | None) -> dict[str, object]:
    if not raw:
        return {
            "eventory_instances": [_normalize_eventory_instance(EventoryInstanceConfig(**DEFAULT_INTEGRATIONS["eventory_instances"][0]))],
            "productionplanner": DEFAULT_INTEGRATIONS.get("productionplanner", {}),
            "llm": {},
            "stockwire_instances": [],
        }
    try:
        data = json.loads(raw)
    except Exception:
        data = {}

    eventory_instances_raw = []
    if isinstance(data, dict):
        if isinstance(data.get("eventory_instances"), list):
            eventory_instances_raw = data.get("eventory_instances") or []
        elif isinstance(data.get("eventory"), dict):
            # Backward compatibility for old single-instance eventory shape.
            eventory_instances_raw = [
                {
                    "id": "eventory-main",
                    "name": "Eventory Main",
                    **(data.get("eventory") or {}),
                }
            ]
    normalized_instances = []
    for index, item in enumerate(eventory_instances_raw):
        if not isinstance(item, dict):
            item = {}
        payload = item if isinstance(item, dict) else {}
        if not payload.get("id"):
            payload = {**payload, "id": f"eventory-{index + 1}"}
        if not payload.get("name"):
            payload = {**payload, "name": f"Eventory {index + 1}"}
        try:
            normalized_instances.append(_normalize_eventory_instance(EventoryInstanceConfig(**payload)))
        except Exception:
            # Skip malformed entries
            continue
    if not normalized_instances:
        normalized_instances.append(_normalize_eventory_instance(EventoryInstanceConfig(**DEFAULT_INTEGRATIONS["eventory_instances"][0])))

    productionplanner_raw = {}
    if isinstance(data, dict) and isinstance(data.get("productionplanner"), dict):
        productionplanner_raw = data.get("productionplanner") or {}

    productionplanner_merged = {**DEFAULT_INTEGRATIONS.get("productionplanner", {}), **productionplanner_raw}
    productionplanner_merged["has_api_key"] = bool(productionplanner_merged.get("api_key"))

    llm_raw = {}
    if isinstance(data, dict):
        llm_val = data.get("llm")
        if isinstance(llm_val, dict):
            llm_raw = llm_val
        elif isinstance(llm_val, str) and llm_val:
            # Handle edge case where llm was stored as a string
            llm_raw = {"base_url": llm_val}

    # Parse stockwire instances
    stockwire_instances_raw = []
    if isinstance(data, dict) and isinstance(data.get("stockwire_instances"), list):
        stockwire_instances_raw = data.get("stockwire_instances") or []
    normalized_stockwire = []
    for index, item in enumerate(stockwire_instances_raw):
        if not isinstance(item, dict):
            continue
        instance_id = _normalize_instance_identifier(item.get("id")) or f"stockwire-{index + 1}"
        normalized_stockwire.append({
            "id": instance_id,
            "name": str(item.get("name") or "").strip() or instance_id,
            "enabled": bool(item.get("enabled")),
            "api_url": str(item.get("api_url") or "").strip() or None,
            "api_key": str(item.get("api_key") or "").strip() or None,
            "has_api_key": bool(str(item.get("api_key") or "").strip()),
            "inbound_key_name": str(item.get("inbound_key_name") or "").strip() or None,
            **{field: item[field] for field in PARTNER_SERVER_FIELDS if item.get(field) is not None},
            "supplier_company_id": item.get("supplier_company_id"),
            "remote_customer_id": str(item.get("remote_customer_id") or "").strip() or None,
            "create_subrent_jobs": bool(item.get("create_subrent_jobs")),
            "accept_subrent_jobs": bool(item.get("accept_subrent_jobs")),
            "catalog_sync_interval_minutes": _safe_interval_minutes(item.get("catalog_sync_interval_minutes")),
            "product_mappings": [
                {
                    "local_product_id": int(mapping["local_product_id"]),
                    "remote_product_sku": str(mapping.get("remote_product_sku") or "").strip(),
                }
                for mapping in item.get("product_mappings", [])
                if isinstance(mapping, dict)
                and str(mapping.get("local_product_id", "")).isdecimal()
                and str(mapping.get("remote_product_sku") or "").strip()
            ] if isinstance(item.get("product_mappings"), list) else [],
        })

    stagewire_raw = data.get("stagewire_instances") if isinstance(data, dict) else None
    normalized_stagewire_instances: list[dict[str, object]] = []
    for index, item in enumerate(stagewire_raw if isinstance(stagewire_raw, list) else []):
        if not isinstance(item, dict):
            continue
        sw_id = _normalize_instance_identifier(item.get("id")) or f"stagewire-{index + 1}"
        raw_customer = item.get("default_customer_id")
        normalized_stagewire_instances.append({
            "id": sw_id,
            "name": str(item.get("name") or "").strip() or sw_id,
            "enabled": bool(item.get("enabled")),
            "api_url": str(item.get("api_url") or "").strip() or None,
            "api_key": str(item.get("api_key") or "").strip() or None,
            "default_customer_id": raw_customer if isinstance(raw_customer, int) else None,
        })

    return {
        "eventory_instances": normalized_instances,
        "productionplanner": productionplanner_merged,
        "llm": llm_raw,
        "stockwire_instances": normalized_stockwire,
        "stagewire_instances": normalized_stagewire_instances,
    }


def _parse_label_templates(raw: str | None) -> list[dict[str, object]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except Exception:
        return []
    if not isinstance(data, list):
        return []

    normalized: list[dict[str, object]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            parsed = LabelTemplateRead(**item)
        except Exception:
            continue
        normalized.append(parsed.model_dump())
    return normalized


def _normalize_label_template_payload(
    payload: LabelTemplateUpsert,
    current_user: User,
    existing: dict[str, object] | None = None,
) -> dict[str, object]:
    now = datetime.utcnow().isoformat()
    existing_id = str(existing.get("id") or "").strip() if isinstance(existing, dict) else ""
    template_id = existing_id or f"tpl-{int(datetime.utcnow().timestamp() * 1000)}"

    created_by_user_id = int(existing.get("created_by_user_id") or 0) if isinstance(existing, dict) else int(current_user.id or 0)
    created_by_name = str(existing.get("created_by_name") or "").strip() if isinstance(existing, dict) else str(current_user.full_name or current_user.email or "")
    created_at = str(existing.get("created_at") or "").strip() if isinstance(existing, dict) else now

    if not created_by_user_id:
        created_by_user_id = int(current_user.id or 0)
    if not created_by_name:
        created_by_name = str(current_user.full_name or current_user.email or "")
    if not created_at:
        created_at = now

    clean_roles: list[str] = []
    for role in payload.edit_roles or []:
        value = str(role or "").strip().lower()
        if value not in {"admin", "manager", "viewer"}:
            continue
        if value in clean_roles:
            continue
        clean_roles.append(value)
    if not clean_roles:
        clean_roles = ["admin", "manager"]

    canvas = LabelTemplateCanvas(**payload.canvas.model_dump())
    elements = [LabelTemplateElement(**item.model_dump()) for item in (payload.elements or [])]

    normalized = LabelTemplateRead(
        id=template_id,
        name=str(payload.name or "").strip(),
        entity_type=payload.entity_type,
        print_preset=payload.print_preset,
        wide_label=payload.wide_label,
        visibility=payload.visibility,
        edit_roles=clean_roles,
        canvas=canvas,
        elements=elements,
        created_by_user_id=created_by_user_id,
        created_by_name=created_by_name,
        created_at=created_at,
        updated_at=now,
    )
    return normalized.model_dump()


def _can_view_label_template(template: dict[str, object], current_user: User) -> bool:
    role = str(current_user.role or "").strip().lower()
    visibility = str(template.get("visibility") or "all").strip().lower()
    owner_id = int(template.get("created_by_user_id") or 0)
    current_user_id = int(current_user.id or 0)

    if role == "admin" or bool(getattr(current_user, "is_admin", False)):
        return True
    if visibility == "all":
        return True
    if visibility == "owner":
        return owner_id > 0 and owner_id == current_user_id
    if visibility == "admin":
        return role == "admin"
    return True


def _can_edit_label_template(template: dict[str, object], current_user: User) -> bool:
    role = str(current_user.role or "").strip().lower()
    if role == "admin" or bool(getattr(current_user, "is_admin", False)):
        return True

    owner_id = int(template.get("created_by_user_id") or 0)
    current_user_id = int(current_user.id or 0)
    if owner_id > 0 and owner_id == current_user_id:
        return True

    edit_roles = template.get("edit_roles")
    if isinstance(edit_roles, list):
        normalized_roles = {str(item or "").strip().lower() for item in edit_roles}
        if role in normalized_roles:
            return True

    return False


def _normalize_eventory_instance(config: EventoryInstanceConfig) -> dict[str, object]:
    base = _normalize_plugin_config(config)
    identifier = _normalize_instance_identifier(config.id) or "eventory-main"
    name = str(config.name or "").strip() or identifier
    return {
        "id": identifier,
        "name": name,
        **base,
    }


INTEGRATION_ALLOWED_HOSTS: dict[str, set[str]] = {
    "eventory": {"api.eventory.se", "api.eventory.cc"},
    "productionplanner": {"api.productionplanner.io"},
}


def _ensure_allowed_integration_host(plugin_key: str, raw_url: str) -> None:
    parsed = urlparse(str(raw_url or "").strip())
    hostname = (parsed.hostname or "").lower()
    allowed_hosts = INTEGRATION_ALLOWED_HOSTS.get(str(plugin_key or "").strip().lower(), set())
    if not hostname or (allowed_hosts and hostname not in allowed_hosts):
        raise HTTPException(status_code=400, detail="API URL host is not allowed for this integration")


def _canonicalize_allowed_integration_url(plugin_key: str, raw_url: str) -> str:
    parsed = urlparse(str(raw_url or "").strip())
    hostname = (parsed.hostname or "").lower()
    allowed_hosts = INTEGRATION_ALLOWED_HOSTS.get(str(plugin_key or "").strip().lower(), set())
    if not hostname or not allowed_hosts or hostname not in allowed_hosts:
        raise HTTPException(status_code=400, detail="API URL host is not allowed for this integration")
    canonical_host = hostname
    if parsed.port is not None:
        netloc = f"{canonical_host}:{parsed.port}"
    else:
        netloc = canonical_host
    return parsed._replace(netloc=netloc).geturl()


def _validate_outbound_integration_url(raw_url: str, *, allow_custom_public_host: bool = False) -> str:
    candidate = str(raw_url or "").strip()
    try:
        parsed = urlparse(candidate)
        hostname = parsed.hostname
    except ValueError:
        raise HTTPException(status_code=400, detail="API URL contains an invalid host")

    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="API URL must use http or https")

    if not hostname:
        raise HTTPException(status_code=400, detail="API URL must include a hostname")

    normalized_host = hostname.rstrip(".").lower()
    if not allow_custom_public_host and normalized_host not in ALLOWED_OUTBOUND_INTEGRATION_HOSTS:
        raise HTTPException(status_code=400, detail="API URL host is not allowed")

    if parsed.username is not None or parsed.password is not None:
        raise HTTPException(status_code=400, detail="API URL must not contain credentials")

    try:
        port = parsed.port
    except ValueError:
        raise HTTPException(status_code=400, detail="API URL contains an invalid port")

    if port is not None and port <= 0:
        raise HTTPException(status_code=400, detail="API URL port is invalid")

    try:
        resolved = socket.getaddrinfo(hostname, port or None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise HTTPException(status_code=400, detail="API URL host could not be resolved")

    if not resolved:
        raise HTTPException(status_code=400, detail="API URL host could not be resolved")

    for entry in resolved:
        address = entry[4][0]
        ip_obj = ipaddress.ip_address(address)
        if _is_disallowed_outbound_ip(ip_obj):
            raise HTTPException(status_code=400, detail="API URL resolves to a non-public IP address")

    return candidate


def _is_disallowed_outbound_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not ip_obj.is_global or ip_obj.is_multicast


class _DisallowedOutboundPeerURLError(URLError):
    pass


def _is_disallowed_outbound_peer_error(exc: URLError) -> bool:
    if isinstance(exc, _DisallowedOutboundPeerURLError):
        return True
    reason = getattr(exc, "reason", None)
    if isinstance(reason, _DisallowedOutboundPeerURLError):
        return True
    if isinstance(reason, str) and "disallowed network address" in reason.lower():
        return True
    return "disallowed network address" in str(exc).lower()


def _validate_connected_outbound_socket(sock: socket.socket):
    try:
        peer_ip = sock.getpeername()[0]
    except OSError as exc:
        try:
            sock.close()
        except OSError:
            pass
        raise URLError("Unable to validate outbound peer address") from exc

    ip_obj = ipaddress.ip_address(peer_ip)
    if _is_disallowed_outbound_ip(ip_obj):
        try:
            sock.close()
        except OSError:
            pass
        raise _DisallowedOutboundPeerURLError("Outbound connection resolved to a disallowed network address")


class _ValidatedHTTPConnection(HTTPConnection):
    def connect(self) -> None:
        super().connect()
        _validate_connected_outbound_socket(self.sock)


class _ValidatedHTTPSConnection(HTTPSConnection):
    def connect(self) -> None:
        # Perform TCP connect only (via HTTPConnection) so we can validate
        # the raw socket before the TLS handshake begins.
        HTTPConnection.connect(self)
        _validate_connected_outbound_socket(self.sock)
        # Now complete the TLS handshake, mirroring HTTPSConnection.connect.
        server_hostname = self._tunnel_host or self.host
        self.sock = self._context.wrap_socket(self.sock, server_hostname=server_hostname)


class _ValidatedHTTPHandler(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_ValidatedHTTPConnection, req)


class _ValidatedHTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_ValidatedHTTPSConnection, req)


def _open_outbound_integration_request(
    req: Request,
    timeout: int,
    *,
    allow_custom_public_host: bool = False,
):
    _validate_outbound_integration_url(
        req.full_url,
        allow_custom_public_host=allow_custom_public_host,
    )
    opener = build_opener(ProxyHandler({}), _NoRedirectHandler(), _ValidatedHTTPHandler(), _ValidatedHTTPSHandler())
    return opener.open(req, timeout=timeout)


def _normalize_plugin_config(config: IntegrationPluginConfig) -> dict[str, object]:
    api_url = str(config.api_url or "").strip() or DEFAULT_EVENTORY_API_URL
    api_key = str(config.api_key or "").strip() or None
    username = str(config.username or "").strip() or None
    password = str(config.password or "").strip() or None
    token_endpoint = str(config.token_endpoint or "").strip() or None
    supplier_name = str(config.supplier_name or "").strip() or None
    last_sync_at = str(config.last_sync_at or "").strip() or None
    sync_started_at = str(config.sync_started_at or "").strip() or None
    sync_finished_at = str(config.sync_finished_at or "").strip() or None
    sync_message = str(config.sync_message or "").strip() or None

    return {
        "enabled": bool(config.enabled),
        "api_url": api_url,
        "api_key": api_key,
        "username": username,
        "password": password,
        "token_endpoint": token_endpoint,
        "supplier_name": supplier_name,
        "sync_interval_minutes": max(0, int(config.sync_interval_minutes or 0)),
        "price_margin_percent": max(0.0, float(config.price_margin_percent or 0)),
        "create_jobs": bool(getattr(config, "create_jobs", False)),
        "rental_customer_id": str(getattr(config, "rental_customer_id", "") or ""),
        "auto_scan_out_on_receive": bool(getattr(config, "auto_scan_out_on_receive", False)),
        "auto_scan_in_on_return": bool(getattr(config, "auto_scan_in_on_return", False)),
        "last_sync_at": last_sync_at,
        "last_sync_imported": max(0, int(config.last_sync_imported or 0)),
        "last_sync_updated": max(0, int(config.last_sync_updated or 0)),
        "last_sync_skipped": max(0, int(config.last_sync_skipped or 0)),
        "last_sync_total": max(0, int(config.last_sync_total or 0)),
        "sync_running": bool(config.sync_running),
        "sync_started_at": sync_started_at,
        "sync_finished_at": sync_finished_at,
        "sync_progress_current": max(0, int(config.sync_progress_current or 0)),
        "sync_progress_total": max(0, int(config.sync_progress_total or 0)),
        "sync_progress_percent": max(0, min(100, int(config.sync_progress_percent or 0))),
        "sync_message": sync_message,
    }


def _validate_url_port(raw_url: str, label: str) -> None:
    value = str(raw_url or "").strip()
    if not value:
        return
    try:
        port = urlparse(value).port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port") from exc
    if port is not None and port <= 0:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port")


def _is_public_ip_address(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return ip.is_global


def _validate_outbound_api_url(raw_url: str) -> str:
    parsed = urlparse(str(raw_url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("API URL must use http or https")
    if not parsed.hostname:
        raise ValueError("API URL hostname is required")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("API URL must not contain credentials")

    try:
        parsed_port = parsed.port
    except ValueError as exc:
        raise ValueError("API URL port is invalid") from exc
    if parsed_port is not None and parsed_port <= 0:
        raise ValueError("API URL port is invalid")
    resolved_port = parsed_port if parsed_port is not None else (443 if parsed.scheme == "https" else 80)

    try:
        resolved = socket.getaddrinfo(parsed.hostname, resolved_port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise ValueError("API URL hostname could not be resolved") from exc

    addresses = {str(entry[4][0]) for entry in resolved if entry and len(entry) > 4 and entry[4]}
    if not addresses:
        raise ValueError("API URL hostname could not be resolved")

    for candidate_ip in addresses:
        if not _is_public_ip_address(candidate_ip):
            raise ValueError("API URL resolves to a non-public IP address")

    hostname = str(parsed.hostname)
    netloc = f"[{hostname}]" if ":" in hostname else hostname
    if parsed_port is not None:
        netloc = f"{netloc}:{parsed_port}"
    return parsed._replace(netloc=netloc).geturl()


def _parse_product_defaults(raw: str | None) -> dict[str, object]:
    fallback = {
        "brand_options": DEFAULT_BRAND_OPTIONS.copy(),
        "manufacturer_options": DEFAULT_MANUFACTURER_OPTIONS.copy(),
        "default_brand": DEFAULT_BRAND_OPTIONS[0],
        "default_manufacturer": DEFAULT_MANUFACTURER_OPTIONS[0],
        "brand_manufacturer_map": DEFAULT_BRAND_MANUFACTURER_MAP.copy(),
        "brand_links": DEFAULT_BRAND_LINKS.copy(),
        "manufacturer_links": DEFAULT_MANUFACTURER_LINKS.copy(),
    }
    if not raw:
        return fallback

    try:
        data = json.loads(raw)
    except Exception:
        return fallback

    if not isinstance(data, dict):
        return fallback

    brand_options = _normalize_options_keep_case(data.get("brand_options") or [], DEFAULT_BRAND_OPTIONS)
    manufacturer_options = _normalize_options_keep_case(data.get("manufacturer_options") or [], DEFAULT_MANUFACTURER_OPTIONS)
    brand_manufacturer_map = _normalize_brand_manufacturer_map(data.get("brand_manufacturer_map") or {}, brand_options, manufacturer_options)
    brand_links = _normalize_links(data.get("brand_links") or {}, brand_options)
    manufacturer_links = _normalize_links(data.get("manufacturer_links") or {}, manufacturer_options)

    return {
        "brand_options": brand_options,
        "manufacturer_options": manufacturer_options,
        "default_brand": _normalize_default_option(data.get("default_brand"), brand_options),
        "default_manufacturer": _normalize_default_option(data.get("default_manufacturer"), manufacturer_options),
        "brand_manufacturer_map": brand_manufacturer_map,
        "brand_links": brand_links,
        "manufacturer_links": manufacturer_links,
    }


def _normalize_brand_manufacturer_map(
    raw_map: dict[str, str],
    brand_options: list[str],
    manufacturer_options: list[str],
) -> dict[str, str]:
    if not isinstance(raw_map, dict):
        return {}

    normalized: dict[str, str] = {}
    for raw_brand, raw_manufacturer in raw_map.items():
        brand = _find_matching_option(str(raw_brand or ""), brand_options)
        manufacturer = _find_matching_option(str(raw_manufacturer or ""), manufacturer_options)
        if not brand or not manufacturer:
            continue
        normalized[brand] = manufacturer
    return normalized


def _normalize_links(raw_links: dict[str, str], options: list[str]) -> dict[str, str]:
    if not isinstance(raw_links, dict):
        return {}

    normalized: dict[str, str] = {}
    for raw_key, raw_url in raw_links.items():
        key = _find_matching_option(str(raw_key or ""), options)
        url = str(raw_url or "").strip()
        if not key or not url:
            continue
        normalized[key] = url
    return normalized


def _find_matching_option(value: str, options: list[str]) -> str | None:
    needle = str(value or "").strip().lower()
    if not needle:
        return None
    for option in options:
        if option.lower() == needle:
            return option
    return None


def _get_eventory_instance_config(db: Session, instance_id: str) -> dict[str, object]:
    key = str(instance_id or "").strip()
    key_normalized = _normalize_instance_identifier(key)
    if not key:
        raise HTTPException(status_code=400, detail="Instance ID is required")

    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    parsed = _parse_integrations(setting.value_json)
    instances = parsed.get("eventory_instances") if isinstance(parsed, dict) else []
    if not isinstance(instances, list):
        instances = []

    for item in instances:
        item_id = str(item.get("id") or "").strip()
        item_id_normalized = _normalize_instance_identifier(item_id)
        item_name_normalized = _normalize_instance_identifier(item.get("name"))
        if key not in {item_id, item_id_normalized, item_name_normalized} and key_normalized not in {
            item_id,
            item_id_normalized,
            item_name_normalized,
        }:
            continue

        cfg = dict(item)
        if not bool(cfg.get("enabled")):
            raise HTTPException(status_code=409, detail="Eventory instance is disabled")

        _validate_integration_url(str(cfg.get("api_url") or ""), "API URL")
        token_endpoint = str(cfg.get("token_endpoint") or "").strip()
        if token_endpoint:
            _validate_integration_url(token_endpoint, "Token endpoint")

        username = str(cfg.get("username") or "").strip()
        password = str(cfg.get("password") or "").strip()
        api_url = str(cfg.get("api_url") or "").strip().lower()
        api_key = str(cfg.get("api_key") or "").strip()

        if (username or password) and not token_endpoint and not api_url.startswith("https://"):
            raise HTTPException(status_code=400, detail="API URL must use HTTPS when username/password are configured")
        if (username or password) and token_endpoint and not token_endpoint.lower().startswith("https://"):
            raise HTTPException(status_code=400, detail="Token endpoint must use HTTPS when username/password are configured")
        if api_key and not api_url.startswith("https://"):
            raise HTTPException(status_code=400, detail="API URL must use HTTPS when API key is configured")

        interval = int(cfg.get("sync_interval_minutes") or 0)
        if interval not in ALLOWED_SYNC_INTERVALS:
            raise HTTPException(status_code=400, detail="Invalid sync interval")

        return cfg

    raise HTTPException(status_code=404, detail=f"Unknown Eventory instance: {key}")


def _get_stockwire_instance_config(db: Session, instance_id: str) -> dict[str, object]:
    key = str(instance_id or "").strip()
    key_normalized = _normalize_instance_identifier(key)
    if not key:
        raise HTTPException(status_code=400, detail="Instance ID is required")

    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    parsed = _parse_integrations(setting.value_json)
    instances = parsed.get("stockwire_instances") if isinstance(parsed, dict) else []
    if not isinstance(instances, list):
        instances = []

    for item in instances:
        item_id = str(item.get("id") or "").strip()
        item_id_normalized = _normalize_instance_identifier(item_id)
        item_name_normalized = _normalize_instance_identifier(item.get("name"))
        if key not in {item_id, item_id_normalized, item_name_normalized} and key_normalized not in {
            item_id,
            item_id_normalized,
            item_name_normalized,
        }:
            continue

        cfg = dict(item)
        if not bool(cfg.get("enabled")):
            raise HTTPException(status_code=409, detail="Stockwire instance is disabled")

        api_url = str(cfg.get("api_url") or "").strip()
        if not api_url:
            raise HTTPException(status_code=400, detail="Stockwire instance API URL is not configured")

        api_key = str(cfg.get("api_key") or "").strip()
        if api_key and not api_url.lower().startswith("https://"):
            raise HTTPException(status_code=400, detail="API URL must use HTTPS when API key is configured")

        return cfg

    raise HTTPException(status_code=404, detail=f"Unknown Stockwire instance: {key}")


def _test_stockwire_connection(
    payload: IntegrationConnectionTestRequest,
    persisted: dict[str, object],
) -> IntegrationConnectionTestRead:
    plugin_key = "stockwire"
    config = payload.config
    api_url = str(getattr(config, "api_url", None) or "").strip()
    api_key = str(getattr(config, "api_key", None) or "").strip()

    if not api_url:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL is required to test connection",
        )

    parsed_url = urlparse(api_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must be an absolute http(s) URL",
        )

    if parsed_url.username or parsed_url.password:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must not contain embedded credentials",
        )

    try:
        port = parsed_url.port
    except ValueError:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL contains an invalid port",
        )

    if port is not None and port <= 0:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL contains an invalid port",
        )

    allow_insecure = settings.allow_insecure_integration_hosts
    if api_key and parsed_url.scheme != "https" and not allow_insecure:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must use HTTPS when API key is configured",
        )

    # Validate hostname resolves to a public IP (SSRF protection); skipped when
    # allow_insecure_integration_hosts is enabled (opt-in for ingress URLs that resolve
    # to internal IPs).
    if not allow_insecure:
        hostname = parsed_url.hostname or ""
        try:
            resolved = socket.getaddrinfo(hostname, port or None, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message="API URL host could not be resolved",
            )

        for entry in resolved:
            address = entry[4][0]
            try:
                ip_obj = ipaddress.ip_address(address)
                if _is_disallowed_outbound_ip(ip_obj):
                    return IntegrationConnectionTestRead(
                        ok=False,
                        plugin=plugin_key,
                        message="API URL resolves to a non-public IP address",
                    )
            except ValueError:
                # ipaddress.ip_address raises ValueError for non-IP strings (e.g. IPv6 zone IDs);
                # skip those entries and continue checking the remaining resolved addresses
                pass

    # Reconstruct the health URL from parsed components to prevent SSRF via URL manipulation
    netloc = parsed_url.hostname or ""
    if parsed_url.port:
        netloc = f"{netloc}:{parsed_url.port}"
    health_url = f"{parsed_url.scheme}://{netloc}/api/v1/health"
    headers: dict[str, str] = {
        "User-Agent": "stockwire-rental-settings-test/1.0",
        "Accept": "application/json",
    }
    if api_key:
        headers["X-API-Key"] = api_key

    try:
        response = httpx.get(health_url, headers=headers, timeout=8.0, follow_redirects=False)
        if response.status_code < 400:
            return IntegrationConnectionTestRead(
                ok=True,
                plugin=plugin_key,
                message=f"Connected to Stockwire instance (status {response.status_code})",
                status_code=response.status_code,
            )
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message=f"Stockwire instance returned status {response.status_code}",
            status_code=response.status_code,
        )
    except httpx.HTTPError as exc:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message=f"Connection failed: {exc}",
        )


def _normalize_stagewire_instances(
    incoming: list[Any], persisted_list: list[Any]
) -> list[dict[str, object]]:
    """Validate and normalize Stagewire instances; blank api_key keeps the stored one."""
    persisted_by_id = {
        str(item.get("id") or "").strip(): item
        for item in persisted_list
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    out: list[dict[str, object]] = []
    for sw_instance in incoming:
        api_url = str(sw_instance.api_url or "").strip()
        if api_url:
            _validate_url_port(api_url, "API URL")
            parsed_sw = urlparse(api_url)
            if parsed_sw.scheme not in {"http", "https"}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Stagewire API URL must use http or https",
                )
        instance_id = _normalize_instance_identifier(sw_instance.id) or "stagewire-main"
        persisted_sw = persisted_by_id.get(instance_id) or {}
        incoming_api_key = str(sw_instance.api_key or "").strip() or None
        persisted_api_key = str(persisted_sw.get("api_key") or "").strip() or None
        api_key = incoming_api_key if incoming_api_key is not None else persisted_api_key
        out.append({
            "id": instance_id,
            "name": str(sw_instance.name or "").strip() or instance_id,
            "enabled": bool(sw_instance.enabled),
            "api_url": api_url or None,
            "api_key": api_key,
            "default_customer_id": sw_instance.default_customer_id,
        })
    return out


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


def _get_stagewire_instance_config(db: Session, instance_id: str) -> dict[str, object]:
    """Resolve a stored stagewire integration instance by id from the integrations blob."""
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    persisted = _parse_integrations(setting.value_json)
    instances = persisted.get("stagewire_instances") if isinstance(persisted, dict) else []
    if not isinstance(instances, list):
        instances = []
    normalized_id = _normalize_instance_identifier(instance_id)
    for item in instances:
        if not isinstance(item, dict):
            continue
        if _normalize_instance_identifier(item.get("id")) == normalized_id:
            return item
    if instances:
        return instances[0]
    raise HTTPException(status_code=404, detail="Stagewire instance not found")


def _test_stagewire_connection(
    payload: IntegrationConnectionTestRequest,
    persisted: dict[str, object],
) -> IntegrationConnectionTestRead:
    """Validate a Stagewire instance by probing its health endpoint.

    Stagewire exposes HTTPBearer auth, so we send ``Authorization: Bearer <key>``
    (unlike the stockwire supplier integration which uses ``X-API-Key``) and call
    ``/api/v1/health/ready``.
    """
    plugin_key = "stagewire"
    config = payload.config
    api_url = str(getattr(config, "api_url", None) or "").strip()
    api_key = str(getattr(config, "api_key", None) or "").strip()

    # Fall back to the first stored stagewire instance when no inline config.
    if not api_url:
        instances = persisted.get("stagewire_instances") if isinstance(persisted, dict) else []
        if isinstance(instances, list) and instances:
            api_url = str(instances[0].get("api_url") or "").strip()
            api_key = api_key or str(instances[0].get("api_key") or "").strip()

    if not api_url:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL is required to test connection",
        )

    parsed_url = urlparse(api_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must be an absolute http(s) URL",
        )

    if parsed_url.username or parsed_url.password:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must not contain embedded credentials",
        )

    try:
        port = parsed_url.port
    except ValueError:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL contains an invalid port",
        )

    if port is not None and port <= 0:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL contains an invalid port",
        )

    allow_insecure = settings.allow_insecure_integration_hosts
    if api_key and parsed_url.scheme != "https" and not allow_insecure:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message="API URL must use HTTPS when API key is configured",
        )

    # Validate hostname resolves to a public IP (SSRF protection); skipped when
    # allow_insecure_integration_hosts is enabled (opt-in for ingress URLs that resolve
    # to internal IPs).
    if not allow_insecure:
        hostname = parsed_url.hostname or ""
        try:
            resolved = socket.getaddrinfo(hostname, port or None, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            return IntegrationConnectionTestRead(
                ok=False,
                plugin=plugin_key,
                message="API URL host could not be resolved",
            )

        for entry in resolved:
            address = entry[4][0]
            try:
                ip_obj = ipaddress.ip_address(address)
                if _is_disallowed_outbound_ip(ip_obj):
                    return IntegrationConnectionTestRead(
                        ok=False,
                        plugin=plugin_key,
                        message="API URL resolves to a non-public IP address",
                    )
            except ValueError:
                # address is a hostname rather than a literal IP; SSRF checks below handle it
                pass

    # Reconstruct the health URL from parsed components to prevent SSRF via URL manipulation
    netloc = parsed_url.hostname or ""
    if parsed_url.port:
        netloc = f"{netloc}:{parsed_url.port}"
    health_url = f"{parsed_url.scheme}://{netloc}/api/v1/health/ready"
    headers: dict[str, str] = {
        "User-Agent": "stockwire-rental-settings-test/1.0",
        "Accept": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        response = httpx.get(health_url, headers=headers, timeout=8.0, follow_redirects=False)
        if response.status_code < 400:
            return IntegrationConnectionTestRead(
                ok=True,
                plugin=plugin_key,
                message=f"Connected to Stagewire instance (status {response.status_code})",
                status_code=response.status_code,
            )
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message=f"Stagewire instance returned status {response.status_code}",
            status_code=response.status_code,
        )
    except httpx.HTTPError as exc:
        return IntegrationConnectionTestRead(
            ok=False,
            plugin=plugin_key,
            message=f"Connection failed: {exc}",
        )


def _normalize_instance_identifier(raw_value: object) -> str:
    value = str(raw_value or "").strip().lower()
    if not value:
        return ""
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = value.strip("-")
    return value


def _validate_integration_url(raw_url: str, label: str) -> None:
    value = str(raw_url or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail=f"{label} is required")

    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=422, detail=f"{label} must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail=f"{label} must not contain embedded credentials")
    try:
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port") from exc
    if port is not None and port <= 0:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port")

    host = (parsed.hostname or "").strip()
    if not host:
        raise HTTPException(status_code=422, detail=f"{label} hostname is invalid")

    host_l = host.lower()
    if host_l in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(status_code=422, detail=f"{label} must not target localhost")

    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_blocked_ip(ip_obj):
            raise HTTPException(status_code=422, detail=f"{label} must not target private/reserved IP addresses")
        return
    except ValueError:
        # host is not an IP-address literal; fall through to DNS resolution below
        pass

    try:
        resolved = socket.getaddrinfo(host, None)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"{label} hostname could not be resolved: {exc}") from exc

    for item in resolved:
        candidate = item[4][0]
        try:
            ip_obj = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if _is_blocked_ip(ip_obj):
            raise HTTPException(status_code=422, detail=f"{label} resolves to private/reserved IP addresses")


def _is_blocked_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _eventory_set_headers(headers: dict[str, str], oauth_token: str | None, api_key: str | None) -> None:
    token = str(oauth_token or "").strip()
    key = str(api_key or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    if key:
        headers["X-API-Key"] = key


def _eventory_scan_out_pack_list(api_url: str, headers: dict[str, str], pack_list_id: str) -> None:
    """Mark an Eventory pack list as scanned out (items dispatched to client)."""
    scan_url = urljoin(api_url.rstrip("/") + "/", f"pack-lists/{pack_list_id}/scan-out")
    req = Request(scan_url, data=b"{}", headers=headers, method="POST")
    try:
        with _open_outbound_integration_request(req, timeout=10) as _resp:
            pass
    except HTTPError:  # non-2xx response – best-effort, ignore
        pass
    except (URLError, Exception):  # noqa: BLE001 – network/unexpected error; best-effort
        pass


def _eventory_scan_in_pack_list(api_url: str, headers: dict[str, str], pack_list_id: str) -> None:
    """Mark an Eventory pack list as scanned in (items returned from client)."""
    scan_url = urljoin(api_url.rstrip("/") + "/", f"pack-lists/{pack_list_id}/scan-in")
    req = Request(scan_url, data=b"{}", headers=headers, method="POST")
    try:
        with _open_outbound_integration_request(req, timeout=10) as _resp:
            pass
    except HTTPError:  # non-2xx response – best-effort, ignore
        pass
    except (URLError, Exception):  # noqa: BLE001 – network/unexpected error; best-effort
        pass


def _fetch_eventory_products(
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
        oauth_token = _fetch_eventory_token(api_url, token_endpoint, username, password)

    inventory_url = urljoin(api_url.rstrip("/") + "/", "inventory-rentals")
    headers = {
        "User-Agent": "stockwire-rental-eventory-sync/1.0",
        "Accept": "application/json",
    }
    _eventory_set_headers(headers, oauth_token, api_key)

    req = Request(inventory_url, headers=headers, method="GET")
    try:
        with _open_outbound_integration_request(req, timeout=15) as response:
            if int(getattr(response, "status", 0) or 0) != 200:
                raise HTTPException(status_code=502, detail=f"Eventory inventory endpoint returned status {getattr(response, 'status', 0)}")
            payload = json.loads(response.read().decode("utf-8") or "[]")
            if not isinstance(payload, list):
                raise HTTPException(status_code=502, detail="Eventory inventory response has unsupported format")
            leaf_total = _count_inventory_leaf_nodes(payload)
            if on_progress:
                try:
                    on_progress(0, max(leaf_total, 1), "Fetching Eventory rental details")
                except Exception:
                    pass
            return _flatten_inventory_nodes(api_url, headers, payload, on_progress=on_progress, progress_total=max(leaf_total, 1))
    except HTTPError as exc:
        if int(getattr(exc, "code", 0) or 0) == 404:
            return _fetch_eventory_products_legacy(api_url, headers)
        raise HTTPException(status_code=502, detail=f"Eventory inventory request failed ({exc.code})") from exc
    except URLError as exc:
        raise HTTPException(status_code=502, detail=f"Eventory inventory request failed: {exc.reason if hasattr(exc, 'reason') else str(exc)}") from exc


def _url_origin(url: str) -> tuple[str, str, int] | None:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    try:
        port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None
    return (parsed.scheme, parsed.hostname.lower(), port)


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "redirect blocked", headers, fp)


def _is_same_origin_url(url: str, expected_origin: tuple[str, str, int]) -> bool:
    origin = _url_origin(url)
    return origin is not None and origin == expected_origin


def _is_public_http_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port is not None and port <= 0:
        return False
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    try:
        infos = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return False
    addresses = {info[4][0] for info in infos if info and len(info) > 4 and info[4]}
    if not addresses:
        return False
    try:
        return not any(_is_blocked_ip(ipaddress.ip_address(addr)) for addr in addresses)
    except ValueError:
        return False


def _response_peer_ip(response: object) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    seen: set[int] = set()
    stack: list[object] = [response]
    while stack:
        current = stack.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))

        sock = getattr(current, "_sock", None)
        if sock is not None:
            try:
                peer = sock.getpeername()
            except OSError:
                peer = None
            if isinstance(peer, tuple) and peer:
                try:
                    return ipaddress.ip_address(peer[0])
                except ValueError:
                    # peer address was not a parseable IP literal; ignore
                    pass

        for attr in ("fp", "raw"):
            nested = getattr(current, attr, None)
            if nested is not None:
                stack.append(nested)
    return None


def _ensure_public_response_peer(response: object, label: str) -> None:
    peer_ip = _response_peer_ip(response)
    if peer_ip is None:
        raise HTTPException(status_code=502, detail=f"{label} peer address could not be verified")
    if _is_disallowed_outbound_ip(peer_ip):
        raise HTTPException(status_code=502, detail=f"{label} connected to a non-public IP address")


def _fetch_eventory_token(api_url: str, token_endpoint: str, username: str, password: str) -> str:
    base_origin = _url_origin(api_url)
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
        if not _is_same_origin_url(candidate, base_origin):
            continue
        if not _is_public_http_url(candidate):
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
            with _open_outbound_integration_request(req, timeout=10) as resp:
                _ensure_public_response_peer(resp, "Token endpoint")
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
                _ensure_public_response_peer(exc, "Token endpoint")
            except HTTPException:
                exc.close()
                raise
            last_error = exc
            exc.close()
            continue
        except HTTPException:
            raise
        except URLError as exc:
            if _is_disallowed_outbound_peer_error(exc):
                raise HTTPException(status_code=502, detail="Token endpoint connected to a non-public IP address") from exc
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            continue

    raise HTTPException(status_code=502, detail=f"Eventory token request failed: {last_error}")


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
        description, daily_rate, detail_available_qty, detail_packlists = _fetch_eventory_rental_detail(api_url, headers, external_id)
        item_available_qty = _parse_available_quantity(item)
        output.append(
            {
                "id": external_id,
                "name": name,
                "description": description,
                "category": category_path or None,
                "price": daily_rate,
                "quantity_available": max(detail_available_qty, item_available_qty),
                "packlists": detail_packlists,
            }
        )
        state["processed"] = max(0, int(state.get("processed") or 0)) + 1
        if on_progress and progress_total > 0:
            try:
                current = max(0, int(state.get("processed") or 0))
                on_progress(current, progress_total, f"Fetching Eventory rental details ({current}/{progress_total})")
            except Exception:
                pass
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


def _fetch_eventory_rental_detail(api_url: str, headers: dict[str, str], rental_id: str) -> tuple[str | None, float, int, list[dict[str, object]]]:
    detail_url = urljoin(api_url.rstrip("/") + "/", f"rentals/{rental_id}")
    req = Request(detail_url, headers=headers, method="GET")
    try:
        with _open_outbound_integration_request(req, timeout=10) as resp:
            if int(getattr(resp, "status", 0) or 0) != 200:
                return None, 0.0, 0, []
            data = json.loads(resp.read().decode("utf-8") or "{}")
            if not isinstance(data, dict):
                return None, 0.0, 0, []
            rental = _resolve_eventory_rental_payload(data)
            resolved_daily_rate = _parse_daily_rate(rental)
            if resolved_daily_rate <= 0:
                resolved_daily_rate = _parse_daily_rate(data)

            resolved_available_qty = _parse_available_quantity(rental)
            if resolved_available_qty <= 0:
                resolved_available_qty = _parse_available_quantity(data)
            resolved_packlists = _parse_eventory_packlists(data)
            return (
                str(rental.get("description") or "").strip() or None,
                resolved_daily_rate,
                resolved_available_qty,
                resolved_packlists,
            )
    except Exception:
        return None, 0.0, 0, []


def _fetch_eventory_products_legacy(api_url: str, headers: dict[str, str]) -> list[dict[str, object]]:
    endpoints = ["api/v1/products", "api/products", "products"]
    last_error: Exception | None = None
    for endpoint in endpoints:
        target = urljoin(api_url.rstrip("/") + "/", endpoint)
        req = Request(target, headers=headers, method="GET")
        try:
            with _open_outbound_integration_request(req, timeout=15) as response:
                if int(getattr(response, "status", 0) or 0) != 200:
                    raise ValueError(f"status {getattr(response, 'status', 0)}")
                body = json.loads(response.read().decode("utf-8") or "[]")
                return _parse_legacy_products_response(body)
        except Exception as exc:
            last_error = exc
            continue

    raise HTTPException(status_code=502, detail=f"Failed to fetch Eventory products from all known endpoints: {last_error}")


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


def _resolve_eventory_rental_payload(data: dict[str, object]) -> dict[str, object]:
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


def _parse_eventory_packlists(detail_payload: dict[str, object]) -> list[dict[str, object]]:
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


def _apply_margin_price(rental_price: float, margin_percent: float) -> float:
    return round(rental_price * (1 + (margin_percent / 100.0)), 2)


def _merge_sync_metadata(current: dict[str, object], previous: dict[str, object] | None) -> dict[str, object]:
    if not isinstance(previous, dict):
        return current

    merged = dict(current)
    merged["last_sync_at"] = str(previous.get("last_sync_at") or "").strip() or None
    merged["last_sync_imported"] = max(0, int(previous.get("last_sync_imported") or 0))
    merged["last_sync_updated"] = max(0, int(previous.get("last_sync_updated") or 0))
    merged["last_sync_skipped"] = max(0, int(previous.get("last_sync_skipped") or 0))
    merged["last_sync_total"] = max(0, int(previous.get("last_sync_total") or 0))
    merged["sync_running"] = bool(previous.get("sync_running") or False)
    merged["sync_started_at"] = str(previous.get("sync_started_at") or "").strip() or None
    merged["sync_finished_at"] = str(previous.get("sync_finished_at") or "").strip() or None
    merged["sync_progress_current"] = max(0, int(previous.get("sync_progress_current") or 0))
    merged["sync_progress_total"] = max(0, int(previous.get("sync_progress_total") or 0))
    merged["sync_progress_percent"] = max(0, min(100, int(previous.get("sync_progress_percent") or 0)))
    merged["sync_message"] = str(previous.get("sync_message") or "").strip() or None
    return merged


def _update_eventory_instance_fields(db: Session, instance_id: str, updates: dict[str, object]) -> None:
    """Merge ``updates`` into one Eventory instance of the stored integrations.

    Works on the raw stored JSON so every other integration (Stockwire partners,
    Stagewire, LLM, ...) and any server-managed fields are left untouched.
    """
    setting = _get_or_create_setting(db, INTEGRATIONS_KEY, DEFAULT_INTEGRATIONS)
    try:
        data = json.loads(setting.value_json or "{}")
    except (TypeError, ValueError):
        return
    instances = data.get("eventory_instances") if isinstance(data, dict) else None
    if not isinstance(instances, list):
        return
    target = str(instance_id or "").strip()
    for item in instances:
        if isinstance(item, dict) and str(item.get("id") or "").strip() == target:
            item.update(updates)
            setting.value_json = json.dumps(data)
            db.commit()
            return


def _record_eventory_sync_status(
    db: Session,
    instance_id: str,
    imported: int,
    updated: int,
    skipped: int,
    total: int,
) -> None:
    _update_eventory_instance_fields(
        db,
        instance_id,
        {
            "last_sync_at": datetime.utcnow().isoformat() + "Z",
            "last_sync_imported": max(0, int(imported or 0)),
            "last_sync_updated": max(0, int(updated or 0)),
            "last_sync_skipped": max(0, int(skipped or 0)),
            "last_sync_total": max(0, int(total or 0)),
        },
    )


def _set_eventory_sync_runtime_status(
    db: Session,
    instance_id: str,
    updates: dict[str, object],
) -> None:
    _update_eventory_instance_fields(db, instance_id, dict(updates))