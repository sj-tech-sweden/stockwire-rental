"""Inventory categories: tree, moves, translations and prefill."""

import json

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.inventory.category_models import give_default_model
from app.domain.inventory.inventory_rules import (
    _normalize_sibling_sort_orders,
    _validate_parent_assignment,
)
from app.domain.inventory.models import (
    CategoryTranslation,
    InventoryCategory,
    Product,
)
from app.domain.inventory.product_models import delete_stored, forget_models
from app.domain.inventory.schemas import (
    CategoryPrefill,
    CategoryTranslationCreate,
    CategoryTranslationRead,
    InventoryCategoryCreate,
    InventoryCategoryMove,
    InventoryCategoryRead,
    InventoryCategoryTreeRead,
    InventoryCategoryUpdate,
)
from app.domain.inventory.serializers import _build_category_tree
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.models import AppSetting
from app.domain.settings.schemas import DEFAULT_CATEGORY_PREFILL_PATHS

router = APIRouter(prefix="/inventory", tags=["inventory"], dependencies=[Depends(get_current_user)])


@router.get("/bootstrap")
def bootstrap_status() -> dict[str, str]:
    return {"module": "inventory", "status": "scaffolded"}


@router.get("/categories", response_model=list[InventoryCategoryRead])
def list_categories(db: Session = Depends(get_db)) -> list[InventoryCategory]:
    return list(
        db.scalars(
            select(InventoryCategory).order_by(
                InventoryCategory.parent_id,
                InventoryCategory.sort_order,
                InventoryCategory.name,
            )
        ).all()
    )


@router.get("/categories/tree", response_model=list[InventoryCategoryTreeRead])
def list_categories_tree(db: Session = Depends(get_db)) -> list[InventoryCategoryTreeRead]:
    categories = list(
        db.scalars(
            select(InventoryCategory).order_by(
                InventoryCategory.parent_id,
                InventoryCategory.sort_order,
                InventoryCategory.name,
            )
        ).all()
    )
    return _build_category_tree(categories)


@router.post("/categories", response_model=InventoryCategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: InventoryCategoryCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InventoryCategory:
    if payload.parent_id is not None:
        parent = db.get(InventoryCategory, payload.parent_id)
        if parent is None:
            raise HTTPException(status_code=404, detail="Parent category not found")

    category = InventoryCategory(**payload.model_dump())
    db.add(category)
    db.commit()
    db.refresh(category)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "create", "id": category.id})
    return category


@router.put("/categories/{category_id}", response_model=InventoryCategoryRead)
def update_category(
    category_id: int,
    payload: InventoryCategoryUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InventoryCategory:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    updates = payload.model_dump(exclude_unset=True)

    if "parent_id" in updates:
        parent_id = updates["parent_id"]
        _validate_parent_assignment(db, category, parent_id)

    for key, value in updates.items():
        setattr(category, key, value)

    db.commit()
    db.refresh(category)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})
    return category


@router.post("/categories/{category_id}/move", response_model=InventoryCategoryRead)
def move_category(
    category_id: int,
    payload: InventoryCategoryMove,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InventoryCategory:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    target_parent_id = payload.parent_id
    _validate_parent_assignment(db, category, target_parent_id)

    before_category = None
    if payload.before_id is not None:
        before_category = db.get(InventoryCategory, payload.before_id)
        if before_category is None:
            raise HTTPException(status_code=404, detail="before_id category not found")
        if before_category.parent_id != target_parent_id:
            raise HTTPException(status_code=400, detail="before_id must have the same parent as move target")

    old_parent_id = category.parent_id
    category.parent_id = target_parent_id

    sibling_query = (
        select(InventoryCategory)
        .where(InventoryCategory.parent_id == target_parent_id)
        .where(InventoryCategory.id != category.id)
        .order_by(InventoryCategory.sort_order, InventoryCategory.id)
    )
    siblings = list(db.scalars(sibling_query).all())

    insert_index = len(siblings)
    if before_category is not None:
        for i, sibling in enumerate(siblings):
            if sibling.id == before_category.id:
                insert_index = i
                break
    siblings.insert(insert_index, category)

    for idx, sibling in enumerate(siblings):
        sibling.sort_order = idx

    _normalize_sibling_sort_orders(db, old_parent_id)
    if old_parent_id != target_parent_id:
        _normalize_sibling_sort_orders(db, target_parent_id)

    db.commit()
    db.refresh(category)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "move", "id": category_id})
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> None:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    has_children = db.scalar(
        select(func.count()).select_from(InventoryCategory).where(InventoryCategory.parent_id == category_id)
    )
    if has_children and has_children > 0:
        raise HTTPException(status_code=409, detail="Category has children and cannot be deleted")

    products_using = db.scalar(
        select(func.count()).select_from(Product).where(Product.category_id == category_id)
    )
    if products_using and products_using > 0:
        raise HTTPException(status_code=409, detail="Category is used by products")

    retired = forget_models(db, "category", [category_id])
    db.delete(category)
    db.commit()
    delete_stored(retired)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "delete", "id": category_id})
    return None


