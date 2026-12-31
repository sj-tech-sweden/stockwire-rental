"""Low stock and quantity-tracked (bulk) stock."""



from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor, require_warehouse
from app.domain.auth.models import User
from app.domain.customers.models import Company
from app.domain.inventory import bulk_stock
from app.domain.inventory.models import (
    Product,
    ProductSupplier,
    StockLevel,
)
from app.domain.inventory.schemas import (
    BulkChangeOwnerRequest,
    BulkCountRequest,
    BulkMoveRequest,
    BulkReceiveRequest,
    ConsumableReturnRequest,
    ConsumableReturnResult,
    ConsumableReturnResultLine,
    JobBulkLineRead,
    JobOwnerRead,
    ProductStockRead,
    StockLevelRead,
    StockPositionUpdate,
)
from app.domain.inventory.serializers import _product_stock_read
from app.domain.jobs import returns as job_returns
from app.domain.jobs.models import Job, JobRequirement
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# Low Stock
# ---------------------------------------------------------------------------

@router.get("/low-stock")
def list_low_stock(db: Session = Depends(get_db)) -> list[dict]:
    products = list(db.scalars(
        select(Product).where(Product.min_stock_level.isnot(None))
    ).all())

    available = bulk_stock.stock_for_reorder(db, products)
    results = []
    for product in products:
        device_count = available.get(product.id, 0)
        if device_count < product.min_stock_level:
            primary_supplier_name = product.supplier_name
            primary_supplier_id = None
            ps = db.scalar(
                select(ProductSupplier).where(
                    ProductSupplier.product_id == product.id,
                    ProductSupplier.is_primary.is_(True),
                )
            )
            if ps:
                primary_supplier_id = ps.supplier_id
                supplier = db.get(Company, ps.supplier_id)
                if supplier:
                    primary_supplier_name = supplier.name
            results.append({
                "product_id": product.id,
                "sku": product.sku,
                "name": product.name,
                "product_type": product.product_type,
                "tracking_mode": product.tracking_mode,
                "current_count": device_count,
                "min_stock_level": product.min_stock_level,
                "min_order_qty": product.min_order_qty,
                "primary_supplier_id": primary_supplier_id,
                "primary_supplier_name": primary_supplier_name,
            })

    return results



# --- Bulk (quantity-tracked) stock -------------------------------------------------


def _bulk_product_or_404(db: Session, product_id: int, *, lock: bool = False) -> Product:
    product = bulk_stock.lock_product(db, product_id) if lock else db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def _stock_changed(product_id: int, action: str) -> None:
    emit_realtime_event("inventory.updated", {"entity": "stock_level", "action": action, "id": product_id})


@router.get("/stock-levels", response_model=list[StockLevelRead])
def list_stock_levels(db: Session = Depends(get_db)) -> list[StockLevelRead]:
    """The units of every bulk product on the shelf, per location. Labels list the contents of a location with it."""
    rows = db.scalars(
        select(StockLevel)
        .where(StockLevel.on_hand > 0)
        .order_by(StockLevel.zone_id, StockLevel.product_id)
    )
    return [StockLevelRead.model_validate(row) for row in rows]


@router.get("/products/{product_id}/stock", response_model=ProductStockRead)
def get_product_stock(product_id: int, db: Session = Depends(get_db)) -> ProductStockRead:
    """Where a bulk product's units are: on the shelf per location, and out per job."""
    return _product_stock_read(db, _bulk_product_or_404(db, product_id))


