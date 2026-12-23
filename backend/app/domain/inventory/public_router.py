import json
import re
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.pagination import PaginatedResponse, PaginationParams, paginate_query
from app.db.session import get_db
from app.domain.auth.deps import bearer, get_current_user
from app.domain.inventory.category_segment_translations import CATEGORY_SEGMENT_SV
from app.domain.inventory.mixer_spec import normalize_mixer_spec
from app.domain.inventory.models import (
    InventoryCategory,
    Product,
    ProductTypeTranslation,
)
from app.domain.inventory.schemas import PublicProductImage, PublicProductRead
from app.domain.inventory.stagebox_spec import normalize_device_class, normalize_stagebox_spec
from app.domain.inventory.video_spec import normalize_video_spec
from app.domain.settings.models import AppSetting
from app.domain.storage.models import AssetFile

router = APIRouter(prefix="/public", tags=["public"])
stockwire_router = APIRouter(prefix="/stockwire", tags=["stockwire"])

COMPANY_PROFILE_KEY = "company.profile"
PRODUCT_IMAGE_CATEGORY = "product-image"

_STAGEWIRE_POWER_INLETS = {"iec_c13", "attached_schuko", "powercon", "cee16", "other"}
_STAGEWIRE_SIGNALS = {"audio", "video", "dmx", "power", "data"}
_STAGEWIRE_DIRECTIONS = {"in", "out", "both"}
# Digital transports a stagebox / mixer digital link can carry. Mirrors the stagewire
# digital-connector vocabulary so connector-group protocols survive import intact.
_STAGEWIRE_DIGITAL_PROTOCOLS = frozenset(
    {"dsnake", "dante", "aes50", "avb", "madi"}
)

# Fallback labels so the endpoint works even before translations are seeded.
PRODUCT_TYPE_LABELS: dict[str, dict[str, str]] = {
    "equipment": {"en": "Equipment", "sv": "Utrustning"},
    "accessory": {"en": "Accessory", "sv": "Tillbehor"},
    "consumable": {"en": "Consumable", "sv": "Forbrukningsvara"},
    "case": {"en": "Case", "sv": "Lada"},
    "rental": {"en": "Rental", "sv": "Uthyrning"},
    "bundle": {"en": "Bundle", "sv": "Paket"},
    "crew": {"en": "Crew", "sv": "Personal"},
}


def _parse_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        result = Decimal(text)
        if not result.is_finite():
            return None
        return result
    except (InvalidOperation, ValueError):
        return None


def _resolve_locale(db: Session, requested: str | None) -> str:
    """Resolve the response locale: explicit param > company default > 'en'."""
    if requested and requested.strip():
        return requested.strip().lower()[:5]
    setting = db.execute(
        select(AppSetting).where(AppSetting.key == COMPANY_PROFILE_KEY)
    ).scalar_one_or_none()
    if setting and setting.value_json:
        try:
            data = json.loads(setting.value_json)
        except Exception:
            data = None
        if isinstance(data, dict):
            lang = data.get("default_language")
            if isinstance(lang, str) and lang.strip():
                return lang.strip().lower()[:5]
    return "en"


def _canonicalize_segment(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower().replace("_", " ").replace("-", " ")).strip()


def _static_category_label(segment: str, locale: str) -> str | None:
    """Static fallback matching the frontend's prefill dictionary.

    Only Swedish is bundled in the backend; for other locales we rely on the
    database translations or the category's base name.
    """
    if locale and locale.startswith("sv"):
        return CATEGORY_SEGMENT_SV.get(_canonicalize_segment(segment))
    return None


def _translate_single_category(node: InventoryCategory, locale: str) -> str:
    exact: str | None = None
    fallback_en: str | None = None
    for tr in node.translations:
        if tr.locale == locale:
            exact = tr.name
            break
        if tr.locale == "en":
            fallback_en = tr.name
    return exact or fallback_en or _static_category_label(node.name, locale) or node.name


def _translate_free_text_category(value: str | None, locale: str) -> str:
    """Translate a legacy free-text category path (e.g. 'Cable > Power > 32A').

    Each segment is localized via the static dictionary when available; unknown
    segments are left as-is, mirroring the web UI's translatePrefillCategoryLine.
    """
    if not value:
        return ""
    segments = [seg.strip() for seg in str(value).split(">")]
    translated: list[str] = []
    for seg in segments:
        if not seg:
            continue
        label = _static_category_label(seg, locale)
        translated.append(label if label else seg)
    return " > ".join(translated)


