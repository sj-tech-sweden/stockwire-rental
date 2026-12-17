"""Automatic scan-out and scan-in on Eventory when a rental product is received or returned."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.domain.integrations.eventory.instance import InstanceConnection, find_instance
from app.domain.integrations.eventory.protocol import scan_in_pack_list, scan_out_pack_list
from app.domain.inventory.models import Product


def trigger_auto_scan(db: Session, product: Product, scan_action: str) -> None:
    """Trigger an automatic scan-out or scan-in on the Eventory instance linked to the product.

    Called after a successful rental_receive (scan_action='scan_out') or
    rental_return_supplier (scan_action='scan_in') scan. The call is best-effort:
    any network or API error is silently ignored so as not to disrupt the local
    scan operation.

    For scan-out: triggers scan-out on every active pack list where fewer items
    have been scanned out than are allocated (out < quantity), unless
    auto_scan_out_on_receive is disabled for the instance.

    For scan-in: triggers scan-in on every active pack list where at least one
    item has already been scanned out (out > 0), unless auto_scan_in_on_return
    is disabled for the instance.
    """
    try:
        external_ref = str(product.external_reference or "").strip()
        if not external_ref or ":" not in external_ref:
            return

        instance_id = external_ref.split(":", 1)[0]
        if not instance_id:
            return

        instance = find_instance(db, instance_id)
        if instance is None or not bool(instance.get("enabled")):
            return

        if scan_action == "scan_out" and not bool(instance.get("auto_scan_out_on_receive")):
            return
        if scan_action == "scan_in" and not bool(instance.get("auto_scan_in_on_return")):
            return

        packlists_raw = str(product.eventory_packlists_json or "").strip()
        if not packlists_raw:
            return

        try:
            packlists = json.loads(packlists_raw)
        except ValueError:
            return

        if not isinstance(packlists, list) or not packlists:
            return

        connection = InstanceConnection.from_instance(instance)
        try:
            headers = connection.headers()
        except Exception:  # noqa: BLE001 - no token, no scan
            return

        for pl in packlists:
            if not isinstance(pl, dict):
                continue
            if str(pl.get("source") or "").strip() != "active":
                continue

            pack_list_id = str(pl.get("pack_list_id") or "").strip()
            if not pack_list_id:
                continue

            quantity = int(pl.get("quantity") or 0)
            out = int(pl.get("out") or 0)

            if scan_action == "scan_out" and out < quantity:
                scan_out_pack_list(connection.api_url, headers, pack_list_id)
            elif scan_action == "scan_in" and out > 0:
                scan_in_pack_list(connection.api_url, headers, pack_list_id)
    except Exception:  # noqa: BLE001 - best-effort; never disrupt the local scan
        return
