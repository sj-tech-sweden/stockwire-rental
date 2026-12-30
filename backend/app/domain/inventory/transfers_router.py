"""Transfer orders between sites: plan, pack, send, receive."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor, require_warehouse
from app.domain.auth.models import User
from app.domain.inventory import bulk_stock, stock_owners, transfers
from app.domain.inventory.models import TRANSFER_STATUSES, Device, Product, TransferOrder, Zone
from app.domain.inventory.scan_lookup import AmbiguousScanCodeError, _find_device_by_scan_code
from app.domain.inventory.scan_errors import ScanError
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/transfers", tags=["transfers"], dependencies=[Depends(get_current_user)])


class TransferLineIn(BaseModel):
    product_id: int
    quantity: int = Field(ge=1)


class TransferCreate(BaseModel):
    from_site_id: int
    to_site_id: int
    notes: str | None = None
    lines: list[TransferLineIn] = Field(default_factory=list)


class TransferUpdate(BaseModel):
    notes: str | None = None
    lines: list[TransferLineIn] | None = None


class PackRequest(BaseModel):
    """A scan: a device by ``code`` (or ``device_id``), or ``product_id`` and ``quantity`` of bulk stock."""

    code: str | None = None
    device_id: int | None = None
    product_id: int | None = None
    quantity: int | None = Field(default=None, ge=1)
    zone_id: int | None = None
    zone_code: str | None = None
    # Whose bulk units; 0 is the product's own owner. Needed when several owners have some there.
    owner_crew_id: int | None = Field(default=None, ge=0)


class TransferLineRead(BaseModel):
    product_id: int
    product_name: str
    sku: str | None = None
    quantity: int
    packed_quantity: int
    received_quantity: int
    lost_quantity: int = 0


class TransferItemRead(BaseModel):
    id: int
    product_id: int
    device_id: int | None = None
    asset_tag: str | None = None
    # Whose the bulk units are, when units of the product have an owner of their own.
    owner_crew_id: int | None = None
    owner_name: str | None = None
    quantity: int
    received_quantity: int
    lost_quantity: int = 0
    from_zone_id: int | None = None
    to_zone_id: int | None = None
    packed_at: datetime | None = None
    received_at: datetime | None = None


class TransferRead(BaseModel):
    id: int
    code: str | None = None
    status: str
    from_site_id: int
    from_site_name: str
    to_site_id: int
    to_site_name: str
    notes: str | None = None
    created_at: datetime | None = None
    shipped_at: datetime | None = None
    received_at: datetime | None = None
    lines: list[TransferLineRead] = Field(default_factory=list)
    items: list[TransferItemRead] = Field(default_factory=list)


def _item_owners(db: Session, transfer: TransferOrder) -> dict[int, int | None]:
    """The owner to show for each item. Items of products that follow one owner have none."""
    bulk = [item for item in transfer.items if item.device_id is None]
    shown = stock_owners.products_with_owners(db, {item.product_id for item in bulk})
    return {
        item.id: stock_owners.real_owner(item.product, item.owner_crew_id) for item in bulk if item.product_id in shown
    }


def _read(db: Session, transfer: TransferOrder) -> TransferRead:
    owners = _item_owners(db, transfer)
    names = stock_owners.owner_names(db, owners.values())
    return TransferRead(
        id=transfer.id,
        code=transfer.code,
        status=transfer.status,
        from_site_id=transfer.from_site_id,
        from_site_name=transfer.from_site.name,
        to_site_id=transfer.to_site_id,
        to_site_name=transfer.to_site.name,
        notes=transfer.notes,
        created_at=transfer.created_at,
        shipped_at=transfer.shipped_at,
        received_at=transfer.received_at,
        lines=[
            TransferLineRead(
                product_id=line.product_id,
                product_name=line.product.name,
                sku=line.product.sku,
                quantity=line.quantity,
                packed_quantity=transfers.packed_quantity(transfer, line.product_id),
                received_quantity=transfers.received_quantity(transfer, line.product_id),
                lost_quantity=transfers.lost_quantity(transfer, line.product_id),
            )
            for line in transfer.lines
        ],
        items=[
            TransferItemRead(
                id=item.id,
                product_id=item.product_id,
                device_id=item.device_id,
                asset_tag=item.device.asset_tag if item.device is not None else None,
                owner_crew_id=owners.get(item.id),
                owner_name=names.get(owners.get(item.id)),
                quantity=item.quantity,
                received_quantity=item.received_quantity,
                lost_quantity=item.lost_quantity,
                from_zone_id=item.from_zone_id,
                to_zone_id=item.to_zone_id,
                packed_at=item.packed_at,
                received_at=item.received_at,
            )
            for item in transfer.items
        ],
    )


def _load(db: Session, transfer_id: int) -> TransferOrder:
    transfer = db.scalar(
        select(TransferOrder)
        .where(TransferOrder.id == transfer_id)
        .options(selectinload(TransferOrder.lines), selectinload(TransferOrder.items))
        .with_for_update()
    )
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    return transfer


def _done(db: Session, transfer: TransferOrder, action: str) -> TransferRead:
    db.commit()
    db.refresh(transfer)
    emit_realtime_event("inventory.updated", {"entity": "transfer", "action": action, "id": transfer.id})
    return _read(db, transfer)


def _device(db: Session, payload: PackRequest) -> Device:
    device = None
    if payload.device_id is not None:
        device = db.get(Device, payload.device_id)
    elif payload.code:
        try:
            device = _find_device_by_scan_code(db, payload.code)
        except AmbiguousScanCodeError as exc:
            raise ScanError(409, str(exc), "scan_code_ambiguous") from exc
    if device is None:
        raise ScanError(404, "Device not found", "device_not_found")
    # Lock the row: two transfers scanning one device queue up and the second sees its new status.
    db.refresh(device, with_for_update=True)
    return device


def _zone_id(db: Session, payload: PackRequest) -> int | None:
    if payload.zone_id is not None or not payload.zone_code:
        return payload.zone_id
    code = payload.zone_code.strip()
    zone = db.scalar(
        select(Zone).where((Zone.code == code) | (Zone.barcode == code) | (Zone.qr_code == code) | (Zone.rfid == code))
    )
    if zone is None:
        raise ScanError(404, "Location not found", "location_not_found")
    return zone.id


def _product(db: Session, payload: PackRequest) -> Product:
    # Locked, like every other change to the stock of a product.
    product = bulk_stock.lock_product(db, payload.product_id) if payload.product_id is not None else None
    if product is None:
        raise ScanError(404, "Product not found", "product_not_found")
    return product


@router.get("", response_model=list[TransferRead])
def list_transfers(
    status: str | None = Query(None),
    site_id: int | None = Query(None, description="Transfers sending from or going to this site"),
    db: Session = Depends(get_db),
) -> list[TransferRead]:
    if status is not None and status not in TRANSFER_STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of: {', '.join(TRANSFER_STATUSES)}")
    query = select(TransferOrder).order_by(TransferOrder.id.desc()).limit(500)
    if status:
        query = query.where(TransferOrder.status == status)
    if site_id is not None:
        query = query.where((TransferOrder.from_site_id == site_id) | (TransferOrder.to_site_id == site_id))
    return [_read(db, t) for t in db.scalars(query).all()]


@router.get("/{transfer_id}", response_model=TransferRead)
def get_transfer(transfer_id: int, db: Session = Depends(get_db)) -> TransferRead:
    return _read(db, _load(db, transfer_id))


@router.post("", response_model=TransferRead)
def create_transfer(
    payload: TransferCreate, db: Session = Depends(get_db), user: User = Depends(require_warehouse)
) -> TransferRead:
    transfer = transfers.create_transfer(
        db,
        from_site_id=payload.from_site_id,
        to_site_id=payload.to_site_id,
        lines=[(line.product_id, line.quantity) for line in payload.lines],
        notes=payload.notes,
        user_id=user.id,
    )
    return _done(db, transfer, "create")


@router.put("/{transfer_id}", response_model=TransferRead)
def update_transfer(
    transfer_id: int, payload: TransferUpdate, db: Session = Depends(get_db), _: User = Depends(require_warehouse)
) -> TransferRead:
    transfer = _load(db, transfer_id)
    updates = payload.model_dump(exclude_unset=True)
    if "notes" in updates:
        transfer.notes = (updates["notes"] or "").strip() or None
    if payload.lines is not None:
        transfers.set_lines(db, transfer, [(line.product_id, line.quantity) for line in payload.lines])
    return _done(db, transfer, "update")


@router.post("/{transfer_id}/pack", response_model=TransferRead)
def pack(
    transfer_id: int, payload: PackRequest, db: Session = Depends(get_db), user: User = Depends(require_warehouse)
) -> TransferRead:
    transfer = _load(db, transfer_id)
    if payload.product_id is not None and not payload.code and payload.device_id is None:
        transfers.pack_bulk(
            db, transfer, _product(db, payload), payload.quantity or 0, _zone_id(db, payload),
            owner=payload.owner_crew_id, user_id=user.id,
        )
    else:
        transfers.pack_device(db, transfer, _device(db, payload), user_id=user.id)
    return _done(db, transfer, "pack")


@router.post("/{transfer_id}/ship", response_model=TransferRead)
def ship(transfer_id: int, db: Session = Depends(get_db), _: User = Depends(require_warehouse)) -> TransferRead:
    transfer = _load(db, transfer_id)
    transfers.ship(db, transfer)
    return _done(db, transfer, "ship")


@router.post("/{transfer_id}/receive", response_model=TransferRead)
def receive(
    transfer_id: int, payload: PackRequest, db: Session = Depends(get_db), user: User = Depends(require_warehouse)
) -> TransferRead:
    transfer = _load(db, transfer_id)
    zone_id = _zone_id(db, payload)
    if payload.product_id is not None and not payload.code and payload.device_id is None:
        transfers.receive_bulk(
            db, transfer, _product(db, payload), payload.quantity or 0, zone_id,
            owner=payload.owner_crew_id, user_id=user.id,
        )
    else:
        transfers.receive_device(db, transfer, _device(db, payload), zone_id, user_id=user.id)
    return _done(db, transfer, "receive")


@router.post("/{transfer_id}/cancel", response_model=TransferRead)
def cancel(transfer_id: int, db: Session = Depends(get_db), user: User = Depends(require_editor)) -> TransferRead:
    transfer = _load(db, transfer_id)
    transfers.cancel(db, transfer, user_id=user.id)
    return _done(db, transfer, "cancel")


@router.post("/{transfer_id}/close-short", response_model=TransferRead)
def close_short(transfer_id: int, db: Session = Depends(get_db), user: User = Depends(require_editor)) -> TransferRead:
    transfer = _load(db, transfer_id)
    transfers.close_short(db, transfer, user_id=user.id)
    return _done(db, transfer, "close_short")