def _translate_category_path(
    product: Product, locale: str, categories_by_id: dict[int, InventoryCategory]
) -> str:
    """Return the product's full category breadcrumb (root -> leaf), each segment
    translated for the requested locale."""
    if product.category_id is None or product.category_id not in categories_by_id:
        return _translate_free_text_category(product.category, locale)

    segments: list[str] = []
    seen: set[int] = set()
    node = categories_by_id.get(product.category_id)
    while node is not None and node.id not in seen:
        seen.add(node.id)
        segments.append(_translate_single_category(node, locale))
        node = categories_by_id.get(node.parent_id) if node.parent_id is not None else None
    segments.reverse()
    return " / ".join(segments)


def _load_product_type_translations(
    db: Session, product_types: list[str], locale: str
) -> dict[tuple[str, str], str]:
    """Load (product_type, locale) -> label rows for the requested locale and English."""
    if not product_types:
        return {}
    rows = db.execute(
        select(ProductTypeTranslation).where(
            ProductTypeTranslation.product_type.in_(product_types),
            ProductTypeTranslation.locale.in_([locale, "en"]),
        )
    ).scalars().all()
    return {(r.product_type, r.locale): r.label for r in rows}


def _translate_product_type(
    product_type: str,
    locale: str,
    translations: dict[tuple[str, str], str],
) -> str:
    return (
        translations.get((product_type, locale))
        or translations.get((product_type, "en"))
        or PRODUCT_TYPE_LABELS.get(product_type, {}).get(locale)
        or PRODUCT_TYPE_LABELS.get(product_type, {}).get("en")
        or product_type
    )


def _load_product_images(db: Session, product_ids: list[int]) -> dict[int, list[AssetFile]]:
    if not product_ids:
        return {}
    rows = db.execute(
        select(AssetFile).where(
            AssetFile.entity_type == "product",
            AssetFile.entity_id.in_(product_ids),
            AssetFile.category == PRODUCT_IMAGE_CATEGORY,
            AssetFile.is_deleted.is_(False),
        )
    ).scalars().all()
    grouped: dict[int, list[AssetFile]] = {}
    for row in rows:
        grouped.setdefault(row.entity_id, []).append(row)
    return grouped


def _load_categories(db: Session) -> dict[int, InventoryCategory]:
    rows = db.execute(
        select(InventoryCategory).options(selectinload(InventoryCategory.translations))
    ).scalars().all()
    return {row.id: row for row in rows}


def _to_image(item: AssetFile) -> PublicProductImage:
    return PublicProductImage(
        id=item.id,
        url=f"/api/v1/storage/public/product-image/{item.id}",
        content_type=item.content_type,
        original_filename=item.original_filename,
    )


def _product_to_public(
    product: Product,
    locale: str,
    images: list[AssetFile],
    type_translations: dict[tuple[str, str], str],
    categories_by_id: dict[int, InventoryCategory],
) -> PublicProductRead:
    return PublicProductRead(
        id=product.id,
        sku=product.sku,
        name=product.name,
        category=_translate_category_path(product, locale, categories_by_id),
        brand=product.brand,
        product_type=_translate_product_type(product.product_type, locale, type_translations),
        daily_rate=product.daily_rate,
        rental_price=product.rental_price,
        weight_kg=product.weight_kg,
        height_cm=product.height_cm,
        width_cm=product.width_cm,
        depth_cm=product.depth_cm,
        images=[_to_image(img) for img in images],
    )


