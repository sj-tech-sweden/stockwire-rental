"""Stocktake endpoints: start a count, count devices and quantities per zone,
review the variances, apply them, and the cycle-count and shrinkage views."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor, require_warehouse
from app.domain.auth.finance_access import report_amounts
from app.domain.auth.models import User
from app.domain.inventory import stocktake
from app.domain.inventory.models import Device, Product, StocktakeSession
from app.domain.inventory.stocktake_schemas import (
    CycleCountSuggestion,
    FirstCountInfo,
    ShrinkageReport,
    StocktakeApplyResult,
    StocktakeBulkCount,
    StocktakeCreate,
    StocktakeDeviceCount,
    StocktakeLineAccept,
    StocktakeScanRequest,
    StocktakeScanResult,
    StocktakeSummary,
    StocktakeView,
)
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(
    prefix="/stocktakes",
    tags=["stocktakes"],
    dependencies=[Depends(get_current_user), Depends(report_amounts)],
)


def _session_or_404(db: Session, session_id: int, *, lock: bool = False) -> StocktakeSession:
    query = select(StocktakeSession).where(StocktakeSession.id == session_id)
    if lock:
        query = query.with_for_update()
    session = db.scalar(query)
    if session is None:
        raise HTTPException(status_code=404, detail="Stocktake not found")
    return session


def _announce(session_id: int, action: str) -> None:
    emit_realtime_event("stocktakes.updated", {"entity": "stocktake", "action": action, "id": session_id})


@router.get("", response_model=list[StocktakeSummary])
def list_stocktakes(
    include_closed: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[dict]:
    return stocktake.list_sessions(db, include_closed=include_closed)


@router.get("/first-count", response_model=FirstCountInfo)
def first_count_products(db: Session = Depends(get_db)) -> dict:
    """Products counted by quantity that have never had stock (consumables after
    the switch to bulk start at zero until counted)."""
    return {"product_ids": stocktake.never_counted_bulk_products(db)}


@router.get("/suggestions", response_model=list[CycleCountSuggestion])
def cycle_count_suggestions(limit: int = Query(default=10, ge=1, le=100), db: Session = Depends(get_db)) -> list[dict]:
    return stocktake.cycle_count_suggestions(db, limit=limit)


@router.get("/shrinkage", response_model=ShrinkageReport)
def shrinkage(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return stocktake.shrinkage_report(db, date_from, date_to)


@router.post("", response_model=StocktakeView, status_code=201)
def create_stocktake(
    payload: StocktakeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    session = stocktake.create_session(
        db,
        name=payload.name,
        scope_zone_id=payload.scope_zone_id,
        product_ids=payload.product_ids,
        first_count=payload.first_count,
        notes=payload.notes,
        user_id=current_user.id,
    )
    db.commit()
    _announce(session.id, "create")
    return stocktake.session_view(db, session)


@router.get("/{session_id}", response_model=StocktakeView)
def read_stocktake(session_id: int, db: Session = Depends(get_db)) -> dict:
    return stocktake.session_view(db, _session_or_404(db, session_id))


@router.post("/{session_id}/scan", response_model=StocktakeScanResult)
def scan_stocktake(
    session_id: int,
    payload: StocktakeScanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    """Count a scanned code: a device (a case counts its contents too) or, with a
    quantity, a bulk product."""
    session = _session_or_404(db, session_id, lock=True)
    result = stocktake.scan(
        db, session, payload.code, payload.zone_id, payload.quantity,
        owner=payload.owner_crew_id, user_id=current_user.id,
    )
    db.commit()
    if result["kind"] != "bulk_quantity_required":
        _announce(session.id, "count")
    return {**result, "view": stocktake.session_view(db, session)}


@router.put("/{session_id}/devices", response_model=StocktakeView)
def count_stocktake_device(
    session_id: int,
    payload: StocktakeDeviceCount,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    """Count a device by id (a phone that matched the scan offline sends this)."""
    session = _session_or_404(db, session_id, lock=True)
    device = db.get(Device, payload.device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    stocktake.count_device(db, session, device, payload.zone_id, user_id=current_user.id)
    db.commit()
    _announce(session.id, "count")
    return stocktake.session_view(db, session)


@router.delete("/{session_id}/devices/{device_id}", response_model=StocktakeView)
def uncount_stocktake_device(
    session_id: int,
    device_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    session = _session_or_404(db, session_id, lock=True)
    stocktake.uncount_device(db, session, device_id)
    db.commit()
    _announce(session.id, "uncount")
    return stocktake.session_view(db, session)


@router.put("/{session_id}/quantities", response_model=StocktakeView)
def count_stocktake_quantity(
    session_id: int,
    payload: StocktakeBulkCount,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    """Set the counted units of a bulk product in a zone (entering it again replaces it)."""
    session = _session_or_404(db, session_id, lock=True)
    product = db.get(Product, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    stocktake.count_bulk(
        db, session, product, payload.zone_id, payload.counted,
        expected=payload.expected, owner=payload.owner_crew_id, user_id=current_user.id,
    )
    db.commit()
    _announce(session.id, "count")
    return stocktake.session_view(db, session)


@router.post("/{session_id}/submit", response_model=StocktakeView)
def submit_stocktake(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    session = _session_or_404(db, session_id, lock=True)
    stocktake.submit(db, session, user_id=current_user.id)
    db.commit()
    _announce(session.id, "submit")
    return stocktake.session_view(db, session)


@router.post("/{session_id}/reopen", response_model=StocktakeView)
def reopen_stocktake(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict:
    session = _session_or_404(db, session_id, lock=True)
    stocktake.reopen(db, session)
    db.commit()
    _announce(session.id, "reopen")
    return stocktake.session_view(db, session)


@router.put("/{session_id}/lines/{line_id}", response_model=StocktakeView)
def accept_stocktake_line(
    session_id: int,
    line_id: int,
    payload: StocktakeLineAccept,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    session = _session_or_404(db, session_id, lock=True)
    stocktake.set_accepted(db, session, line_id, payload.accepted)
    db.commit()
    _announce(session.id, "review")
    return stocktake.session_view(db, session)


@router.post("/{session_id}/apply", response_model=StocktakeApplyResult)
def apply_stocktake(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    """Change stock for the ticked lines: mark devices missing or found, move
    them, and correct bulk quantities, each with a ``stocktake`` movement."""
    session = _session_or_404(db, session_id, lock=True)
    result = stocktake.apply(db, session, user_id=current_user.id)
    db.commit()
    _announce(session.id, "apply")
    for device_id in result["device_ids"]:
        emit_realtime_event("inventory.updated", {"entity": "device", "action": "update", "id": device_id})
    for product_id in result["product_ids"]:
        emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": "stocktake", "id": product_id})
    return {"applied": result["applied"], "skipped": result["skipped"], "view": stocktake.session_view(db, session)}


@router.post("/{session_id}/cancel", response_model=StocktakeView)
def cancel_stocktake(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    session = _session_or_404(db, session_id, lock=True)
    stocktake.cancel(db, session)
    db.commit()
    _announce(session.id, "cancel")
    return stocktake.session_view(db, session)
