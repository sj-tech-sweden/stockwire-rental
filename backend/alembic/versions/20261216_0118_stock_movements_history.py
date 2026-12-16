"""stock_movements_history: rebuild the movement history from the scans in the audit log

Migration 0117 started the stock_movements ledger empty. This one adds a movement
for every earlier successful scan that moved stock: job scans out and in, moves to
a zone and sub-rental scans, each linked to its scan and dated as the scan was.
Scans made since 0117 already have their movement and are not written again.

Only what each scan records is written. Left empty or left out: the zone a device
came from (zones were also changed by hand, which the scan log does not hold), a
zone that has since been deleted, moves into a case, and the status a device had
before each scan. Status and zone changes made by hand were never in the scan log
and are not rebuilt.

Rebuilt rows get higher ids than the movements written since 0117: read the ledger
in order of (created_at, id), not id alone.

Revision ID: 0118
Revises: 0117
Create Date: 2026-12-16
"""

import json

import sqlalchemy as sa

from alembic import op

revision = "0118"
down_revision = "0117"
branch_labels = None
depends_on = None

# Successful scans that moved stock, oldest first, one page at a time (keyset on
# created_at, id) so a large audit log is never held in memory at once.
HISTORY_COLUMNS = (
    "id, created_at, action, device_id, product_id, zone_id, job_id, user_id, details_json"
)
HISTORY_WHERE = """
source = 'scan'
AND success = :success
AND action IN (
    'job_out', 'job_in', 'move',
    'rental_receive', 'rental_job_out', 'rental_job_in', 'rental_return_supplier'
)
"""
HISTORY_FIRST_PAGE_SQL = f"""
SELECT {HISTORY_COLUMNS} FROM inventory_audit_logs
WHERE {HISTORY_WHERE}
ORDER BY created_at, id
LIMIT :limit
"""
HISTORY_NEXT_PAGE_SQL = f"""
SELECT {HISTORY_COLUMNS} FROM inventory_audit_logs
WHERE {HISTORY_WHERE}
  AND (created_at > :after_created_at OR (created_at = :after_created_at AND id > :after_id))
ORDER BY created_at, id
LIMIT :limit
"""
HISTORY_PAGE = 5000

RENTAL_REASONS = {
    "rental_receive": "receive",
    "rental_job_out": "scan_out",
    "rental_job_in": "scan_in",
    "rental_return_supplier": "return_supplier",
}

_UNKNOWN = object()


def _return_zone_id(details_json, zone_ids):
    """The zone a scan-in sent the device to, kept only in the scan's request payload."""
    try:
        details = json.loads(details_json) if details_json else None
    except ValueError:
        return None
    payload = details.get("payload") if isinstance(details, dict) else None
    zone_id = payload.get("zone_id") if isinstance(payload, dict) else None
    try:
        zone_id = int(zone_id) if zone_id is not None else None
    except (TypeError, ValueError):
        return None
    return zone_id if zone_id in zone_ids else None


