"""Sync a partner instance's catalog into the local rental catalog.

Mirrors the Eventory sync: the partner's products become local *rental* products
(``external_source="stockwire"``) that can be added to jobs, and a subrental
request later hands them to the partner. Partner products that are already linked
to a local product (via product mappings) are skipped, since those are served
through the shortage flow instead.
"""

import json
import logging
import threading
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import session as db_session_module
from app.domain.customers.models import Company
from app.domain.inventory.models import Product, ProductSupplier
from app.domain.partners.service import (
    PartnerRequestError,
    link_status_for_error,
    load_integrations,
    record_link_health,
    partner_api_base,
    partner_json_request,
    validate_partner_url,
)
from app.domain.realtime.events import emit_realtime_event

EXTERNAL_SOURCE = "stockwire"
STALE_SYNC_AFTER = timedelta(minutes=30)

logger = logging.getLogger(__name__)

CATALOG_SYNC_RUNNING: set[str] = set()
CATALOG_SYNC_LOCK = threading.Lock()


def external_reference(instance_id: str, remote_sku: str) -> str:
    return f"{instance_id}:{remote_sku}"


def local_sku(instance_id: str, remote_sku: str) -> str:
    return f"SWP-{instance_id.upper()}-{remote_sku}"[:64]


def remote_sku_of(product: Product, instance_id: str) -> str | None:
    """The partner SKU a synced rental product stands for, if it belongs to this partner."""
    prefix = f"{instance_id}:"
    if product.external_source != EXTERNAL_SOURCE or not (product.external_reference or "").startswith(prefix):
        return None
    return product.external_reference[len(prefix):] or None


def set_instance_fields(db: Session, instance_id: str, updates: dict[str, object]) -> None:
    setting, data = load_integrations(db)
    for item in data["stockwire_instances"]:
        if isinstance(item, dict) and str(item.get("id")) == instance_id:
            item.update(updates)
            setting.value_json = json.dumps(data)
            db.commit()
            return


def _now() -> str:
    return datetime.now(UTC).isoformat()


def claim_catalog_sync(db: Session, instance_id: str, *, respect_stored_flag: bool = False) -> bool:
    """Mark a catalog sync as running. Returns False if one is already running for this partner.

    The in-process set stops a second sync in this worker. With ``respect_stored_flag`` (the
    scheduler) the stored "running" flag is checked and set under a row lock as well, so two
    workers that find the partner due at the same moment do not both sync it. A manual start
    ignores the stored flag, which a crash can leave set.
    """
    with CATALOG_SYNC_LOCK:
        if instance_id in CATALOG_SYNC_RUNNING:
            return False
        CATALOG_SYNC_RUNNING.add(instance_id)
    try:
        claimed = _claim_in_settings(db, instance_id, respect_stored_flag)
    except Exception:
        with CATALOG_SYNC_LOCK:
            CATALOG_SYNC_RUNNING.discard(instance_id)
        raise
    if not claimed:
        with CATALOG_SYNC_LOCK:
            CATALOG_SYNC_RUNNING.discard(instance_id)
        return False
    emit_realtime_event("settings.updated", {"entity": "partner", "action": "sync", "id": instance_id})
    return True


def _claim_in_settings(db: Session, instance_id: str, respect_stored_flag: bool) -> bool:
    setting, data = load_integrations(db)
    db.refresh(setting, with_for_update=True)  # re-read under a lock: another worker may have claimed it
    setting, data = load_integrations(db)
    for item in data["stockwire_instances"]:
        if not isinstance(item, dict) or str(item.get("id")) != instance_id:
            continue
        if respect_stored_flag and item.get("catalog_sync_running"):
            started = _parse_time(item.get("catalog_sync_started_at"))
            if started is None or datetime.now(UTC) - started < STALE_SYNC_AFTER:
                db.rollback()
                return False
        item.update(
            {
                "catalog_sync_running": True,
                "catalog_sync_started_at": _now(),
                "catalog_sync_finished_at": None,
                "catalog_sync_message": "Sync started",
            }
        )
        setting.value_json = json.dumps(data)
        db.commit()
        return True
    db.rollback()
    return True  # not stored (yet): nothing to guard, the run itself reports an unknown partner


