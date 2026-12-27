"""Stored settings: keys, defaults, and parsing and normalizing what is stored."""

import json
import re
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.settings.models import AppSetting
from app.domain.settings.outbound import _validate_url_port
from app.domain.settings.schemas import (
    DEFAULT_BRAND_LINKS,
    DEFAULT_BRAND_MANUFACTURER_MAP,
    DEFAULT_BRAND_OPTIONS,
    DEFAULT_CATEGORY_PREFILL_PATHS,
    DEFAULT_LOCATION_TYPES,
    DEFAULT_MANUFACTURER_LINKS,
    DEFAULT_MANUFACTURER_OPTIONS,
    EventoryInstanceConfig,
    IntegrationPluginConfig,
    LabelTemplateRead,
)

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


def _normalize_eventory_instance(config: EventoryInstanceConfig) -> dict[str, object]:
    base = _normalize_plugin_config(config)
    identifier = _normalize_instance_identifier(config.id) or "eventory-main"
    name = str(config.name or "").strip() or identifier
    return {
        "id": identifier,
        "name": name,
        **base,
    }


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
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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


def same_server(first: str, second: str) -> bool:
    """Whether two addresses are the same server, so that a key for one may be sent to the other."""

    def server(url: str) -> tuple:
        parsed = urlparse(url.strip())
        try:
            port = parsed.port
        except ValueError:
            return ()
        return parsed.scheme, parsed.hostname, port or {"http": 80, "https": 443}.get(parsed.scheme)

    return bool(server(first)) and server(first) == server(second)


def _normalize_instance_identifier(raw_value: object) -> str:
    value = str(raw_value or "").strip().lower()
    if not value:
        return ""
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = value.strip("-")
    return value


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
