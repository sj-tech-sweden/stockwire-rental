"""Connection tests for Stockwire partner servers and Stagewire instances."""

import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.settings.outbound import _is_disallowed_outbound_ip
from app.domain.settings.schemas import (
    IntegrationConnectionTestRead,
    IntegrationConnectionTestRequest,
)
from app.domain.settings.store import (
    DEFAULT_INTEGRATIONS,
    INTEGRATIONS_KEY,
    _get_or_create_setting,
    _normalize_instance_identifier,
    _parse_integrations,
)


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