def _log_run(db: Session, instance_id: str, error: str | None, message: str | None = None) -> None:
    """One row in the shared sync log for a finished catalog sync. Never raises."""
    from app.domain.integrations import sync_log

    try:
        sync_log.record(
            db,
            "partner",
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
        logger.exception("Could not log the catalog sync of partner %s", instance_id)


def run_catalog_sync(db: Session, instance_id: str) -> dict[str, int]:
    _, data = load_integrations(db)
    instance = next(
        (item for item in data["stockwire_instances"] if isinstance(item, dict) and str(item.get("id")) == instance_id),
        None,
    )
    if instance is None:
        raise HTTPException(status_code=404, detail="Partner not found")
    api_url = str(instance.get("api_url") or "").strip()
    api_key = str(instance.get("api_key") or "").strip()
    if not api_url or not api_key:
        raise HTTPException(status_code=422, detail="Partner needs an API URL and API key")

    set_instance_fields(db, instance_id, {"catalog_sync_message": "Fetching partner catalog"})
    remote = partner_json_request(
        "GET", f"{partner_api_base(validate_partner_url(api_url))}/partner/catalog", api_key
    )
    if not isinstance(remote, list):
        raise HTTPException(status_code=502, detail="Partner returned an invalid catalog")

    partner_name = str(instance.get("name") or instance_id).strip() or instance_id
    company = None
    company_id = instance.get("supplier_company_id")
    if isinstance(company_id, int):
        company = db.get(Company, company_id)
    if company is None:
        company = db.scalar(select(Company).where(Company.name == partner_name, Company.is_rental_supplier.is_(True)))
    if company is None:
        company = Company(name=partner_name, is_rental_supplier=True)
        db.add(company)
        db.flush()

    # Partner products already linked to a local product are served by the shortage flow.
    linked_skus = {
        str(m.get("remote_product_sku") or "").strip().casefold()
        for m in instance.get("product_mappings", [])
        if isinstance(m, dict)
    }

    imported = updated = skipped = 0
    for item in remote:
        if not isinstance(item, dict):
            skipped += 1
            continue
        sku = str(item.get("sku") or "").strip()
        name = str(item.get("name") or "").strip()
        quantity = item.get("total_quantity")
        # Skip products the partner holds no stock of (older partners omit the field: keep those).
        if not sku or not name or sku.casefold() in linked_skus or (isinstance(quantity, int) and quantity <= 0):
            skipped += 1
            continue
        try:
            rate = max(0.0, float(item.get("daily_rate") or 0.0))
        except (TypeError, ValueError):
            rate = 0.0
        category = str(item.get("category") or "").strip() or "general"
        reference = external_reference(instance_id, sku)
        row = db.scalar(
            select(Product).where(Product.external_source == EXTERNAL_SOURCE, Product.external_reference == reference)
        )
        if row is None:
            if db.scalar(select(Product.id).where(Product.sku == local_sku(instance_id, sku))) is not None:
                skipped += 1  # never take over a product we did not create
                continue
            row = Product(
                sku=local_sku(instance_id, sku),
                name=name,
                category=category,
                brand=item.get("brand") or None,
                manufacturer=item.get("manufacturer") or None,
                barcode=item.get("barcode") or None,
                product_type="rental",
                is_rental_product=True,
                supplier_name=partner_name,
                rental_price=rate,
                daily_rate=rate,
                external_source=EXTERNAL_SOURCE,
                external_reference=reference,
            )
            db.add(row)
            db.flush()
            db.add(ProductSupplier(product_id=row.id, supplier_id=company.id, is_primary=True))
            imported += 1
        else:
            row.name = name
            row.category = category
            row.brand = item.get("brand") or row.brand
            row.manufacturer = item.get("manufacturer") or row.manufacturer
            row.barcode = item.get("barcode") or row.barcode
            row.product_type = "rental"
            row.is_rental_product = True
            row.supplier_name = partner_name
            # Track the partner's price; a locally edited daily_rate (our resale price) is kept.
            row.rental_price = rate
            if db.scalar(
                select(ProductSupplier.id).where(
                    ProductSupplier.product_id == row.id, ProductSupplier.supplier_id == company.id
                )
            ) is None:
                db.add(ProductSupplier(product_id=row.id, supplier_id=company.id, is_primary=True))
            updated += 1
    db.commit()
    if imported or updated:
        emit_realtime_event("inventory.updated", {"entity": "product", "action": "sync", "id": instance_id})
    return {"imported": imported, "updated": updated, "skipped": skipped, "total": len(remote)}


def run_catalog_sync_in_background(instance_id: str) -> None:
    db = db_session_module.SessionLocal()  # looked up at call time so it can be rebound
    try:
        try:
            counts = run_catalog_sync(db, instance_id)
            set_instance_fields(
                db,
                instance_id,
                {
                    "catalog_sync_running": False,
                    "catalog_sync_finished_at": _now(),
                    "catalog_last_sync_at": _now(),
                    "catalog_last_imported": counts["imported"],
                    "catalog_last_updated": counts["updated"],
                    "catalog_last_skipped": counts["skipped"],
                    "catalog_last_total": counts["total"],
                    "catalog_sync_message": f"Synced {counts['total']} products",
                },
            )
            record_link_health(db, instance_id, "connected")
            db.commit()
            _log_run(db, instance_id, None, f"Synced {counts['total']} products")
        except Exception as exc:  # report on the partner card instead of failing silently
            db.rollback()
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            if isinstance(exc, PartnerRequestError):
                record_link_health(db, instance_id, link_status_for_error(exc), str(exc.detail))
            set_instance_fields(
                db,
                instance_id,
                {
                    "catalog_sync_running": False,
                    "catalog_sync_finished_at": _now(),
                    "catalog_sync_message": f"Sync failed: {detail}"[:300],
                },
            )
            _log_run(db, instance_id, str(detail))
        emit_realtime_event("settings.updated", {"entity": "partner", "action": "sync", "id": instance_id})
    finally:
        with CATALOG_SYNC_LOCK:
            CATALOG_SYNC_RUNNING.discard(instance_id)
        db.close()


def _parse_time(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def catalog_sync_due(instance: dict, now: datetime) -> bool:
    """Whether the periodic scheduler should sync this partner now.

    Needs a positive interval and a usable connection. The last *attempt* counts, so a failing
    partner is retried once per interval rather than every scheduler tick.
    """
    try:
        interval = int(instance.get("catalog_sync_interval_minutes") or 0)
    except (TypeError, ValueError):
        return False
    if interval <= 0 or not instance.get("enabled"):
        return False
    if not str(instance.get("api_url") or "").strip() or not str(instance.get("api_key") or "").strip():
        return False
    if instance.get("catalog_sync_running"):
        started = _parse_time(instance.get("catalog_sync_started_at"))
        # A sync that never reported back (e.g. the process died) must not block the schedule forever.
        if started is None or now - started < STALE_SYNC_AFTER:
            return False
    last = _parse_time(instance.get("catalog_sync_finished_at")) or _parse_time(instance.get("catalog_last_sync_at"))
    return last is None or now - last >= timedelta(minutes=interval)


def run_due_catalog_syncs() -> int:
    """Called by the background scheduler; syncs every partner whose interval has elapsed."""
    db = db_session_module.SessionLocal()
    started = 0
    try:
        _, data = load_integrations(db)
        now = datetime.now(UTC)
        due = [
            str(item.get("id"))
            for item in data["stockwire_instances"]
            if isinstance(item, dict) and catalog_sync_due(item, now)
        ]
    finally:
        db.close()
    for instance_id in due:
        claim_db = db_session_module.SessionLocal()
        try:
            if not claim_catalog_sync(claim_db, instance_id, respect_stored_flag=True):
                continue
        finally:
            claim_db.close()
        started += 1
        logger.info("Stockwire partner auto-sync: syncing catalog of %s", instance_id)
        run_catalog_sync_in_background(instance_id)  # releases the in-process lock when done
    return started