@router.get("/categories/{category_id}/translations", response_model=list[CategoryTranslationRead])
def list_category_translations(
    category_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[CategoryTranslationRead]:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    translations = db.scalars(
        select(CategoryTranslation).where(CategoryTranslation.category_id == category_id)
    ).all()
    return [CategoryTranslationRead.model_validate(t) for t in translations]


@router.post("/categories/{category_id}/translations", response_model=CategoryTranslationRead, status_code=status.HTTP_201_CREATED)
def create_category_translation(
    category_id: int,
    payload: CategoryTranslationCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> CategoryTranslationRead:
    category = db.get(InventoryCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    existing = db.scalar(
        select(CategoryTranslation).where(
            CategoryTranslation.category_id == category_id,
            CategoryTranslation.locale == payload.locale,
        )
    )
    if existing:
        existing.name = payload.name
        db.commit()
        db.refresh(existing)
        emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})
        return CategoryTranslationRead.model_validate(existing)
    translation = CategoryTranslation(
        category_id=category_id,
        locale=payload.locale,
        name=payload.name,
    )
    db.add(translation)
    db.commit()
    db.refresh(translation)
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})
    return CategoryTranslationRead.model_validate(translation)


@router.delete("/categories/{category_id}/translations/{translation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category_translation(
    category_id: int,
    translation_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> None:
    translation = db.get(CategoryTranslation, translation_id)
    if translation is None or translation.category_id != category_id:
        raise HTTPException(status_code=404, detail="Translation not found")
    db.delete(translation)
    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "update", "id": category_id})


@router.post("/categories/prefill", response_model=list[InventoryCategoryRead])
def prefill_categories(
    payload: CategoryPrefill | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[InventoryCategory]:
    """Create the categories that are missing: the chosen ones, or else the saved suggestions.

    Suggested categories that are created get a 3D model for the warehouse view.
    """
    paths = _get_category_prefill_paths(db) if payload is None else payload.paths

    for path in paths:
        parent_id: int | None = None
        for depth, name in enumerate(path):
            existing = db.scalar(
                select(InventoryCategory)
                .where(InventoryCategory.parent_id == parent_id)
                .where(func.lower(InventoryCategory.name) == name.lower())
            )
            if existing is None:
                existing = InventoryCategory(name=name, parent_id=parent_id, sort_order=depth)
                db.add(existing)
                db.flush()
                give_default_model(db, existing)
            parent_id = existing.id

    db.commit()
    emit_realtime_event("inventory.updated", {"entity": "category", "action": "prefill", "id": None})
    return list_categories(db)


def _get_category_prefill_paths(db: Session) -> list[list[str]]:
    setting = db.scalar(select(AppSetting).where(AppSetting.key == "inventory.category_prefill_paths"))
    if setting is None or not setting.value_json:
        return [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]

    try:
        raw = json.loads(setting.value_json)
    except Exception:
        return [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]

    if not isinstance(raw, list):
        return [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]

    paths: list[list[str]] = []
    for item in raw:
        if not isinstance(item, list):
            continue
        parts = [str(part or "").strip() for part in item]
        parts = [part for part in parts if part]
        if parts:
            paths.append(parts)
    return paths or [path[:] for path in DEFAULT_CATEGORY_PREFILL_PATHS]
