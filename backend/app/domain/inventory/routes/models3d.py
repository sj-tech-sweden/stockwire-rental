"""3D models for the warehouse view: which model a product, category or product type is drawn with."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user
from app.domain.auth.models import User
from app.domain.inventory.model_files import MAX_BYTES, ModelProblem, inspect_model
from app.domain.inventory.models import InventoryCategory, Product, ProductModel
from app.domain.inventory.product_models import delete_stored, retire_file
from app.domain.realtime.events import emit_realtime_event
from app.domain.storage.models import AssetFile
from app.domain.storage.service import StorageService

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])

Scope = Literal["product", "category", "product_type"]
Fit = Literal["contain", "stretch"]
Turn = Literal[0, 90, 180, 270]
PRODUCT_TYPES = {"equipment", "accessory", "consumable", "case", "bundle"}


class ProductModelWrite(BaseModel):
    """A model that comes with the app, or (without ``base_model``) new settings for the uploaded one."""

    base_model: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,40}$")
    fit: Fit = "contain"
    turn: Turn = 0
    # Of the model's cloth or lacquer. Left out, the same model keeps the one it has.
    color: str | None = Field(default=None, pattern=r"^#[0-9a-f]{6}$")


class ProductModelRead(BaseModel):
    scope: Scope
    ref: str
    source: Literal["base", "file"]
    base_model: str | None = None
    file_id: int | None = None
    file_name: str | None = None
    size_bytes: int | None = None
    triangles: int | None = None
    fit: Fit
    turn: Turn
    color: str | None = None
    updated_at: datetime | None = None


def _read(row: ProductModel, file: AssetFile | None) -> ProductModelRead:
    return ProductModelRead(
        scope=row.scope,
        ref=row.ref,
        source="file" if row.file_id else "base",
        base_model=row.base_model,
        file_id=row.file_id,
        file_name=file.original_filename if file else None,
        size_bytes=file.size_bytes if file else None,
        triangles=row.triangles,
        fit=row.fit,
        turn=row.turn,
        color=row.color,
        updated_at=row.updated_at,
    )


def _allow(user: User, scope: str) -> None:
    """Whoever may edit the thing may choose its model: managers products, administrators the rest."""
    allowed = {"admin", "manager"} if scope == "product" else {"admin"}
    if not user or user.role not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to change this 3D model")


def _target(db: Session, scope: str, ref: str) -> str:
    """The ref as it is stored, once what it points at is known to exist."""
    if scope == "product_type":
        if ref not in PRODUCT_TYPES:
            raise HTTPException(status_code=404, detail="Unknown product type")
        return ref
    if not (ref.isascii() and ref.isdigit() and len(ref) < 10):
        raise HTTPException(status_code=404, detail="Not found")
    if db.get(Product if scope == "product" else InventoryCategory, int(ref)) is None:
        raise HTTPException(status_code=404, detail="Product not found" if scope == "product" else "Category not found")
    return str(int(ref))


def _find(db: Session, scope: str, ref: str) -> ProductModel | None:
    return db.scalar(select(ProductModel).where(ProductModel.scope == scope, ProductModel.ref == ref))


def _save(db: Session, *, commit: bool = True) -> None:
    try:
        db.commit() if commit else db.flush()
    except IntegrityError:  # two people chose the first model for the same thing at once
        db.rollback()
        raise HTTPException(status_code=409, detail="Someone else just changed this 3D model, try again") from None


def _changed(action: str, scope: str, ref: str) -> None:
    emit_realtime_event("inventory.updated", {"entity": "product_model", "action": action, "scope": scope, "ref": ref})


@router.get("/models", response_model=list[ProductModelRead])
def list_product_models(db: Session = Depends(get_db)) -> list[ProductModelRead]:
    rows = db.execute(
        select(ProductModel, AssetFile)
        .outerjoin(AssetFile, AssetFile.id == ProductModel.file_id)
        .order_by(ProductModel.scope, ProductModel.id)
    ).all()
    return [_read(row, file) for row, file in rows]


@router.put("/models/{scope}/{ref}", response_model=ProductModelRead)
def set_product_model(
    scope: Scope,
    ref: str,
    payload: ProductModelWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ProductModelRead:
    _allow(user, scope)
    ref = _target(db, scope, ref)
    row = _find(db, scope, ref)
    retired = None
    if payload.base_model is None:
        if row is None or row.file_id is None:
            raise HTTPException(status_code=400, detail="There is no uploaded model to change")
    else:
        if row is None:
            row = ProductModel(scope=scope, ref=ref)
            db.add(row)
        retired = retire_file(db, row)
        if "color" in payload.model_fields_set or row.base_model != payload.base_model:
            row.color = payload.color
        row.base_model = payload.base_model
    row.fit = payload.fit
    row.turn = payload.turn
    _save(db)
    delete_stored([retired])
    db.refresh(row)
    _changed("set", scope, ref)
    return _read(row, db.get(AssetFile, row.file_id) if row.file_id else None)


@router.post("/models/{scope}/{ref}/file", response_model=ProductModelRead)
async def upload_product_model(
    scope: Scope,
    ref: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ProductModelRead:
    """Check and store a .glb file and draw the product, category or type with it."""
    _allow(user, scope)
    ref = _target(db, scope, ref)
    payload = await file.read(MAX_BYTES + 1)
    try:
        info = inspect_model(payload)
    except ModelProblem as problem:
        raise HTTPException(status_code=422, detail={"code": problem.code, "message": problem.message}) from None

    row = _find(db, scope, ref)
    if row is None:
        row = ProductModel(scope=scope, ref=ref)
        db.add(row)
    retired = retire_file(db, row)

    name = (file.filename or "model.glb")[-255:]
    storage = StorageService()
    key, stored_name = storage.make_storage_key(entity_type="product_model", category="glb", original_filename="model.glb")
    storage.save_bytes(storage_key=key, payload=payload, content_type="model/gltf-binary")
    try:
        asset = AssetFile(
            entity_type="product_model",
            category="glb",
            original_filename=name,
            stored_filename=stored_name,
            content_type="model/gltf-binary",
            size_bytes=len(payload),
            storage_backend=storage.backend,
            storage_key=key,
            created_by_user_id=user.id,
        )
        db.add(asset)
        _save(db, commit=False)  # for its id
        row.base_model = None
        row.color = None
        row.file_id = asset.id
        row.triangles = info.triangles
        _save(db)
    except Exception:
        db.rollback()
        storage.delete(storage_key=key)  # nothing points at it
        raise
    delete_stored([retired])
    db.refresh(row)
    _changed("set", scope, ref)
    return _read(row, asset)


@router.delete("/models/{scope}/{ref}", status_code=status.HTTP_204_NO_CONTENT)
def remove_product_model(
    scope: Scope,
    ref: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    """Back to what applies without it. Removing what is not there is fine, so a queued offline removal can repeat."""
    _allow(user, scope)
    row = _find(db, scope, ref)
    if row is not None:
        retired = retire_file(db, row)
        db.delete(row)
        db.commit()
        delete_stored([retired])
        _changed("delete", scope, ref)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
