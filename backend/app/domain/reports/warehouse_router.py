"""Warehouse reports (utilisation, payback, idle stock, shrinkage, maintenance) and the
figures the dashboard widgets show. Read-only; computed from stock_movements."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user
from app.domain.auth.finance_access import report_amounts, require_finance
from app.domain.reports import warehouse

router = APIRouter(
    prefix="/reports/warehouse",
    tags=["reports"],
    dependencies=[Depends(get_current_user), Depends(report_amounts)],
)


@router.get("/utilisation")
def utilisation(
    date_from: date | None = None,
    date_to: date | None = None,
    product_id: int | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return warehouse.utilisation_report(db, warehouse.resolve_period(date_from, date_to), product_id=product_id)


@router.get("/payback", dependencies=[Depends(require_finance)])
def payback(
    date_from: date | None = None,
    date_to: date | None = None,
    product_id: int | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return warehouse.payback_report(db, warehouse.resolve_period(date_from, date_to), product_id=product_id)


@router.get("/idle")
def idle(
    months: int = Query(warehouse.DEFAULT_IDLE_MONTHS, ge=1, le=120),
    db: Session = Depends(get_db),
) -> dict:
    return warehouse.idle_report(db, months=months)


@router.get("/shrinkage")
def shrinkage(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
) -> dict:
    period = warehouse.resolve_period(date_from, date_to)
    return {
        "date_from": period.date_from,
        "date_to": period.date_to,
        **warehouse.shrinkage_report(db, period.date_from, period.date_to),
    }


@router.get("/maintenance")
def maintenance(
    date_from: date | None = None,
    date_to: date | None = None,
    product_id: int | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return warehouse.maintenance_report(db, warehouse.resolve_period(date_from, date_to), product_id=product_id)


@router.get("/summary")
def summary(
    idle_months: int = Query(warehouse.DEFAULT_IDLE_MONTHS, ge=1, le=120),
    db: Session = Depends(get_db),
) -> dict:
    return warehouse.dashboard_summary(db, idle_months=idle_months)