def _coerce_int(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric >= 0 else 0


def _coerce_float(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize_stagewire_connector_groups(specs: object) -> list[dict[str, object]]:
    if specs is None:
        return []
    if isinstance(specs, list):
        specs_obj = {"connectors": specs}
    elif isinstance(specs, dict):
        specs_obj = specs
    else:
        return []

    raw_groups = specs_obj.get("connectors")
    if raw_groups is None:
        return []
    if isinstance(raw_groups, list):
        entries = raw_groups
    else:
        entries = [raw_groups]

    groups: list[dict[str, object]] = []
    for entry in entries:
        if isinstance(entry, str):
            entry = {"connector": entry}
        if not isinstance(entry, dict):
            continue
        connector = str(entry.get("connector") or "").strip().lower()
        if not connector:
            continue
        direction = str(entry.get("direction") or "").strip().lower()
        if direction not in _STAGEWIRE_DIRECTIONS:
            direction = "both"
        raw_count = entry.get("count", 1)
        count = _coerce_int(raw_count)
        if count is None or count < 1:
            count = 1
        signal = str(entry.get("signal") or "").strip().lower()
        if signal not in _STAGEWIRE_SIGNALS:
            signal = None
        normalized = {"connector": connector, "direction": direction, "count": count}
        if signal is not None:
            normalized["signal"] = signal
        # Preserve an explicit digital-transport protocol on the connector group (e.g.
        # a dSnake/Dante link) rather than inferring it from the connector name alone.
        # Lenient: any non-empty string is carried through so vendor-specific protocols
        # are not silently dropped.
        protocol = entry.get("protocol")
        if isinstance(protocol, str) and protocol.strip():
            norm_protocol = protocol.strip().lower()
            if norm_protocol in _STAGEWIRE_DIGITAL_PROTOCOLS:
                normalized["protocol"] = norm_protocol
        groups.append(normalized)
    return groups


def _normalize_stagewire_power_inlet(specs: object) -> str:
    if not isinstance(specs, dict):
        return "iec_c13"
    value = str(specs.get("power_inlet") or "").strip().lower()
    if value not in _STAGEWIRE_POWER_INLETS:
        return "iec_c13"
    return value


def _normalize_stagewire_inputs(specs: object) -> int | None:
    if not isinstance(specs, dict):
        return None
    for key in ("inputs", "sb_inputs"):
        value = _coerce_int(specs.get(key))
        if value is not None:
            return value
    return None


def _normalize_stagewire_outputs(specs: object) -> int | None:
    if not isinstance(specs, dict):
        return None
    for key in ("outputs", "sb_outputs"):
        value = _coerce_int(specs.get(key))
        if value is not None:
            return value
    return None


def _normalize_stagewire_mixer(specs: object) -> dict | None:
    """Surface the optional structured ``specs.mixer`` block for digital consoles.

    Returns a clean dict, or ``None`` when the product has no (valid) mixer block.
    """
    if not isinstance(specs, dict):
        return None
    return normalize_mixer_spec(specs)


def _normalize_stagewire_stagebox(specs: object) -> dict | None:
    """Surface the optional structured ``specs.stagebox`` digital-I/O block.

    Returns a clean dict, or ``None`` when the product has no (valid) stagebox block.
    """
    if not isinstance(specs, dict):
        return None
    return normalize_stagebox_spec(specs)


def _normalize_stagewire_video(specs: object) -> dict | None:
    """Surface the optional structured ``specs.video`` block for video devices.

    Returns a clean dict, or ``None`` when the product has no (valid) video block.
    """
    if not isinstance(specs, dict):
        return None
    return normalize_video_spec(specs)


@router.get("/products", response_model=PaginatedResponse[PublicProductRead])
def list_public_products(
    db: Session = Depends(get_db),
    pagination: PaginationParams = Depends(),
    q: str | None = Query(None, description="Search by name, SKU, or brand"),
    category: str | None = Query(None, description="Filter by category"),
    locale: str | None = Query(None, description="Response language code, e.g. 'en' or 'sv'"),
    min_daily_rate: str | None = Query(None, description="Minimum daily rate"),
    max_daily_rate: str | None = Query(None, description="Maximum daily rate"),
    min_rental_price: str | None = Query(None, description="Minimum rental price"),
    max_rental_price: str | None = Query(None, description="Maximum rental price"),
) -> PaginatedResponse[PublicProductRead]:
    stmt = select(Product).where(Product.is_public.is_(True))

    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            Product.name.ilike(pattern) | Product.sku.ilike(pattern) | Product.brand.ilike(pattern)
        )

    if category:
        stmt = stmt.where(Product.category == category.strip())

    min_dr = _parse_decimal(min_daily_rate)
    if min_dr is not None:
        stmt = stmt.where(Product.daily_rate >= min_dr)

    max_dr = _parse_decimal(max_daily_rate)
    if max_dr is not None:
        stmt = stmt.where(Product.daily_rate <= max_dr)

    min_rp = _parse_decimal(min_rental_price)
    if min_rp is not None:
        stmt = stmt.where(Product.rental_price >= min_rp)

    max_rp = _parse_decimal(max_rental_price)
    if max_rp is not None:
        stmt = stmt.where(Product.rental_price <= max_rp)

    stmt = stmt.order_by(Product.name, Product.id)

    products, total = paginate_query(db, stmt, pagination.skip, pagination.limit)
    resolved_locale = _resolve_locale(db, locale)
    type_translations = _load_product_type_translations(
        db, [p.product_type for p in products], resolved_locale
    )
    categories_by_id = _load_categories(db)
    images_by_id = _load_product_images(db, [p.id for p in products])
    items = [
        _product_to_public(
            p, resolved_locale, images_by_id.get(p.id, []), type_translations, categories_by_id
        )
        for p in products
    ]

    return PaginatedResponse(
        items=items,
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
        has_more=(pagination.skip + pagination.limit) < total,
    )


@router.get("/products/{product_id}", response_model=PublicProductRead)
def get_public_product(
    product_id: int,
    db: Session = Depends(get_db),
    locale: str | None = Query(None, description="Response language code, e.g. 'en' or 'sv'"),
) -> PublicProductRead:
    product = db.get(Product, product_id)
    if product is None or not product.is_public:
        raise HTTPException(status_code=404, detail="Product not found")
    resolved_locale = _resolve_locale(db, locale)
    type_translations = _load_product_type_translations(
        db, [product.product_type], resolved_locale
    )
    categories_by_id = _load_categories(db)
    images = _load_product_images(db, [product.id]).get(product.id, [])
    return _product_to_public(
        product, resolved_locale, images, type_translations, categories_by_id
    )


def _is_signed_in(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> bool:
    """Whether the caller sent a valid token or API key. Not having one is fine here."""
    try:
        get_current_user(request, creds, db)
    except HTTPException:
        return False
    return True


def _product_with_specs(
    product_id: int, db: Session = Depends(get_db), signed_in: bool = Depends(_is_signed_in)
) -> Product:
    """The product, unless it isn't public and nobody is signed in."""
    product = db.get(Product, product_id)
    if product is None or not (product.is_public or signed_in):
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@stockwire_router.get("/products/{product_id}/device-specs")
def get_stagewire_device_specs(product: Product = Depends(_product_with_specs)) -> dict[str, object]:

    specs = product.specs if isinstance(product.specs, dict) else {}
    if isinstance(product.specs, list):
        specs = {"connectors": product.specs}

    connector_groups = _normalize_stagewire_connector_groups(specs)
    if not connector_groups and isinstance(product.specs, list):
        connector_groups = _normalize_stagewire_connector_groups({"connectors": product.specs})

    return {
        "connector_groups": connector_groups,
        "power_inlet": _normalize_stagewire_power_inlet(specs),
        "inputs": _normalize_stagewire_inputs(specs),
        "outputs": _normalize_stagewire_outputs(specs),
        "mixer": _normalize_stagewire_mixer(specs),
        "stagebox": _normalize_stagewire_stagebox(specs),
        # what kind of device this is (stagebox / mixer / personal_monitor), so stagewire need not
        # guess from the product name; None when the product does not say
        "device_class": normalize_device_class(specs),
        "weight_kg": _coerce_float(product.weight_kg),
        "power_watts": _coerce_float(product.power_consumption_watts),
    }


# Registered on both the public product API (the documented Stagewire entry point)
# and the stockwire namespace next to device-specs, with identical payloads. Products that
# aren't public need a signed-in user or an API key.
@router.get("/products/{product_id}/video-specs")
@stockwire_router.get("/products/{product_id}/video-specs")
def get_video_specs(
    product: Product = Depends(_product_with_specs),  # noqa: B008 - FastAPI DI pattern
) -> dict[str, object]:
    """Return the normalized ``specs.video`` block plus its role.

    The response is flat (mirroring device-specs) and also carries the same data
    under ``video`` so callers can consume the nested shape used in Product.specs.
    """
    specs = product.specs if isinstance(product.specs, dict) else {}
    video = _normalize_stagewire_video(specs) or {}
    return {"role": video.get("role"), "video": video, **video}
