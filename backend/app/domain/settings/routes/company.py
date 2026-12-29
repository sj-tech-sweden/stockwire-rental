"""Company profile and label templates."""

import json

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.db.clock import utcnow
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin, require_editor, require_warehouse
from app.domain.auth.models import User
from app.domain.history.service import (
    AutoSaveMeta,
    get_autosave_meta,
    record_change,
)
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.schemas import (
    LabelTemplateCanvas,
    LabelTemplateElement,
    LabelTemplateRead,
    LabelTemplateUpsert,
)
from app.domain.settings.store import (
    COMPANY_PROFILE_KEY,
    LABEL_TEMPLATES_KEY,
    _get_or_create_setting,
    _parse_label_templates,
)
from app.domain.storage.models import AssetFile
from app.domain.storage.schemas import CompanyProfileRead, CompanyProfileUpdate

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])


@router.get("/company-profile", response_model=CompanyProfileRead)
def get_company_profile(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> CompanyProfileRead:
    setting = _get_or_create_setting(
        db,
        COMPANY_PROFILE_KEY,
        {
            "company_name": None,
            "default_language": "en",
            "logo_file_id": None,
            "logo_light_wide_file_id": None,
            "logo_light_small_file_id": None,
            "logo_dark_wide_file_id": None,
            "logo_dark_small_file_id": None,
            "currency": "SEK",
            "vat_number": None,
            "address_line1": None,
            "address_line2": None,
            "postal_code": None,
            "city": None,
            "country": None,
            "default_country": None,
            "contact_email": None,
            "contact_phone": None,
            "website": None,
        },
    )
    try:
        parsed = json.loads(setting.value_json or "{}")
    except Exception:
        parsed = {}

    company_name = parsed.get("company_name") if isinstance(parsed, dict) else None
    def resolve_logo_field(field_name: str) -> tuple[int | None, str | None]:
        file_id = parsed.get(field_name) if isinstance(parsed, dict) else None
        if not isinstance(file_id, int) or file_id <= 0:
            return None, None
        logo_file = db.get(AssetFile, file_id)
        if not logo_file or logo_file.is_deleted:
            return None, None
        return file_id, f"/api/v1/storage/files/{logo_file.id}/download"

    logo_file_id, logo_url = resolve_logo_field("logo_file_id")
    logo_light_wide_file_id, logo_light_wide_url = resolve_logo_field("logo_light_wide_file_id")
    logo_light_small_file_id, logo_light_small_url = resolve_logo_field("logo_light_small_file_id")
    logo_dark_wide_file_id, logo_dark_wide_url = resolve_logo_field("logo_dark_wide_file_id")
    logo_dark_small_file_id, logo_dark_small_url = resolve_logo_field("logo_dark_small_file_id")

    return CompanyProfileRead(
        company_name=company_name,
        default_language=(parsed.get("default_language") if isinstance(parsed, dict) else None) or "en",
        logo_file_id=logo_file_id,
        logo_url=logo_url,
        logo_light_wide_file_id=logo_light_wide_file_id,
        logo_light_wide_url=logo_light_wide_url,
        logo_light_small_file_id=logo_light_small_file_id,
        logo_light_small_url=logo_light_small_url,
        logo_dark_wide_file_id=logo_dark_wide_file_id,
        logo_dark_wide_url=logo_dark_wide_url,
        logo_dark_small_file_id=logo_dark_small_file_id,
        logo_dark_small_url=logo_dark_small_url,
        currency=parsed.get("currency") if isinstance(parsed, dict) else None,
        vat_number=parsed.get("vat_number") if isinstance(parsed, dict) else None,
        address_line1=parsed.get("address_line1") if isinstance(parsed, dict) else None,
        address_line2=parsed.get("address_line2") if isinstance(parsed, dict) else None,
        postal_code=parsed.get("postal_code") if isinstance(parsed, dict) else None,
        city=parsed.get("city") if isinstance(parsed, dict) else None,
        country=parsed.get("country") if isinstance(parsed, dict) else None,
        default_country=parsed.get("default_country") if isinstance(parsed, dict) else None,
        contact_email=parsed.get("contact_email") if isinstance(parsed, dict) else None,
        contact_phone=parsed.get("contact_phone") if isinstance(parsed, dict) else None,
        website=parsed.get("website") if isinstance(parsed, dict) else None,
    )


@router.put("/company-profile", response_model=CompanyProfileRead)
def update_company_profile(
    payload: CompanyProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    meta: AutoSaveMeta | None = Depends(get_autosave_meta),
) -> CompanyProfileRead:
    def validate_logo_field(field_name: str, file_id: int | None) -> tuple[int | None, str | None]:
        if file_id is None:
            return None, None
        logo_file = db.get(AssetFile, file_id)
        if not logo_file or logo_file.is_deleted:
            raise HTTPException(status_code=400, detail=f"{field_name} does not reference an existing file")
        return file_id, f"/api/v1/storage/files/{logo_file.id}/download"

    logo_file_id, logo_url = validate_logo_field("logo_file_id", payload.logo_file_id)
    logo_light_wide_file_id, logo_light_wide_url = validate_logo_field("logo_light_wide_file_id", payload.logo_light_wide_file_id)
    logo_light_small_file_id, logo_light_small_url = validate_logo_field("logo_light_small_file_id", payload.logo_light_small_file_id)
    logo_dark_wide_file_id, logo_dark_wide_url = validate_logo_field("logo_dark_wide_file_id", payload.logo_dark_wide_file_id)
    logo_dark_small_file_id, logo_dark_small_url = validate_logo_field("logo_dark_small_file_id", payload.logo_dark_small_file_id)

    setting = _get_or_create_setting(
        db,
        COMPANY_PROFILE_KEY,
        {
            "company_name": None,
            "default_language": "en",
            "logo_file_id": None,
            "logo_light_wide_file_id": None,
            "logo_light_small_file_id": None,
            "logo_dark_wide_file_id": None,
            "logo_dark_small_file_id": None,
            "currency": "SEK",
            "vat_number": None,
            "address_line1": None,
            "address_line2": None,
            "postal_code": None,
            "city": None,
            "country": None,
            "contact_email": None,
            "contact_phone": None,
            "website": None,
        },
    )
    before_profile = json.loads(setting.value_json or "{}")

    normalized_name = payload.company_name.strip() if isinstance(payload.company_name, str) else None
    normalized_default_language = payload.default_language.strip().lower() if isinstance(payload.default_language, str) else None
    if normalized_default_language not in {"en", "sv"}:
        normalized_default_language = "en"
    normalized_currency = payload.currency.strip().upper() if isinstance(payload.currency, str) else None
    normalized_vat = payload.vat_number.strip() if isinstance(payload.vat_number, str) else None
    normalized_address1 = payload.address_line1.strip() if isinstance(payload.address_line1, str) else None
    normalized_address2 = payload.address_line2.strip() if isinstance(payload.address_line2, str) else None
    normalized_postal = payload.postal_code.strip() if isinstance(payload.postal_code, str) else None
    normalized_city = payload.city.strip() if isinstance(payload.city, str) else None
    normalized_country = payload.country.strip() if isinstance(payload.country, str) else None
    normalized_default_country = payload.default_country.strip() if isinstance(payload.default_country, str) else None
    normalized_email = payload.contact_email.strip() if isinstance(payload.contact_email, str) else None
    normalized_phone = payload.contact_phone.strip() if isinstance(payload.contact_phone, str) else None
    normalized_website = payload.website.strip() if isinstance(payload.website, str) else None

    setting.value_json = json.dumps(
        {
            "company_name": normalized_name or None,
            "default_language": normalized_default_language,
            "logo_file_id": logo_file_id,
            "logo_light_wide_file_id": logo_light_wide_file_id,
            "logo_light_small_file_id": logo_light_small_file_id,
            "logo_dark_wide_file_id": logo_dark_wide_file_id,
            "logo_dark_small_file_id": logo_dark_small_file_id,
            "currency": normalized_currency or "SEK",
            "vat_number": normalized_vat or None,
            "address_line1": normalized_address1 or None,
            "address_line2": normalized_address2 or None,
            "postal_code": normalized_postal or None,
            "city": normalized_city or None,
            "country": normalized_country or None,
            "default_country": normalized_default_country or None,
            "contact_email": normalized_email or None,
            "contact_phone": normalized_phone or None,
            "website": normalized_website or None,
        }
    )
    db.commit()
    record_change(
        db,
        entity_type="company_profile",
        entity_id=1,
        before=before_profile,
        after=json.loads(setting.value_json or "{}"),
        actor=current_user,
        meta=meta,
    )
    db.commit()

    emit_realtime_event("settings.updated", {"entity": "company_profile", "action": "update", "id": None})
    return CompanyProfileRead(
        company_name=normalized_name or None,
        default_language=normalized_default_language,
        logo_file_id=logo_file_id,
        logo_url=logo_url,
        logo_light_wide_file_id=logo_light_wide_file_id,
        logo_light_wide_url=logo_light_wide_url,
        logo_light_small_file_id=logo_light_small_file_id,
        logo_light_small_url=logo_light_small_url,
        logo_dark_wide_file_id=logo_dark_wide_file_id,
        logo_dark_wide_url=logo_dark_wide_url,
        logo_dark_small_file_id=logo_dark_small_file_id,
        logo_dark_small_url=logo_dark_small_url,
        currency=normalized_currency or "SEK",
        vat_number=normalized_vat or None,
        address_line1=normalized_address1 or None,
        address_line2=normalized_address2 or None,
        postal_code=normalized_postal or None,
        city=normalized_city or None,
        country=normalized_country or None,
        default_country=normalized_default_country or None,
        contact_email=normalized_email or None,
        contact_phone=normalized_phone or None,
        website=normalized_website or None,
    )


@router.get("/label-templates", response_model=list[LabelTemplateRead])
def list_label_templates(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[LabelTemplateRead]:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)
    visible = [item for item in templates if _can_view_label_template(item, current_user)]
    return [LabelTemplateRead(**item) for item in visible]


@router.post("/label-templates", response_model=LabelTemplateRead)
def create_label_template(
    payload: LabelTemplateUpsert,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> LabelTemplateRead:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)

    new_template = _normalize_label_template_payload(payload, current_user)
    templates.insert(0, new_template)
    setting.value_json = json.dumps(templates)
    db.commit()

    emit_realtime_event(
        "settings.updated",
        {
            "entity": "label_template",
            "action": "create",
            "id": new_template["id"],
        },
    )
    return LabelTemplateRead(**new_template)


@router.put("/label-templates/{template_id}", response_model=LabelTemplateRead)
def update_label_template(
    template_id: str,
    payload: LabelTemplateUpsert,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> LabelTemplateRead:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)

    normalized_id = str(template_id or "").strip()
    if not normalized_id:
        raise HTTPException(status_code=400, detail="Template id is required")

    index = next((idx for idx, item in enumerate(templates) if item.get("id") == normalized_id), -1)
    if index < 0:
        raise HTTPException(status_code=404, detail="Label template not found")

    existing = templates[index]
    if not _can_edit_label_template(existing, current_user):
        raise HTTPException(status_code=403, detail="Insufficient permissions to edit this template")

    updated = _normalize_label_template_payload(payload, current_user, existing=existing)
    templates[index] = updated
    setting.value_json = json.dumps(templates)
    db.commit()

    emit_realtime_event(
        "settings.updated",
        {
            "entity": "label_template",
            "action": "update",
            "id": updated["id"],
        },
    )
    return LabelTemplateRead(**updated)


@router.delete("/label-templates/{template_id}")
def delete_label_template(
    template_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_warehouse),
) -> dict[str, bool]:
    setting = _get_or_create_setting(db, LABEL_TEMPLATES_KEY, [])
    templates = _parse_label_templates(setting.value_json)

    normalized_id = str(template_id or "").strip()
    if not normalized_id:
        raise HTTPException(status_code=400, detail="Template id is required")

    index = next((idx for idx, item in enumerate(templates) if item.get("id") == normalized_id), -1)
    if index < 0:
        raise HTTPException(status_code=404, detail="Label template not found")

    existing = templates[index]
    if not _can_edit_label_template(existing, current_user):
        raise HTTPException(status_code=403, detail="Insufficient permissions to delete this template")

    removed_id = existing.get("id")
    templates.pop(index)
    setting.value_json = json.dumps(templates)
    db.commit()

    emit_realtime_event(
        "settings.updated",
        {
            "entity": "label_template",
            "action": "delete",
            "id": removed_id,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _normalize_label_template_payload(
    payload: LabelTemplateUpsert,
    current_user: User,
    existing: dict[str, object] | None = None,
) -> dict[str, object]:
    now = utcnow().isoformat()
    existing_id = str(existing.get("id") or "").strip() if isinstance(existing, dict) else ""
    template_id = existing_id or f"tpl-{int(utcnow().timestamp() * 1000)}"

    created_by_user_id = int(existing.get("created_by_user_id") or 0) if isinstance(existing, dict) else int(current_user.id or 0)
    created_by_name = str(existing.get("created_by_name") or "").strip() if isinstance(existing, dict) else str(current_user.full_name or current_user.email or "")
    created_at = str(existing.get("created_at") or "").strip() if isinstance(existing, dict) else now

    if not created_by_user_id:
        created_by_user_id = int(current_user.id or 0)
    if not created_by_name:
        created_by_name = str(current_user.full_name or current_user.email or "")
    if not created_at:
        created_at = now

    clean_roles: list[str] = []
    for role in payload.edit_roles or []:
        value = str(role or "").strip().lower()
        if value not in {"admin", "manager", "warehouse", "viewer"}:
            continue
        if value in clean_roles:
            continue
        clean_roles.append(value)
    if not clean_roles:
        clean_roles = ["admin", "manager"]

    canvas = LabelTemplateCanvas(**payload.canvas.model_dump())
    elements = [LabelTemplateElement(**item.model_dump()) for item in (payload.elements or [])]

    normalized = LabelTemplateRead(
        id=template_id,
        name=str(payload.name or "").strip(),
        entity_type=payload.entity_type,
        print_preset=payload.print_preset,
        wide_label=payload.wide_label,
        visibility=payload.visibility,
        edit_roles=clean_roles,
        canvas=canvas,
        elements=elements,
        design=payload.design,
        created_by_user_id=created_by_user_id,
        created_by_name=created_by_name,
        created_at=created_at,
        updated_at=now,
    )
    return normalized.model_dump()


def _can_view_label_template(template: dict[str, object], current_user: User) -> bool:
    role = str(current_user.role or "").strip().lower()
    visibility = str(template.get("visibility") or "all").strip().lower()
    owner_id = int(template.get("created_by_user_id") or 0)
    current_user_id = int(current_user.id or 0)

    if role == "admin" or bool(getattr(current_user, "is_admin", False)):
        return True
    if visibility == "all":
        return True
    if visibility == "owner":
        return owner_id > 0 and owner_id == current_user_id
    if visibility == "admin":
        return role == "admin"
    return True


def _can_edit_label_template(template: dict[str, object], current_user: User) -> bool:
    role = str(current_user.role or "").strip().lower()
    if role == "admin" or bool(getattr(current_user, "is_admin", False)):
        return True

    owner_id = int(template.get("created_by_user_id") or 0)
    current_user_id = int(current_user.id or 0)
    if owner_id > 0 and owner_id == current_user_id:
        return True

    edit_roles = template.get("edit_roles")
    if isinstance(edit_roles, list):
        normalized_roles = {str(item or "").strip().lower() for item in edit_roles}
        if role in normalized_roles:
            return True

    return False