def history_movements(audit_rows, zone_ids):
    """Turn successful scans (oldest first) into stock_movements rows.

    Only what each scan itself records is written. Zones were also changed by hand,
    in bulk and by receiving, none of which is in the scan log, so the zone a device
    came from is never guessed: ``from_zone_id`` stays empty, and a move into a case
    (whose zone the log does not record) is left out.

    The job a device is out on did change only by scanning before 0117, so it is
    followed: a scan-in names the job the device went out on, and a second scan-out
    to the same job or a second scan-in in a row (old double scans) is left out.
    ``zone_ids`` are the zones that still exist.
    """
    out_on_job = {}  # device -> job id while out, False once back in; missing = unknown

    for row in audit_rows:
        (scan_id, created_at, action, device_id, product_id, zone_id, job_id, user_id, details_json) = row
        movement = {
            "created_at": created_at,
            "device_id": device_id,
            "product_id": product_id,
            "quantity": 1,
            "from_zone_id": None,
            "to_zone_id": None,
            "from_job_id": None,
            "to_job_id": None,
            "from_status": None,
            "to_status": None,
            "user_id": user_id,
            "scan_id": scan_id,
        }
        if device_id is None and product_id is None:
            continue

        if action in RENTAL_REASONS:
            reason = RENTAL_REASONS[action]
            movement.update(
                device_id=None,
                reason=reason,
                to_job_id=job_id if reason == "scan_out" else None,
                from_job_id=job_id if reason == "scan_in" else None,
            )
        elif action == "job_out":
            # A deleted device (device_id now empty) still counts for its product and job.
            if device_id is not None:
                state = out_on_job.get(device_id, _UNKNOWN)
                if state is not _UNKNOWN and state is not False and state == job_id:
                    continue  # already out on this job
                out_on_job[device_id] = job_id
            movement.update(reason="scan_out", to_job_id=job_id, to_status="in_use")
        elif action == "job_in":
            from_job_id = job_id
            if device_id is not None:
                state = out_on_job.get(device_id, _UNKNOWN)
                if state is False:
                    continue  # already back in
                if state is not _UNKNOWN and state is not None:
                    # The job it actually went out on, as the scan-in itself does.
                    from_job_id = state
                out_on_job[device_id] = False
            movement.update(
                reason="scan_in",
                from_job_id=from_job_id,
                to_zone_id=_return_zone_id(details_json, zone_ids),
            )
        else:  # move
            if zone_id is None:
                continue  # into a case: the zone was not recorded
            movement.update(reason="move", to_zone_id=zone_id)
        yield movement


def _history_pages(bind):
    params = {"success": True, "limit": HISTORY_PAGE}
    rows = bind.execute(sa.text(HISTORY_FIRST_PAGE_SQL), params).fetchall()
    while rows:
        yield from rows
        if len(rows) < HISTORY_PAGE:
            return
        last = rows[-1]
        rows = bind.execute(
            sa.text(HISTORY_NEXT_PAGE_SQL),
            {**params, "after_created_at": last[1], "after_id": last[0]},
        ).fetchall()


def rebuild_history(bind) -> None:
    """Add to stock_movements the scans in the audit log that have no movement yet."""
    insert = sa.text(
        "INSERT INTO stock_movements (created_at, device_id, product_id, quantity, reason, from_zone_id,"
        " to_zone_id, from_job_id, to_job_id, from_status, to_status, user_id, scan_id) VALUES"
        " (:created_at, :device_id, :product_id, :quantity, :reason, :from_zone_id, :to_zone_id,"
        " :from_job_id, :to_job_id, :from_status, :to_status, :user_id, :scan_id)"
    )
    zone_ids = {zone_id for (zone_id,) in bind.execute(sa.text("SELECT id FROM zones")).fetchall()}
    # Scans since 0117 already wrote their own movement. They are still read, to
    # follow each device, but not written again.
    logged = {
        scan_id
        for (scan_id,) in bind.execute(
            sa.text("SELECT DISTINCT scan_id FROM stock_movements WHERE scan_id IS NOT NULL")
        ).fetchall()
    }
    # Only scans from before the ledger started: a later scan that has no movement
    # changed nothing (a move to the zone the device was already in).
    started = bind.execute(sa.text("SELECT MIN(created_at) FROM stock_movements")).scalar()
    batch = []
    for movement in history_movements(_history_pages(bind), zone_ids):
        if movement["scan_id"] in logged:
            continue
        if started is not None and movement["created_at"] >= started:
            continue
        batch.append(movement)
        if len(batch) >= HISTORY_PAGE:
            bind.execute(insert, batch)
            batch = []
    if batch:
        bind.execute(insert, batch)


def upgrade() -> None:
    rebuild_history(op.get_bind())


def downgrade() -> None:
    # The rebuilt rows are kept: they are true history, and running upgrade again
    # skips every scan that already has a movement, so it adds no duplicates.
    pass
