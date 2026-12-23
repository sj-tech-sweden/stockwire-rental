"""Eventory product sync: run it, and keep each instance's sync status in the integrations setting.

Moved here from the settings router without changing what it does. The settings storage helpers
(``_get_or_create_setting``, ``_parse_integrations``, the defaults) still live in the router and
are reached through it at call time.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.clock import utcnow
from app.domain.backups.stale_work import begin_work
from app.domain.customers.models import Company
from app.domain.integrations.eventory.client import apply_margin_price, fetch_products
from app.domain.integrations.links import ExternalLinkConflict, linked_to, remember_link
from app.domain.inventory.models import Product, ProductSupplier
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.schemas import EventorySyncRead

logger = logging.getLogger(__name__)

# One Eventory sync per instance at a time, per process.
EVENTORY_SYNC_LOCK = threading.Lock()
EVENTORY_SYNC_RUNNING: set[str] = set()


def _settings():
    from app.domain.settings import store

    return store


def _outbound():
    from app.domain.settings import outbound

    return outbound


def _session_local():
    from app.db import session

    return session.SessionLocal


def claim_sync(db: Session, instance_id: str, *, respect_stored_flag: bool = False) -> bool:
    """Mark the instance as syncing, or return False when a sync of it already runs.

    On True the caller must start ``run_sync_in_background``, which releases the claim.

    The in-process set stops a second sync in this worker. With ``respect_stored_flag``
    (the scheduler) the stored "running" flag is checked and set under a row lock too, so
    two workers that find the instance due at the same moment do not both start it. A manual
    start does not look at the stored flag: after a crash it can still be set, and the
    person pressing Sync should not be refused for it.
    """
    with EVENTORY_SYNC_LOCK:
        if instance_id in EVENTORY_SYNC_RUNNING:
            return False
        EVENTORY_SYNC_RUNNING.add(instance_id)
    try:
        claimed = _claim_in_settings(db, instance_id, respect_stored_flag)
    except Exception:
        # The background run never started, so nothing else would release the instance.
        with EVENTORY_SYNC_LOCK:
            EVENTORY_SYNC_RUNNING.discard(instance_id)
        raise
    if not claimed:
        with EVENTORY_SYNC_LOCK:
            EVENTORY_SYNC_RUNNING.discard(instance_id)
    return claimed


def _claim_in_settings(db: Session, instance_id: str, respect_stored_flag: bool) -> bool:
    setting = _settings()._get_or_create_setting(db, _settings().INTEGRATIONS_KEY, _settings().DEFAULT_INTEGRATIONS)
    db.refresh(setting, with_for_update=True)
    try:
        data = json.loads(setting.value_json or "{}")
    except (TypeError, ValueError):
        data = None
    instances = data.get("eventory_instances") if isinstance(data, dict) else None
    target = str(instance_id or "").strip()
    for item in instances if isinstance(instances, list) else []:
        if not isinstance(item, dict) or str(item.get("id") or "").strip() != target:
            continue
        if respect_stored_flag and item.get("sync_running"):
            started = _parse_time(item.get("sync_started_at"))
            if started is None or datetime.now(UTC) - started < STALE_RUNNING_AFTER:
                db.rollback()
                return False
        item.update(
            {
                "sync_running": True,
                "sync_started_at": utcnow().isoformat() + "Z",
                "sync_finished_at": None,
                "sync_progress_current": 0,
                "sync_progress_total": 0,
                "sync_progress_percent": 0,
                "sync_message": "Sync started",
            }
        )
        setting.value_json = json.dumps(data)
        db.commit()
        return True
    db.rollback()
    return True  # not stored (yet): nothing to guard, the run itself reports an unknown instance


# A sync that has shown "running" longer than this is taken as dead (a crashed worker).
STALE_RUNNING_AFTER = timedelta(hours=2)


def _parse_time(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def is_due(instance: dict[str, object], now: datetime) -> bool:
    """True when the instance has automatic sync on and its interval has passed since the
    last attempt. A failed attempt counts, so a broken instance is retried at the next
    interval and not every minute."""
    if not instance.get("enabled") or not str(instance.get("api_url") or "").strip():
        return False
    interval = int(instance.get("sync_interval_minutes") or 0)
    if interval <= 0:
        return False
    started = _parse_time(instance.get("sync_started_at"))
    if instance.get("sync_running"):
        # Another worker or a manual sync is running it, unless it died.
        return started is not None and now - started >= STALE_RUNNING_AFTER
    last_attempt = max(
        (t for t in (_parse_time(instance.get("sync_finished_at")), _parse_time(instance.get("last_sync_at"))) if t),
        default=None,
    )
    return last_attempt is None or now - last_attempt >= timedelta(minutes=interval)


def due_instance_ids(db: Session, now: datetime | None = None) -> list[str]:
    """Ids of the Eventory instances whose automatic sync is due."""
    now = now or datetime.now(UTC)
    setting = _settings()._get_or_create_setting(db, _settings().INTEGRATIONS_KEY, _settings().DEFAULT_INTEGRATIONS)
    try:
        data = json.loads(setting.value_json or "{}")
    except (TypeError, ValueError):
        return []
    instances = data.get("eventory_instances") if isinstance(data, dict) else None
    if not isinstance(instances, list):
        return []
    return [
        str(item.get("id") or "").strip()
        for item in instances
        if isinstance(item, dict) and str(item.get("id") or "").strip() and is_due(item, now)
    ]


def _log_run(db: Session, instance_id: str, error: str | None, message: str | None = None) -> None:
    """One row in the shared sync log for a finished run. Never raises."""
    from app.domain.integrations import sync_log

    try:
        sync_log.record(
            db,
            "eventory",
            direction="inbound",
            entity_type="product",
            operation="sync",
            status=sync_log.FAILED if error else sync_log.SUCCESS,
            external_id=instance_id,
            error_message=error[:500] if error else None,
            payload=message,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not log the Eventory sync of %s", instance_id)


def run_sync_in_background(instance_id: str) -> None:
    # A new thread doesn't know that it must stop when a backup is restored meanwhile.
    begin_work()
    db = _session_local()()
    try:
        result = run_sync(db, instance_id)
        _log_run(db, instance_id, None, result.message)
    except Exception as exc:
        # A failed commit leaves the session unusable until it is rolled back, and the status
        # write must not hide the real error or leave the instance shown as running.
        db.rollback()
        try:
            set_runtime_status(
                db,
                instance_id,
                {
                    "sync_running": False,
                    "sync_finished_at": utcnow().isoformat() + "Z",
                    "sync_message": f"Sync failed: {exc!s}",
                },
            )
            emit_realtime_event(
                "settings.updated",
                {
                    "entity": "integration",
                    "action": "eventory_sync_status",
                    "instance_id": instance_id,
                    "running": False,
                },
            )
        except Exception:
            logger.exception("Could not record the failed Eventory sync for %s", instance_id)
        _log_run(db, instance_id, str(getattr(exc, "detail", None) or exc))
    finally:
        with EVENTORY_SYNC_LOCK:
            EVENTORY_SYNC_RUNNING.discard(instance_id)
        db.close()


def run_sync(db: Session, instance_id: str) -> EventorySyncRead:
    config = get_instance_config(db, instance_id)
    # The instance may have been reached by its name; status writes and product references
    # are keyed by its stored id.
    instance_id = str(config.get("id") or "").strip() or instance_id

    set_runtime_status(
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
        set_runtime_status(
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

    products = fetch_products(config, on_progress=on_fetch_progress)

    imported = 0
    updated = 0
    skipped = 0
    detail_failed = 0
    processed = 0
    total = len(products)
    now = utcnow()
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

    set_runtime_status(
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
                set_runtime_status(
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
        detail_unknown = bool(item.get("detail_failed"))
        if detail_unknown:
            detail_failed += 1
        rental_price = max(0.0, float(item.get("price") or 0.0))
        eventory_available_qty = max(0, int(item.get("quantity_available") or 0))
        packlists = item.get("packlists") if isinstance(item.get("packlists"), list) else []
        sku = f"EVT-{instance_id.upper()}-{external_id}"[:64]

        existing = db.scalar(select(Product).where(linked_to(Product, "product", "eventory", external_id, instance_id)))
        if existing is None:
            existing = db.scalar(select(Product).where(Product.sku == sku))

        target_daily_rate = apply_margin_price(rental_price, margin) if margin > 0 else rental_price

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
                created_at=now,
            )
            db.add(row)
            db.flush()
            remember_link(db, "product", row, "eventory", str(external_id), instance_id)
            ps_link = ProductSupplier(
                product_id=row.id,
                supplier_id=supplier_company.id,
                is_primary=True,
            )
            db.add(ps_link)
            imported += 1
        else:
            try:
                remember_link(db, "product", existing, "eventory", str(external_id), instance_id)
            except ExternalLinkConflict:
                # Adopted by SKU, but this rental is already linked to another product.
                logger.warning("Eventory rental %s:%s is linked to another product; skipping %s", instance_id, external_id, existing.sku)
                skipped += 1
                continue
            existing.name = name
            existing.category = category
            existing.product_type = "rental"
            existing.is_rental_product = True
            existing.supplier_name = supplier_name
            if not detail_unknown:
                # A rental whose details could not be read keeps its last known price,
                # availability and packlists until the next sync.
                existing.rental_price = rental_price
                existing.eventory_available_qty = eventory_available_qty
                existing.eventory_packlists_json = json.dumps(packlists, ensure_ascii=True)
                if margin > 0:
                    existing.daily_rate = target_daily_rate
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
            set_runtime_status(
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
    record_sync_status(
        db,
        instance_id,
        imported=imported,
        updated=updated,
        skipped=skipped,
        total=total,
    )
    message = f"Sync complete: {imported} imported, {updated} updated, {skipped} skipped"
    if detail_failed:
        message += f"; {detail_failed} rental details could not be read and were left unchanged"
    set_runtime_status(
        db,
        instance_id,
        {
            "sync_running": False,
            "sync_finished_at": utcnow().isoformat() + "Z",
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


def get_instance_config(db: Session, instance_id: str) -> dict[str, object]:
    key = str(instance_id or "").strip()
    key_normalized = _settings()._normalize_instance_identifier(key)
    if not key:
        raise HTTPException(status_code=400, detail="Instance ID is required")

    setting = _settings()._get_or_create_setting(db, _settings().INTEGRATIONS_KEY, _settings().DEFAULT_INTEGRATIONS)
    parsed = _settings()._parse_integrations(setting.value_json)
    instances = parsed.get("eventory_instances") if isinstance(parsed, dict) else []
    if not isinstance(instances, list):
        instances = []

    for item in instances:
        item_id = str(item.get("id") or "").strip()
        item_id_normalized = _settings()._normalize_instance_identifier(item_id)
        item_name_normalized = _settings()._normalize_instance_identifier(item.get("name"))
        if key not in {item_id, item_id_normalized, item_name_normalized} and key_normalized not in {
            item_id,
            item_id_normalized,
            item_name_normalized,
        }:
            continue

        cfg = dict(item)
        if not bool(cfg.get("enabled")):
            raise HTTPException(status_code=409, detail="Eventory instance is disabled")

        _outbound()._validate_integration_url(str(cfg.get("api_url") or ""), "API URL")
        token_endpoint = str(cfg.get("token_endpoint") or "").strip()
        if token_endpoint:
            _outbound()._validate_integration_url(token_endpoint, "Token endpoint")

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
        if interval not in _settings().ALLOWED_SYNC_INTERVALS:
            raise HTTPException(status_code=400, detail="Invalid sync interval")

        return cfg

    raise HTTPException(status_code=404, detail=f"Unknown Eventory instance: {key}")


def update_instance_fields(db: Session, instance_id: str, updates: dict[str, object]) -> None:
    """Merge ``updates`` into one Eventory instance of the stored integrations.

    Works on the raw stored JSON so every other integration (Stockwire partners,
    Stagewire, LLM, ...) and any server-managed fields are left untouched.
    """
    setting = _settings()._get_or_create_setting(db, _settings().INTEGRATIONS_KEY, _settings().DEFAULT_INTEGRATIONS)
    # Re-read the row under a lock: a settings save since this session loaded it would
    # otherwise be overwritten by the stale copy.
    db.refresh(setting, with_for_update=True)
    target = str(instance_id or "").strip()
    try:
        data = json.loads(setting.value_json or "{}")
    except (TypeError, ValueError):
        data = None
    instances = data.get("eventory_instances") if isinstance(data, dict) else None
    if isinstance(instances, list):
        for item in instances:
            if isinstance(item, dict) and str(item.get("id") or "").strip() == target:
                item.update(updates)
                setting.value_json = json.dumps(data)
                db.commit()
                return
    db.rollback()  # nothing to write: release the row lock


def record_sync_status(
    db: Session,
    instance_id: str,
    imported: int,
    updated: int,
    skipped: int,
    total: int,
) -> None:
    update_instance_fields(
        db,
        instance_id,
        {
            "last_sync_at": utcnow().isoformat() + "Z",
            "last_sync_imported": max(0, int(imported or 0)),
            "last_sync_updated": max(0, int(updated or 0)),
            "last_sync_skipped": max(0, int(skipped or 0)),
            "last_sync_total": max(0, int(total or 0)),
        },
    )


def set_runtime_status(
    db: Session,
    instance_id: str,
    updates: dict[str, object],
) -> None:
    update_instance_fields(db, instance_id, dict(updates))
