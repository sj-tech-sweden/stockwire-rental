"""Inventory options: location types, category prefill paths and product defaults."""

import json

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.inventory.models import Zone
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.schemas import (
    DEFAULT_BRAND_LINKS,
    DEFAULT_BRAND_MANUFACTURER_MAP,
    DEFAULT_BRAND_OPTIONS,
    DEFAULT_CATEGORY_PREFILL_PATHS,
    DEFAULT_LOCATION_TYPES,
    DEFAULT_MANUFACTURER_LINKS,
    DEFAULT_MANUFACTURER_OPTIONS,
    CategoryPrefillPathsRead,
    CategoryPrefillPathsUpdate,
    LocationTypeOptionsRead,
    LocationTypeOptionsUpdate,
    ProductDefaultsRead,
    ProductDefaultsUpdate,
)
from app.domain.settings.store import (
    CATEGORY_PREFILL_PATHS_KEY,
    LOCATION_TYPES_KEY,
    PRODUCT_DEFAULTS_KEY,
    _get_or_create_setting,
    _merge_unique_lower,
    _normalize_brand_manufacturer_map,
    _normalize_category_paths,
    _normalize_default_option,
    _normalize_links,
    _normalize_options_keep_case,
    _normalize_options_lower,
    _parse_nested_string_list,
    _parse_product_defaults,
    _parse_string_list,
)

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])



@router.get("/location-types", response_model=LocationTypeOptionsRead)
def get_location_types(db: Session = Depends(get_db)) -> LocationTypeOptionsRead:
    setting = _get_or_create_setting(db, LOCATION_TYPES_KEY, DEFAULT_LOCATION_TYPES)
    configured_options = _normalize_options_lower(_parse_string_list(setting.value_json, DEFAULT_LOCATION_TYPES))
    used_zone_types = _get_used_zone_types(db)
    options = _merge_unique_lower(configured_options, used_zone_types)
    return LocationTypeOptionsRead(options=options)


@router.put("/location-types", response_model=LocationTypeOptionsRead)
def update_location_types(
    payload: LocationTypeOptionsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> LocationTypeOptionsRead:
    setting = _get_or_create_setting(db, LOCATION_TYPES_KEY, DEFAULT_LOCATION_TYPES)
    options = _normalize_options_lower(payload.options)
    setting.value_json = json.dumps(options)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "location_types", "action": "update", "id": None})
    return LocationTypeOptionsRead(options=options)


@router.get("/category-prefill", response_model=CategoryPrefillPathsRead)
def get_category_prefill_paths(db: Session = Depends(get_db)) -> CategoryPrefillPathsRead:
    setting = _get_or_create_setting(db, CATEGORY_PREFILL_PATHS_KEY, DEFAULT_CATEGORY_PREFILL_PATHS)
    paths = _normalize_category_paths(_parse_nested_string_list(setting.value_json, DEFAULT_CATEGORY_PREFILL_PATHS))
    return CategoryPrefillPathsRead(paths=paths)


@router.put("/category-prefill", response_model=CategoryPrefillPathsRead)
def update_category_prefill_paths(
    payload: CategoryPrefillPathsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> CategoryPrefillPathsRead:
    setting = _get_or_create_setting(db, CATEGORY_PREFILL_PATHS_KEY, DEFAULT_CATEGORY_PREFILL_PATHS)
    paths = _normalize_category_paths(payload.paths)
    setting.value_json = json.dumps(paths)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "category_prefill", "action": "update", "id": None})
    return CategoryPrefillPathsRead(paths=paths)


@router.get("/product-defaults", response_model=ProductDefaultsRead)
def get_product_defaults(db: Session = Depends(get_db)) -> ProductDefaultsRead:
    setting = _get_or_create_setting(
        db,
        PRODUCT_DEFAULTS_KEY,
        {
            "brand_options": DEFAULT_BRAND_OPTIONS,
            "manufacturer_options": DEFAULT_MANUFACTURER_OPTIONS,
            "default_brand": DEFAULT_BRAND_OPTIONS[0],
            "default_manufacturer": DEFAULT_MANUFACTURER_OPTIONS[0],
            "brand_manufacturer_map": DEFAULT_BRAND_MANUFACTURER_MAP,
            "brand_links": DEFAULT_BRAND_LINKS,
            "manufacturer_links": DEFAULT_MANUFACTURER_LINKS,
        },
    )
    data = _parse_product_defaults(setting.value_json)
    return ProductDefaultsRead(**data)


@router.put("/product-defaults", response_model=ProductDefaultsRead)
def update_product_defaults(
    payload: ProductDefaultsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> ProductDefaultsRead:
    setting = _get_or_create_setting(
        db,
        PRODUCT_DEFAULTS_KEY,
        {
            "brand_options": DEFAULT_BRAND_OPTIONS,
            "manufacturer_options": DEFAULT_MANUFACTURER_OPTIONS,
            "default_brand": DEFAULT_BRAND_OPTIONS[0],
            "default_manufacturer": DEFAULT_MANUFACTURER_OPTIONS[0],
            "brand_manufacturer_map": DEFAULT_BRAND_MANUFACTURER_MAP,
            "brand_links": DEFAULT_BRAND_LINKS,
            "manufacturer_links": DEFAULT_MANUFACTURER_LINKS,
        },
    )

    brand_options = _normalize_options_keep_case(payload.brand_options, DEFAULT_BRAND_OPTIONS)
    manufacturer_options = _normalize_options_keep_case(payload.manufacturer_options, DEFAULT_MANUFACTURER_OPTIONS)
    default_brand = _normalize_default_option(payload.default_brand, brand_options)
    default_manufacturer = _normalize_default_option(payload.default_manufacturer, manufacturer_options)
    brand_manufacturer_map = _normalize_brand_manufacturer_map(payload.brand_manufacturer_map, brand_options, manufacturer_options)
    brand_links = _normalize_links(payload.brand_links, brand_options)
    manufacturer_links = _normalize_links(payload.manufacturer_links, manufacturer_options)

    data = {
        "brand_options": brand_options,
        "manufacturer_options": manufacturer_options,
        "default_brand": default_brand,
        "default_manufacturer": default_manufacturer,
        "brand_manufacturer_map": brand_manufacturer_map,
        "brand_links": brand_links,
        "manufacturer_links": manufacturer_links,
    }

    setting.value_json = json.dumps(data)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "product_defaults", "action": "update", "id": None})
    return ProductDefaultsRead(**data)


def _get_used_zone_types(db: Session) -> list[str]:
    rows = db.scalars(select(Zone.zone_type)).all()
    normalized: list[str] = []
    seen: set[str] = set()
    for row in rows:
        value = str(row or "").strip().lower()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized
