"""Product supplier links and reordering from a supplier."""



from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.customers.models import Company
from app.domain.inventory.models import (
    Product,
    ProductSupplier,
    VendorProduct,
)
from app.domain.inventory.schemas import (
    ProductReorderRequest,
    ProductSupplierRead,
    ProductSupplierUpsert,
    VendorProductLinkRead,
)
from app.domain.purchasing.models import PurchaseOrder
from app.domain.purchasing.schemas import ManualPOItem
from app.domain.purchasing.service import (
    OPEN_PO_STATUSES,
    add_lines_to_po,
    build_purchase_orders,
)
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# Product Suppliers
# ---------------------------------------------------------------------------

@router.get("/products/{product_id}/suppliers", response_model=list[ProductSupplierRead])
def list_product_suppliers(product_id: int, db: Session = Depends(get_db)) -> list[ProductSupplierRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    rows = db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product_id)
    ).all()
    result = []
    for row in rows:
        supplier = db.get(Company, row.supplier_id)
        vp = db.get(VendorProduct, row.vendor_product_id) if row.vendor_product_id else None
        result.append(ProductSupplierRead(
            id=row.id,
            product_id=row.product_id,
            supplier_id=row.supplier_id,
            supplier_name=supplier.name if supplier else None,
            vendor_product_id=row.vendor_product_id,
            vendor_product=VendorProductLinkRead.model_validate(vp) if vp else None,
            is_primary=row.is_primary,
            lead_time_days=row.lead_time_days,
            unit_cost=row.unit_cost,
            notes=row.notes,
            created_at=row.created_at,
        ))
    return result


@router.put("/products/{product_id}/suppliers", response_model=list[ProductSupplierRead])
def upsert_product_suppliers(
    product_id: int,
    suppliers: list[ProductSupplierUpsert],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> list[ProductSupplierRead]:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    for s in suppliers:
        company = db.get(Company, s.supplier_id)
        if company is None:
            raise HTTPException(status_code=404, detail=f"Supplier {s.supplier_id} not found")

    primary_count = sum(1 for s in suppliers if s.is_primary)
    if primary_count > 1:
        raise HTTPException(status_code=400, detail="Only one supplier can be marked as primary")

    existing = list(db.scalars(
        select(ProductSupplier).where(ProductSupplier.product_id == product_id)
    ).all())
    for row in existing:
        db.delete(row)
    db.flush()

    result = []
    for s in suppliers:
        row = ProductSupplier(
            product_id=product_id,
            supplier_id=s.supplier_id,
            vendor_product_id=s.vendor_product_id,
            is_primary=s.is_primary,
            lead_time_days=s.lead_time_days,
            unit_cost=s.unit_cost,
            notes=s.notes,
        )
        # Keep the supplier company in sync with the linked vendor catalog item
        # when it carries a vendor, so restock/reorder flows resolve the supplier.
        if s.vendor_product_id:
            vp = db.get(VendorProduct, s.vendor_product_id)
            if vp is None:
                raise HTTPException(
                    status_code=404, detail=f"Vendor product {s.vendor_product_id} not found"
                )
            if vp.vendor_id is not None:
                row.supplier_id = vp.vendor_id
            # Inherit a scannable barcode from the vendor catalog (e.g. an EAN
            # imported from Thomann) so the product can be scanned at receiving
            # without manual entry.
            if vp.barcode and not product.barcode:
                product.barcode = vp.barcode
            # A link must carry a price: either the catalog item's own cost or a
            # manually entered one. Otherwise the resulting PO line would have no
            # cost, which is almost always a mistake.
            if s.unit_cost is None and vp.unit_cost is None:
                raise HTTPException(
                    status_code=400,
                    detail="Linked vendor item has no unit cost; enter a unit cost or choose a priced item.",
                )
            # Carry the catalog price onto the supplier link when the caller
            # didn't supply one, so restock/PO building always has a unit cost.
            if s.unit_cost is None:
                row.unit_cost = vp.unit_cost
        db.add(row)
        db.flush()
        supplier = db.get(Company, s.supplier_id)
        vp = db.get(VendorProduct, row.vendor_product_id) if row.vendor_product_id else None
        result.append(ProductSupplierRead(
            id=row.id,
            product_id=row.product_id,
            supplier_id=row.supplier_id,
            supplier_name=supplier.name if supplier else None,
            vendor_product_id=row.vendor_product_id,
            vendor_product=VendorProductLinkRead.model_validate(vp) if vp else None,
            is_primary=row.is_primary,
            lead_time_days=row.lead_time_days,
            unit_cost=row.unit_cost,
            notes=row.notes,
            created_at=row.created_at,
        ))

    if suppliers:
        primary = next((s for s in suppliers if s.is_primary), None)
        if primary:
            supplier = db.get(Company, primary.supplier_id)
            product.supplier_name = supplier.name if supplier else product.supplier_name
    else:
        product.supplier_name = None

    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "product", "action": "update", "id": product_id})
    return result


@router.post("/products/{product_id}/suppliers/{link_id}/reorder")
def reorder_product_supplier(
    product_id: int,
    link_id: int,
    body: ProductReorderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> dict:
    """Create a restock line for the product from its linked vendor catalog item.

    Adds the line to an existing draft/partial purchase order for the same vendor
    (when ``po_id`` is given and matches), or opens a new draft PO for that
    vendor when ``po_id`` is omitted.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    link = db.get(ProductSupplier, link_id)
    if link is None or link.product_id != product_id:
        raise HTTPException(status_code=404, detail="Supplier link not found")
    if not link.vendor_product_id:
        raise HTTPException(
            status_code=400, detail="Supplier link has no linked vendor catalog item"
        )
    vp = db.get(VendorProduct, link.vendor_product_id)
    if vp is None:
        raise HTTPException(status_code=404, detail="Vendor catalog item not found")
    vendor_id = vp.vendor_id
    if vendor_id is None:
        raise HTTPException(
            status_code=400, detail="Vendor catalog item has no supplier company"
        )

    qty = body.qty or product.min_order_qty or 1
    if qty <= 0:
        qty = 1

    extra = ManualPOItem(
        name=product.name,
        sku=vp.sku,
        qty=qty,
        unit_cost=float(vp.unit_cost) if vp.unit_cost is not None else None,
        currency=vp.currency,
        vendor_company_id=vendor_id,
        vendor_product_id=vp.id,
        product_id=product.id,
        is_restock=True,
    )

    if body.po_id is not None:
        po = db.get(PurchaseOrder, body.po_id)
        if po is None:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        if po.supplier_company_id != vendor_id:
            raise HTTPException(
                status_code=400,
                detail="Purchase order supplier does not match the vendor item's supplier",
            )
        if po.status not in OPEN_PO_STATUSES:
            raise HTTPException(
                status_code=400, detail="Can only reorder onto a draft or partial PO"
            )
        po = add_lines_to_po(db, po.id, [], extra_items=[extra])
    else:
        pos = build_purchase_orders(db, [], extra_items=[extra], include_restock=False)
        po = pos[0]

    line = next(
        (l for l in po.lines if l.product_id == product.id and l.is_restock), None
    )
    if line is None:
        raise HTTPException(
            status_code=400,
            detail="Restock line was not created for this product",
        )
    db.refresh(po)
    return {"po_id": po.id, "po_number": po.po_number, "line_id": line.id}
