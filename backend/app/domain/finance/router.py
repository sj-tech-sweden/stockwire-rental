from collections.abc import Iterable
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import Select, exists, func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import require_editor
from app.domain.auth.finance_access import require_finance
from app.domain.auth.models import User
from app.domain.finance.conversion import DefaultCurrency, original_values, save_in_default_currency
from app.domain.finance.models import FinancialTransaction
from app.domain.finance.schemas import (
    ALLOWED_TRANSACTION_STATUSES,
    ALLOWED_TRANSACTION_TYPES,
    FinanceJobInsightsRead,
    FinanceSummaryRead,
    FinancialTransactionCreate,
    FinancialTransactionListQuery,
    FinancialTransactionRead,
    FinancialTransactionUpdate,
)
from app.domain.inventory.models import Device, Product, StockLevel
from app.domain.jobs.models import Job, JobRequirement, PackedItem
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.accessors import get_company_profile_currency

PENDING = "pending"
COMPLETED = "completed"
# Money given back to the customer.
OUTGOING_TYPES = frozenset({"refund", "discount"})

router = APIRouter(prefix="/finance", tags=["finance"], dependencies=[Depends(require_finance)])


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, str]:
    return {"module": "finance", "status": "scaffolded"}


@router.get("/job-insights", response_model=FinanceJobInsightsRead)
def get_job_finance_insights(db: Session = Depends(get_db)) -> FinanceJobInsightsRead:
    totals = DefaultCurrency(db)
    jobs = list(db.scalars(select(Job)).all())
    if not jobs:
        return FinanceJobInsightsRead(currency=totals.currency)

    requirement_rows = db.execute(
        select(
            JobRequirement.job_id,
            JobRequirement.quantity_required,
            JobRequirement.quantity_picked,
            Product.daily_rate,
            Product.rental_price,
        ).join(Product, Product.id == JobRequirement.product_id)
    ).all()

    tx_rows = _in_default_currency(
        db.scalars(select(FinancialTransaction).where(FinancialTransaction.job_id.is_not(None))), totals
    )

    req_by_job: dict[int, dict[str, Decimal | int]] = {}
    for job_id, qty_required, qty_picked, daily_rate, rental_price in requirement_rows:
        if job_id is None:
            continue
        bucket = req_by_job.setdefault(
            int(job_id),
            {
                "lines": 0,
                "required": 0,
                "picked": 0,
                "estimated": Decimal("0.00"),
            },
        )
        required = max(int(qty_required or 0), 0)
        picked = max(int(qty_picked or 0), 0)
        rate = Decimal(str(rental_price or 0))
        if rate <= 0:
            rate = Decimal(str(daily_rate or 0))

        bucket["lines"] = int(bucket["lines"]) + 1
        bucket["required"] = int(bucket["required"]) + required
        bucket["picked"] = int(bucket["picked"]) + picked
        bucket["estimated"] = Decimal(bucket["estimated"]) + (Decimal(required) * rate)

    tx_by_job: dict[int, dict[str, Decimal]] = {}
    for job_id, amount, tx_status, tx_type in tx_rows:
        if tx_status not in (PENDING, COMPLETED):
            continue
        bucket = tx_by_job.setdefault(int(job_id), {"all": Decimal("0.00"), "completed": Decimal("0.00")})
        money = _signed_amount(amount, tx_type)
        bucket["all"] = bucket["all"] + money
        if tx_status == COMPLETED:
            bucket["completed"] = bucket["completed"] + money
    for job_id, back in _refunds_already_left_out(tx_rows).items():
        tx_by_job[job_id]["all"] += back
        tx_by_job[job_id]["completed"] += back

    active_statuses = {"draft", "quotation", "confirmed", "in_progress"}
    completed_statuses = {"completed"}
    cancelled_statuses = {"cancelled"}

    top_jobs: list[dict[str, object]] = []
    projected_total = Decimal("0.00")
    projected_active = Decimal("0.00")
    projected_completed = Decimal("0.00")
    sales_total = Decimal("0.00")
    sales_paid = Decimal("0.00")
    sales_unpaid = Decimal("0.00")
    invoice_paid_jobs = 0
    invoice_unpaid_jobs = 0
    tx_total = Decimal("0.00")
    collected_total = Decimal("0.00")
    jobs_active = 0
    jobs_completed = 0
    jobs_cancelled = 0

    for job in jobs:
        job_req = req_by_job.get(job.id, {"lines": 0, "required": 0, "picked": 0, "estimated": Decimal("0.00")})
        job_tx = tx_by_job.get(job.id, {"all": Decimal("0.00"), "completed": Decimal("0.00")})
        rental_days = _job_rental_days(job)
        estimated_value = (Decimal(job_req["estimated"]) * Decimal(rental_days)).quantize(Decimal("0.01"))
        sales_value = Decimal(str(getattr(job, "sales_price", 0) or 0)).quantize(Decimal("0.01"))
        if sales_value > 0:
            estimated_value = sales_value
        required_total = int(job_req["required"])
        picked_total = int(job_req["picked"])
        completion_percent = 0 if required_total <= 0 else max(0, min(100, int(round((picked_total / required_total) * 100))))

        status_norm = str(job.status or "draft").lower()
        # A cancelled job brings in nothing and has nothing left to invoice.
        cancelled = status_norm in cancelled_statuses
        if not cancelled:
            projected_total += estimated_value
            sales_total += sales_value
        tx_total += Decimal(job_tx["all"])
        collected_total += Decimal(job_tx["completed"])
        if bool(getattr(job, "invoice_paid", False)):
            invoice_paid_jobs += 1
            if not cancelled:
                sales_paid += sales_value
        elif not cancelled:
            invoice_unpaid_jobs += 1
            sales_unpaid += sales_value
        if status_norm in active_statuses:
            jobs_active += 1
            projected_active += estimated_value
        if status_norm in completed_statuses:
            jobs_completed += 1
            projected_completed += estimated_value
        if status_norm in cancelled_statuses:
            jobs_cancelled += 1

        top_jobs.append(
            {
                "job_id": job.id,
                "job_code": job.job_code,
                "customer_name": job.company_name,
                "status": status_norm,
                "start_date": job.start_date,
                "end_date": job.end_date,
                "rental_days": rental_days,
                "requirement_lines": int(job_req["lines"]),
                "quantity_required_total": required_total,
                "quantity_picked_total": picked_total,
                "completion_percent": completion_percent,
                "estimated_value": estimated_value,
                "transaction_total": Decimal(job_tx["all"]).quantize(Decimal("0.01")),
                "completed_transaction_total": Decimal(job_tx["completed"]).quantize(Decimal("0.01")),
            }
        )

    top_jobs = sorted(top_jobs, key=lambda row: Decimal(str(row.get("estimated_value") or 0)), reverse=True)[:8]

    return FinanceJobInsightsRead(
        **totals.notes(),
        jobs_total=len(jobs),
        jobs_active=jobs_active,
        jobs_completed=jobs_completed,
        jobs_cancelled=jobs_cancelled,
        projected_total_value=projected_total.quantize(Decimal("0.01")),
        projected_active_value=projected_active.quantize(Decimal("0.01")),
        projected_completed_value=projected_completed.quantize(Decimal("0.01")),
        sales_total_value=sales_total.quantize(Decimal("0.01")),
        sales_paid_value=sales_paid.quantize(Decimal("0.01")),
        sales_unpaid_value=sales_unpaid.quantize(Decimal("0.01")),
        invoice_paid_jobs=invoice_paid_jobs,
        invoice_unpaid_jobs=invoice_unpaid_jobs,
        transaction_total=tx_total.quantize(Decimal("0.01")),
        collected_total=collected_total.quantize(Decimal("0.01")),
        top_jobs=top_jobs,
    )


