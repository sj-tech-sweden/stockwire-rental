"""App version and currency (FX) rates."""

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, build_opener

import redis
from fastapi import APIRouter, Depends, HTTPException
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.app_version import app_version
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.finance.conversion import convert_waiting
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.models import AppSetting
from app.domain.settings.schemas import (
    AppVersionRead,
)

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])

GITHUB_RELEASES_API_URL = "https://api.github.com/repos/sj-tech-sweden/stockwire-rental/releases/latest"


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
        pass  # fall through to the other version sources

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


def _is_up_to_date(running: str, latest: str) -> bool:
    """Whether the latest release is what runs, or older: a release candidate or a build of main can be newer."""
    try:
        return Version(running) >= Version(latest)
    except InvalidVersion:
        return running == latest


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
    backend_version = app_version()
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
        # Not the image tag, which can be a name such as "latest".
        result.up_to_date = _is_up_to_date(backend_version, latest_tag) if latest_tag else None
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        # Network errors or unexpected responses — return without update info
        pass

    return result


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
    convert_waiting(db)
    emit_realtime_event("settings.updated", {"entity": "fx_rates", "action": "update", "id": None})
    return FxRatesRead(**data)