@router.post("/products/{product_id}/stock/receive", response_model=ProductStockRead)
def receive_bulk_stock(
    product_id: int,
    payload: BulkReceiveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> ProductStockRead:
    """Put units of a bulk product into stock without a purchase order (e.g. stock you already had)."""
    product = _bulk_product_or_404(db, product_id, lock=True)
    bulk_stock.receive(
        db, product, payload.quantity, payload.zone_id, owner=payload.owner_crew_id, user_id=current_user.id
    )
    db.commit()
    _stock_changed(product.id, "receive")
    return _product_stock_read(db, product)


@router.post("/products/{product_id}/stock/count", response_model=ProductStockRead)
def count_bulk_stock(
    product_id: int,
    payload: BulkCountRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> ProductStockRead:
    """Set the units in one location to what was counted on the shelf."""
    product = _bulk_product_or_404(db, product_id, lock=True)
    movement = bulk_stock.count(
        db, product, payload.zone_id, payload.counted, owner=payload.owner_crew_id, user_id=current_user.id
    )
    db.commit()
    if movement is not None:
        _stock_changed(product.id, "count")
    return _product_stock_read(db, product)


@router.post("/products/{product_id}/stock/move", response_model=ProductStockRead)
def move_bulk_stock(
    product_id: int,
    payload: BulkMoveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> ProductStockRead:
    product = _bulk_product_or_404(db, product_id, lock=True)
    bulk_stock.move(
        db,
        product,
        payload.quantity,
        payload.from_zone_id,
        payload.to_zone_id,
        user_id=current_user.id,
    )
    db.commit()
    _stock_changed(product.id, "move")
    return _product_stock_read(db, product)


@router.put("/products/{product_id}/stock/position", response_model=StockLevelRead)
def place_bulk_stock(
    product_id: int,
    payload: StockPositionUpdate,
    db: Session = Depends(get_db),
    _user: User = Depends(require_editor),
) -> StockLevelRead:
    """Where the 3D map draws the units in one location. No stock is moved."""
    level = db.scalar(
        select(StockLevel).where(StockLevel.product_id == product_id, StockLevel.zone_id == payload.zone_id)
    )
    if level is None:
        raise HTTPException(status_code=404, detail="No units of this product in that location")
    for field, value in payload.model_dump(exclude_unset=True, exclude={"zone_id"}).items():
        setattr(level, field, value)
    db.commit()
    _stock_changed(product_id, "place")
    return StockLevelRead.model_validate(level)


@router.post("/products/{product_id}/stock/change-owner", response_model=ProductStockRead)
def change_bulk_stock_owner(
    product_id: int,
    payload: BulkChangeOwnerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> ProductStockRead:
    """Give the units in one location to another owner. They stay where they are."""
    product = _bulk_product_or_404(db, product_id, lock=True)
    bulk_stock.change_owner(db, product, payload.zone_id, payload.owner_crew_id, user_id=current_user.id)
    db.commit()
    _stock_changed(product.id, "change_owner")
    return _product_stock_read(db, product)


@router.get("/jobs/{job_id}/bulk-stock", response_model=list[JobBulkLineRead])
def list_job_bulk_stock(job_id: int, db: Session = Depends(get_db)) -> list[JobBulkLineRead]:
    """Bulk products that went out on a job: units still out, and units booked as used."""
    if db.get(Job, job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return [JobBulkLineRead(**line) for line in bulk_stock.job_bulk_lines(db, job_id)]


@router.get("/jobs/{job_id}/owners", response_model=list[JobOwnerRead])
def list_job_owners(job_id: int, db: Session = Depends(get_db)) -> list[dict]:
    """Whose gear went out on the job, and how much of it came back. Empty until something is scanned out."""
    if db.get(Job, job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job_returns.owners_view(db, job_id)


@router.post("/jobs/{job_id}/consumables/return", response_model=ConsumableReturnResult)
def return_job_consumables(
    job_id: int,
    payload: ConsumableReturnRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> ConsumableReturnResult:
    """Count consumables back in from a job, also after it is completed.

    The returned units go back on the shelf and whatever is still out is booked
    as used. Returning 0 books it all as used.
    """
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    owners_by_product: dict[int, list[int | None]] = {}
    for item in payload.items:
        owners_by_product.setdefault(item.product_id, []).append(item.owner_crew_id)
    if any(len(set(owners)) != len(owners) or (None in owners and len(owners) > 1) for owners in owners_by_product.values()):
        raise HTTPException(status_code=400, detail="Each product can only be listed once, or once for each owner")
    lines = []
    for item in sorted(payload.items, key=lambda row: row.product_id):
        product = _bulk_product_or_404(db, item.product_id, lock=True)
        returned, consumed = bulk_stock.settle_consumable(
            db, product, job, item.returned_quantity, to_zone_id=item.zone_id, owner=item.owner_crew_id, user_id=current_user.id
        )
        db.flush()
        if returned or consumed:
            # Nothing of it is out on the job any more: what came back is on the
            # shelf and the rest is used, so job and product checks for units
            # still out (delete, returns due) no longer count it.
            req = db.scalar(
                select(JobRequirement)
                .where(JobRequirement.job_id == job.id, JobRequirement.product_id == product.id)
                .with_for_update()
            )
            if req is not None:
                req.quantity_picked = max(int(req.quantity_picked or 0) - returned - consumed, 0)
            job_returns.product_returned(db, job.id, product.id, current_user.id)
        lines.append(
            ConsumableReturnResultLine(product_id=product.id, returned_quantity=returned, consumed_quantity=consumed)
        )
    db.commit()
    for line in lines:
        _stock_changed(line.product_id, "consumable_return")
    emit_realtime_event("jobs.updated", {"entity": "job_requirement", "action": "consumable_return", "id": job.id})
    return ConsumableReturnResult(job_id=job.id, lines=lines)