@router.get("/summary", response_model=FinanceSummaryRead)
def get_finance_summary(db: Session = Depends(get_db)) -> FinanceSummaryRead:
    totals = DefaultCurrency(db)
    rows = list(db.scalars(select(FinancialTransaction)).all())
    today = datetime.now(UTC).date()
    # Business rule: products marked as rental (is_rental_product=True or product_type="rental")
    # are excluded from warehouse valuation. Bulk products are valued at replace_cost per unit
    # on the shelf, serialized owned inventory via in-store devices, and any other product
    # without devices at one replace_cost.
    owned_product_filters = (
        Product.is_rental_product.is_(False),
        Product.product_type != "rental",
    )
    warehouse_products_sum = db.scalar(
        select(func.coalesce(func.sum(Product.replace_cost), 0)).where(
            *owned_product_filters,
            Product.tracking_mode != "bulk",
            ~exists(select(1).where(Device.product_id == Product.id)),
        )
    )
    # Bulk products: replace_cost for each unit on the shelf, like in-store devices.
    bulk_on_hand = (
        select(StockLevel.product_id, func.sum(StockLevel.on_hand).label("on_hand"))
        .group_by(StockLevel.product_id)
        .subquery()
    )
    warehouse_bulk_sum = db.scalar(
        select(func.coalesce(func.sum(func.coalesce(Product.replace_cost, 0) * bulk_on_hand.c.on_hand), 0))
        .select_from(Product)
        .join(bulk_on_hand, bulk_on_hand.c.product_id == Product.id)
        .where(*owned_product_filters, Product.tracking_mode == "bulk")
    )
    # The same for units in cases in the warehouse.
    warehouse_packed_sum = db.scalar(
        select(func.coalesce(func.sum(func.coalesce(Product.replace_cost, 0) * PackedItem.quantity), 0))
        .select_from(PackedItem)
        .join(Product, Product.id == PackedItem.product_id)
        .where(
            *owned_product_filters,
            Product.tracking_mode == "bulk",
            PackedItem.device_id.is_(None),
            PackedItem.state != "taken",
        )
    )
    warehouse_products_sum = sum(
        Decimal(str(part or 0)) for part in (warehouse_products_sum, warehouse_bulk_sum, warehouse_packed_sum)
    )
    warehouse_devices_sum = db.scalar(
        select(func.coalesce(func.sum(func.coalesce(Device.purchase_price, Product.replace_cost, 0)), 0))
        .select_from(Device)
        .join(Product, Device.product_id == Product.id)
        .where(
            *owned_product_filters,
            Device.status.in_(["available", "reserved", "maintenance"]),
        )
    )
    warehouse_products_value = Decimal(str(warehouse_products_sum or 0))
    warehouse_devices_value = Decimal(str(warehouse_devices_sum or 0))

    pending_amount = Decimal("0.00")
    overdue_amount = Decimal("0.00")
    completed_amount = Decimal("0.00")
    pending_count = 0
    overdue_count = 0
    completed_count = 0

    for tx in rows:
        # Every transaction is counted, also one that could not be converted.
        if tx.status == COMPLETED:
            completed_count += 1
        elif tx.status == PENDING:
            # Failed, cancelled and refunded ones are neither waiting nor overdue.
            pending_count += 1
            overdue_count += _is_overdue(tx, today)
        else:
            continue
        converted = totals.convert(tx.amount, tx.currency)
        if converted is None:
            continue
        amount = _signed_amount(converted, tx.transaction_type)
        if tx.status == COMPLETED:
            completed_amount += amount
        else:
            pending_amount += amount
            if _is_overdue(tx, today):
                overdue_amount += amount
    completed_amount += sum(_refunds_already_left_out(_in_default_currency(rows, totals)).values())

    return FinanceSummaryRead(
        **totals.notes(),
        total_transactions=len(rows),
        pending_count=pending_count,
        overdue_count=overdue_count,
        completed_count=completed_count,
        pending_amount=pending_amount,
        overdue_amount=overdue_amount,
        completed_amount=completed_amount,
        warehouse_products_value=warehouse_products_value.quantize(Decimal("0.01")),
        warehouse_devices_value=warehouse_devices_value.quantize(Decimal("0.01")),
        warehouse_total_value=(warehouse_products_value + warehouse_devices_value).quantize(Decimal("0.01")),
    )


