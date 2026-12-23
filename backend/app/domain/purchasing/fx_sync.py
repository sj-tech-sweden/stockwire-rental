"""Automatic FX rate synchronisation.

Keeps the ``fx_rates`` app setting current by periodically fetching from a free
provider (frankfurter.app) and writing the result back. The provider returns
rates as "amount of CUR per 1 base"; the app's convention is the inverse
("value of 1 CUR in base"), so fetched rates are inverted before storing.

The shared integration scheduler (``integrations/auto_sync``) runs the daily refresh;
a manual refresh is also exposed via the settings API.
"""

import json
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domain.integrations import sync_log
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.accessors import get_company_profile_currency
from app.domain.settings.models import AppSetting

logger = logging.getLogger(__name__)

FX_RATES_KEY = "fx_rates"
FX_PROVIDER_URL = "https://api.frankfurter.dev/v1/latest"
FX_SYNC_INTERVAL_SECONDS = 24 * 60 * 60  # daily
FX_AUTO_SYNC_DEFAULT = True

def fetch_fx_rates(base: str = "EUR") -> dict[str, Any] | None:
    """Fetch latest rates for ``base`` and convert to the app's convention.

    Returns ``{"base": base, "rates": {CUR: base_per_1_cur}}`` or ``None`` on
    failure.
    """
    base = (base or "EUR").strip().upper()
    try:
        resp = httpx.get(
            FX_PROVIDER_URL,
            params={"from": base},
            timeout=10.0,
            follow_redirects=True,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # network/provider errors must not crash the scheduler
        logger.warning(f"FX fetch failed: {exc}")
        return None
    frank = (payload or {}).get("rates") or {}
    if not frank:
        return None
    rates: dict[str, float] = {}
    for cur, val in frank.items():
        try:
            v = float(val)
        except (TypeError, ValueError):
            continue
        if v == 0:
            continue
        # Provider gives CUR per 1 base; invert to base per 1 CUR.
        rates[cur.upper()] = round(1.0 / v, 6)
    return {"base": base, "rates": rates}


def _convert_waiting(db: Any) -> None:
    from app.domain.finance.conversion import convert_waiting

    convert_waiting(db)


def refresh_fx_rates(db: Any | None = None) -> dict[str, Any] | None:
    """Fetch fresh rates and persist them, preserving any manually-added
    currencies the provider does not cover. Returns the stored data or None.
    """
    own_session = False
    if db is None:
        db = SessionLocal()
        own_session = True
    try:
        existing = db.scalar(select(AppSetting).where(AppSetting.key == FX_RATES_KEY))
        # The FX base is the company's reporting currency, not a hard-coded
        # EUR. This keeps converted PO totals in the user's own currency.
        company_currency = "SEK"
        try:
            company_currency = (get_company_profile_currency(db) or "SEK").strip().upper() or "SEK"
        except Exception:
            # Fall back to the default reporting currency if the profile lookup fails.
            pass
        base = company_currency

        fetched = fetch_fx_rates(base)
        if not fetched:
            sync_log.record_run("fx", "rates", ok=False, error="Could not fetch FX rates from the provider")
            return None

        # Keep manually-entered currencies the provider doesn't return, but
        # only when the base did not change (rates are relative to the base).
        if existing and existing.value_json:
            try:
                prev = json.loads(existing.value_json) or {}
                if str(prev.get("base", "")).upper() == base:
                    for k, v in (prev.get("rates") or {}).items():
                        k = str(k).upper()
                        if k not in fetched["rates"]:
                            try:
                                fetched["rates"][k] = float(v)
                            except (TypeError, ValueError):
                                # Skip manual currency entries whose stored value is not numeric.
                                pass
            except Exception:
                # Ignore corrupt/unparseable persisted rates; refresh from scratch.
                pass

        data = {"base": base, "rates": fetched["rates"]}
        if existing is None:
            existing = AppSetting(key=FX_RATES_KEY, value_json="{}")
            db.add(existing)
        existing.value_json = json.dumps(data)
        # The same rates as yesterday (a weekend) are still a refresh.
        existing.updated_at = datetime.now(UTC)
        db.commit()
        _convert_waiting(db)
        emit_realtime_event("settings.updated", {"entity": "fx_rates", "action": "update", "id": None})
        logger.info(f"FX rates refreshed (base {base}, {len(data['rates'])} currencies)")
        sync_log.record_run("fx", "rates", ok=True, external_id=base, payload={"currencies": len(data["rates"])})
        return data
    finally:
        if own_session:
            db.close()


def fx_refresh_due(db: Any, now: datetime | None = None) -> bool:
    """True when the rates have not been written for a day (or never). A manual edit counts as
    a write, so a rate someone just set is not replaced at once."""
    now = now or datetime.now(UTC)
    setting = db.scalar(select(AppSetting).where(AppSetting.key == FX_RATES_KEY))
    if setting is None or setting.updated_at is None:
        return True
    written = setting.updated_at if setting.updated_at.tzinfo else setting.updated_at.replace(tzinfo=UTC)
    return now - written >= timedelta(seconds=FX_SYNC_INTERVAL_SECONDS)


def run_fx_refresh_if_due() -> None:
    """Scheduler job: refresh the rates when a day has passed, unless FX_AUTO_SYNC=false.

    Raises when the provider could not be reached, so the job runner backs off instead of
    asking it again every minute.
    """
    from app.db import session as db_session_module

    automatic = os.getenv("FX_AUTO_SYNC", "true").lower() != "false"
    db = db_session_module.SessionLocal()  # looked up at call time so it can be rebound
    try:
        if not automatic or not fx_refresh_due(db):
            _convert_waiting(db)
            return
        # Amounts are converted once, so not with the old rates just before the new ones arrive.
        if refresh_fx_rates(db) is None:
            raise RuntimeError("Could not fetch FX rates from the provider")
    finally:
        db.close()
