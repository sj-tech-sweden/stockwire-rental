"""Keeping stored 3D model files in step with what uses them."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.models import ProductModel
from app.domain.storage.models import AssetFile
from app.domain.storage.service import StorageService

logger = logging.getLogger(__name__)


def retire_file(db: Session, row: ProductModel) -> str | None:
    """Detach the uploaded file from the row. Returns its storage key, to delete after the commit."""
    file = db.get(AssetFile, row.file_id) if row.file_id else None
    row.file_id = None
    row.triangles = None
    if file is None or file.is_deleted:
        return None
    file.is_deleted = True
    return file.storage_key


def forget_models(db: Session, scope: str, refs: Iterable[int]) -> list[str | None]:
    """Remove the models of things being deleted. Pass the result to delete_stored after the commit."""
    wanted = [str(ref) for ref in refs]
    if not wanted:
        return []
    keys = []
    for row in db.scalars(select(ProductModel).where(ProductModel.scope == scope, ProductModel.ref.in_(wanted))).all():
        keys.append(retire_file(db, row))
        db.delete(row)
    return keys


def choose_for_products(db: Session, product_ids: Iterable[int], base_model: str | None) -> list[str | None]:
    """Draw the products with a model that comes with the app, or with None as their category or type says.

    Pass the result to delete_stored after the commit.
    """
    if base_model is None:
        return forget_models(db, "product", product_ids)
    refs = [str(product_id) for product_id in product_ids]
    rows = db.scalars(select(ProductModel).where(ProductModel.scope == "product", ProductModel.ref.in_(refs))).all()
    current = {row.ref: row for row in rows}
    keys = []
    for ref in refs:
        row = current.get(ref)
        if row is None:
            db.add(ProductModel(scope="product", ref=ref, base_model=base_model))
        elif row.base_model != base_model:  # one that has it already keeps how it is turned
            keys.append(retire_file(db, row))
            row.base_model = base_model
            row.fit = "contain"
            row.turn = 0
            row.color = None
    return keys


def delete_stored(keys: Iterable[str | None]) -> None:
    """Delete stored files nothing points at any more. The change is already saved, so a failure is only logged."""
    for key in keys:
        if not key:
            continue
        try:
            StorageService().delete(storage_key=key)
        except Exception:
            logger.warning("Could not delete the stored 3D model %s", key, exc_info=True)