@router.get("/transactions", response_model=list[FinancialTransactionRead])
def list_transactions(
    status_filter: str | None = Query(default=None, alias="status"),
    transaction_type: str | None = Query(default=None),
    job_id: int | None = Query(default=None),
    customer_name: str | None = Query(default=None),
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    overdue_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[FinancialTransactionRead]:
    query = FinancialTransactionListQuery(
        status=status_filter,
        transaction_type=transaction_type,
        job_id=job_id,
        customer_name=customer_name,
        from_date=from_date,
        to_date=to_date,
        overdue_only=overdue_only,
    )

    statement: Select = (
        select(FinancialTransaction, Job.job_code, Job.company_name)
        .outerjoin(Job, Job.id == FinancialTransaction.job_id)
        .order_by(FinancialTransaction.transaction_date.desc(), FinancialTransaction.id.desc())
    )

    if query.status:
        normalized = query.status.strip().lower()
        if normalized not in ALLOWED_TRANSACTION_STATUSES:
            raise HTTPException(status_code=422, detail="Invalid status filter")
        statement = statement.where(func.lower(FinancialTransaction.status) == normalized)

    if query.transaction_type:
        normalized = query.transaction_type.strip().lower()
        if normalized not in ALLOWED_TRANSACTION_TYPES:
            raise HTTPException(status_code=422, detail="Invalid transaction_type filter")
        statement = statement.where(func.lower(FinancialTransaction.transaction_type) == normalized)

    if query.job_id is not None:
        statement = statement.where(FinancialTransaction.job_id == query.job_id)

    if query.customer_name:
        like = f"%{query.customer_name.strip()}%"
        statement = statement.where(Job.company_name.ilike(like))

    if query.from_date:
        statement = statement.where(FinancialTransaction.transaction_date >= datetime.combine(query.from_date, datetime.min.time(), tzinfo=UTC))

    if query.to_date:
        statement = statement.where(FinancialTransaction.transaction_date <= datetime.combine(query.to_date, datetime.max.time(), tzinfo=UTC))

    if query.overdue_only:
        today = datetime.combine(datetime.now(UTC).date(), datetime.min.time(), tzinfo=UTC)
        statement = statement.where(
            FinancialTransaction.due_date.is_not(None),
            FinancialTransaction.due_date < today,
            func.lower(FinancialTransaction.status) == PENDING,
        )

    rows = db.execute(statement).all()
    return [_to_financial_transaction_read(tx, job_code, customer_name) for tx, job_code, customer_name in rows]


@router.post("/transactions", response_model=FinancialTransactionRead)
def create_transaction(
    payload: FinancialTransactionCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> FinancialTransactionRead:
    if payload.job_id is not None and db.get(Job, payload.job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")

    data = payload.model_dump()
    if data["currency"] is None:
        data["currency"] = get_company_profile_currency(db).strip().upper()
        if len(data["currency"]) != 3:
            raise HTTPException(status_code=422, detail="currency must be a 3-letter code")
    if data.get("transaction_date") is None:
        data["transaction_date"] = datetime.now(UTC)

    due_date = data.get("due_date")
    tx_date = data.get("transaction_date")
    if due_date and tx_date and due_date < tx_date:
        raise HTTPException(status_code=422, detail="due_date cannot be before transaction_date")

    tx = FinancialTransaction(**data)
    save_in_default_currency(db, tx)
    db.add(tx)
    db.commit()
    emit_realtime_event("finance.updated", {"entity": "transaction", "action": "create", "id": tx.id})
    db.refresh(tx)
    job = db.get(Job, tx.job_id) if tx.job_id else None
    return _to_financial_transaction_read(tx, job.job_code if job else None, job.company_name if job else None)


@router.put("/transactions/{transaction_id}", response_model=FinancialTransactionRead)
def update_transaction(
    transaction_id: int,
    payload: FinancialTransactionUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> FinancialTransactionRead:
    tx = db.get(FinancialTransaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")

    updates = payload.model_dump(exclude_unset=True)
    if "job_id" in updates and updates["job_id"] is not None and db.get(Job, updates["job_id"]) is None:
        raise HTTPException(status_code=404, detail="Job not found")

    next_tx_date = updates.get("transaction_date", tx.transaction_date)
    next_due_date = updates.get("due_date", tx.due_date)
    if next_due_date and next_tx_date and next_due_date < next_tx_date:
        raise HTTPException(status_code=422, detail="due_date cannot be before transaction_date")

    entered = original_values(tx)
    if (updates.get("amount"), updates.get("currency")) == (entered["original_amount"], entered["original_currency"]):
        # Sent by someone who opened the transaction before it was converted: the amount is the same.
        updates.pop("amount", None)
        updates.pop("currency", None)
    updates = {key: value for key, value in updates.items() if value is not None or key not in ("amount", "currency")}
    before = (tx.amount, tx.currency)
    for key, value in updates.items():
        setattr(tx, key, value)
    if (tx.amount, tx.currency) != before:
        save_in_default_currency(db, tx)

    db.commit()
    emit_realtime_event("finance.updated", {"entity": "transaction", "action": "update", "id": transaction_id})
    db.refresh(tx)
    job = db.get(Job, tx.job_id) if tx.job_id else None
    return _to_financial_transaction_read(tx, job.job_code if job else None, job.company_name if job else None)


@router.post("/transactions/{transaction_id}/settle", response_model=FinancialTransactionRead)
def settle_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> FinancialTransactionRead:
    tx = db.get(FinancialTransaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")

    tx.status = "completed"
    tx.transaction_date = datetime.now(UTC)
    db.commit()
    emit_realtime_event("finance.updated", {"entity": "transaction", "action": "settle", "id": transaction_id})
    db.refresh(tx)

    job = db.get(Job, tx.job_id) if tx.job_id else None
    return _to_financial_transaction_read(tx, job.job_code if job else None, job.company_name if job else None)


@router.delete("/transactions/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> None:
    tx = db.get(FinancialTransaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    db.delete(tx)
    db.commit()
    emit_realtime_event("finance.updated", {"entity": "transaction", "action": "delete", "id": transaction_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _in_default_currency(rows: Iterable[FinancialTransaction], totals: DefaultCurrency) -> list[tuple]:
    """(job_id, amount, status, transaction_type), without the amounts that could not be converted.

    Only what matters for a total is converted, so that no rate is reported missing in vain.
    """
    rows = list(rows)
    # A payment marked as refunded only counts next to a refund of its own, see below.
    refunded_jobs = {tx.job_id for tx in rows if tx.status == COMPLETED and tx.transaction_type == "refund"}
    refunded_jobs.discard(None)
    converted = []
    for tx in rows:
        if tx.status not in (PENDING, COMPLETED) and not (tx.status == "refunded" and tx.job_id in refunded_jobs):
            continue
        amount = totals.convert(tx.amount, tx.currency)
        if amount is not None:
            converted.append((tx.job_id, amount, tx.status, tx.transaction_type))
    return converted


def _signed_amount(amount: Decimal | float | None, transaction_type: str | None) -> Decimal:
    """Money going back to the customer counts against what comes in."""
    money = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    return -money if transaction_type in OUTGOING_TYPES else money


def _refunds_already_left_out(rows: Iterable[tuple]) -> dict[int, Decimal]:
    """Per job, what to add back when a refund was recorded twice.

    A payment marked as refunded is left out of the money that came in. If the refund is also there as a
    transaction of its own, it would be taken off once more.
    """
    payments: dict[int, Decimal] = {}
    refunds: dict[int, Decimal] = {}
    for job_id, amount, tx_status, transaction_type in rows:
        if job_id is None:
            continue  # nothing says which payment the refund is for
        money = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
        if tx_status == "refunded" and transaction_type not in OUTGOING_TYPES:
            payments[job_id] = payments.get(job_id, Decimal("0.00")) + money
        elif tx_status == COMPLETED and transaction_type == "refund":
            refunds[job_id] = refunds.get(job_id, Decimal("0.00")) + money
    return {job_id: min(money, payments[job_id]) for job_id, money in refunds.items() if job_id in payments}


def _is_overdue(tx: FinancialTransaction, today: date) -> bool:
    return bool(tx.status == PENDING and tx.due_date and tx.due_date.date() < today)


def _to_financial_transaction_read(
    tx: FinancialTransaction,
    job_code: str | None,
    customer_name: str | None,
) -> FinancialTransactionRead:
    today = datetime.now(UTC).date()
    is_overdue = _is_overdue(tx, today)
    days_overdue = (today - tx.due_date.date()).days if is_overdue else 0

    return FinancialTransactionRead(
        id=tx.id,
        job_id=tx.job_id,
        transaction_type=tx.transaction_type,
        status=tx.status,
        amount=Decimal(str(tx.amount or 0)).quantize(Decimal("0.01")),
        currency=(tx.currency or "SEK").upper(),
        **original_values(tx),
        transaction_date=tx.transaction_date,
        due_date=tx.due_date,
        created_at=tx.created_at,
        job_code=job_code,
        customer_name=customer_name,
        days_overdue=days_overdue,
        is_overdue=is_overdue,
    )


def _job_rental_days(job: Job) -> int:
    if job.start_date and job.end_date:
        return max(1, int((job.end_date - job.start_date).days) + 1)
    return 1
