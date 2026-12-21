import base64
import json
import re
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.settings.models import AppSetting
from app.domain.settings.outbound import _open_outbound_integration_request, _validate_outbound_integration_url
from app.domain.settings.store import COMPANY_PROFILE_KEY, INTEGRATIONS_KEY

INVITE_PREFIX = "swp1."


def url_host(raw_url: object) -> str:
    try:
        return (urlparse(str(raw_url or "").strip()).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def validate_partner_url(raw_url: str, *, resolve: bool = True) -> str:
    """Validate an instance URL (public host, https unless insecure hosts are allowed)."""
    try:
        url = raw_url.strip().rstrip("/")
        parsed = urlparse(url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Instance URL is invalid") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=422, detail="Instance URL must be an absolute http(s) URL")
    if parsed.query or parsed.fragment:
        raise HTTPException(status_code=422, detail="Instance URL must not contain a query or fragment")
    if parsed.scheme != "https" and not settings.allow_insecure_integration_hosts:
        raise HTTPException(status_code=422, detail="Instance URL must use HTTPS")
    if resolve:
        _validate_outbound_integration_url(url, allow_custom_public_host=True)
    return url


def partner_api_base(api_url: str) -> str:
    """Return the ``.../api/v1`` base for a configured partner URL."""
    url = api_url.strip().rstrip("/")
    return url if urlparse(url).path.rstrip("/").endswith("/api/v1") else f"{url}/api/v1"


def encode_invite(api_url: str, token: str, name: str) -> str:
    raw = json.dumps({"v": 1, "u": api_url, "t": token, "n": name}, separators=(",", ":"))
    return INVITE_PREFIX + base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def decode_invite(code: str) -> dict[str, str]:
    code = code.strip()
    if not code.startswith(INVITE_PREFIX):
        raise HTTPException(status_code=422, detail="Invalid invite code")
    payload = code[len(INVITE_PREFIX):]
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail="Invalid invite code") from exc
    if not isinstance(data, dict) or data.get("v") != 1 or not data.get("u") or not data.get("t"):
        raise HTTPException(status_code=422, detail="Invalid invite code")
    return {"url": str(data["u"]), "token": str(data["t"]), "name": str(data.get("n") or "")}


def own_instance_name(db: Session, fallback_url: str) -> str:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == COMPANY_PROFILE_KEY))
    try:
        name = str((json.loads(setting.value_json) if setting else {}).get("company_name") or "").strip()
    except (TypeError, ValueError, AttributeError):
        name = ""
    return name or url_host(fallback_url) or "Stockwire"


def load_integrations(db: Session) -> tuple[AppSetting, dict]:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == INTEGRATIONS_KEY))
    if setting is None:
        setting = AppSetting(key=INTEGRATIONS_KEY, value_json="{}")
        db.add(setting)
        db.flush()
    try:
        data = json.loads(setting.value_json or "{}")
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("stockwire_instances"), list):
        data["stockwire_instances"] = []
    return setting, data


def upsert_partner_instance(db: Session, entry: dict) -> dict:
    """Insert or update (matched by URL host) a stockwire partner instance; commit is the caller's job."""
    setting, data = load_integrations(db)
    instances = [item for item in data["stockwire_instances"] if isinstance(item, dict)]
    host = url_host(entry.get("api_url"))
    existing = next((item for item in instances if host and url_host(item.get("api_url")) == host), None)
    if existing is not None:
        entry = {**existing, **entry, "id": existing.get("id"), "product_mappings": existing.get("product_mappings", [])}
        instances = [entry if item is existing else item for item in instances]
    else:
        used = {str(item.get("id") or "") for item in instances}
        base = "partner-" + (re.sub(r"[^a-z0-9]+", "-", str(entry["name"]).casefold()).strip("-") or "instance")
        candidate, suffix = base[:60], 2
        while candidate in used:
            candidate = f"{base[:55]}-{suffix}"
            suffix += 1
        entry = {**entry, "id": candidate, "product_mappings": []}
        instances.append(entry)
    data["stockwire_instances"] = instances
    setting.value_json = json.dumps(data)
    return entry


class PartnerRequestError(HTTPException):
    """A failed call to a partner; ``upstream_status`` is the partner's HTTP status, if any."""

    def __init__(self, detail: str, upstream_status: int | None = None):
        super().__init__(status_code=502, detail=detail)
        self.upstream_status = upstream_status


def link_status_for_error(exc: PartnerRequestError) -> str:
    return "key_rejected" if exc.upstream_status in (401, 403) else "unreachable"


def record_link_health(db: Session, instance_id: str, status: str, message: str | None = None) -> bool:
    """Persist the last known link health on the partner config. Returns True if the status changed.

    Does not commit; the caller owns the transaction.
    """
    setting, data = load_integrations(db)
    for item in data["stockwire_instances"]:
        if not isinstance(item, dict) or str(item.get("id")) != instance_id:
            continue
        now = datetime.now(UTC).isoformat()
        changed = item.get("link_status") != status
        item["link_status"] = status
        item["link_checked_at"] = now
        item["link_message"] = (message or "")[:300] or None
        if status == "connected":
            item["link_last_ok_at"] = now
        setting.value_json = json.dumps(data)
        return changed
    return False


def partner_json_request(method: str, url: str, api_key: str, body: dict | None = None) -> object:
    headers = {"Accept": "application/json"}
    if api_key:
        headers.update({"X-API-Key": api_key, "Authorization": f"Bearer {api_key}"})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with _open_outbound_integration_request(request, timeout=30, allow_custom_public_host=True) as response:
            return json.loads(response.read(8 * 1024 * 1024).decode("utf-8") or "null")
    except HTTPError as exc:
        detail = f"Partner returned HTTP {exc.code}"
        try:
            body = json.loads(exc.read(4096).decode("utf-8", errors="replace"))
            if isinstance(body, dict) and isinstance(body.get("detail"), str):
                detail = f"{detail}: {body['detail']}"
        except (OSError, ValueError, AttributeError):
            # The status code alone is still useful if the error body is missing or not JSON.
            pass
        raise PartnerRequestError(detail, exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise PartnerRequestError("Partner could not be reached") from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise PartnerRequestError("Partner returned an invalid response") from exc
