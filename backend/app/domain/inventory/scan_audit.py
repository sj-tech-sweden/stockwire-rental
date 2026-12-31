"""The scan history row for each scan, and its realtime event, sent after the commit."""

import json
from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.domain.inventory.models import (
    InventoryAuditLog,
)
from app.domain.realtime.events import emit_realtime_event


def _record_scan_audit(
    db: Session,
    *,
    action: str,
    scan_code: str | None,
    success: bool,
    message: str,
    user_id: int | None,
    device_id: int | None = None,
    product_id: int | None = None,
    zone_id: int | None = None,
    job_id: int | None = None,
    details: dict[str, Any] | None = None,
    suppress_event: bool = False,
    message_code: str | None = None,
    message_params: dict[str, Any] | None = None,
) -> InventoryAuditLog:
    if message_code:
        # Kept with the row so history views can show the message in the
        # reader's language (see InventoryAuditRead.message_code).
        details = {**(details or {}), "message_code": message_code, "message_params": message_params or {}}
    row = InventoryAuditLog(
        source="scan",
        action=action,
        success=success,
        message=message[:500],
        scan_code=scan_code,
        user_id=user_id,
        device_id=device_id,
        product_id=product_id,
        zone_id=zone_id,
        job_id=job_id,
        details_json=json.dumps(details, ensure_ascii=True) if details else None,
    )
    db.add(row)
    if not suppress_event:
        # Sent after the commit (see _emit_pending_scan_events): clients refetch on
        # this event and must not read the state from before the scan.
        db.info.setdefault(PENDING_SCAN_EVENTS_KEY, []).append(
            {
                "action": action,
                "success": success,
                "message": message,
                "device_id": device_id,
                "product_id": product_id,
                "zone_id": zone_id,
                "job_id": job_id,
                # A case scan changes its contents too; clients refresh just these.
                "device_ids": list((details or {}).get("affected_device_ids") or []),
            }
        )
    return row


PENDING_SCAN_EVENTS_KEY = "pending_inventory_scan_events"


@event.listens_for(Session, "after_commit")
def _emit_pending_scan_events(session: Session) -> None:
    for payload in session.info.pop(PENDING_SCAN_EVENTS_KEY, None) or []:
        emit_realtime_event("inventory.scan", payload)


@event.listens_for(Session, "after_rollback")
def _drop_pending_scan_events(session: Session) -> None:
    session.info.pop(PENDING_SCAN_EVENTS_KEY, None)
