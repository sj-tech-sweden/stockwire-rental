from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.finance_access import can_see_finances, is_finance_file_category
from app.domain.auth.models import User
from app.domain.inventory.models import Product, Site
from app.domain.crew.models import CrewMemberCertification
from app.domain.crew.router import may_change_certification
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.models import AppSetting
from app.domain.storage.models import AssetFile
from app.domain.storage.schemas import AssetFileRead
from app.domain.storage.service import StorageService

router = APIRouter(prefix="/storage", tags=["storage"])

ALLOWED_ENTITY_TYPES = {"company", "job", "product", "device", "maintenance", "defect_report", "crew_certification", "letterhead", "site"}
# What warehouse staff may attach photos and documents to.
WAREHOUSE_UPLOAD_TYPES = {"device", "maintenance", "defect_report"}
COMPANY_PROFILE_KEY = "company.profile"
LOGO_VARIANT_TO_FIELD = {
    "default": "logo_file_id",
    "light-wide": "logo_light_wide_file_id",
    "light-small": "logo_light_small_file_id",
    "dark-wide": "logo_dark_wide_file_id",
    "dark-small": "logo_dark_small_file_id",
}


def _is_own_certification(db: Session, user: User, cert_id: int | None) -> bool:
    cert = db.get(CrewMemberCertification, cert_id) if cert_id else None
    if cert is None:
        return False
    try:
        return may_change_certification(db, user, cert)
    except HTTPException:
        # No crew profile, so nothing is theirs.
        return False


def _may_upload(db: Session, user: User, entity_type: str | None, entity_id: int | None) -> bool:
    if user.role in {"admin", "manager"}:
        return True
    if user.role == "warehouse" and entity_type in WAREHOUSE_UPLOAD_TYPES:
        return True
    # Everyone may attach the proof of their own certification.
    return entity_type == "crew_certification" and _is_own_certification(db, user, entity_id)


def _may_open(db: Session, file_row: AssetFile, user: User) -> bool:
    """Files about money, reports made by someone else and proof of other people's certifications
    are only for admins and managers."""
    if can_see_finances(user) or file_row.created_by_user_id == user.id:
        return True
    if file_row.entity_type == "crew_certification":
        return _is_own_certification(db, user, file_row.entity_id)
    return file_row.entity_type != "report" and not is_finance_file_category(file_row.category)


def _to_schema(file_row: AssetFile) -> AssetFileRead:
    return AssetFileRead(
        id=file_row.id,
        entity_type=file_row.entity_type,
        entity_id=file_row.entity_id,
        category=file_row.category,
        original_filename=file_row.original_filename,
        content_type=file_row.content_type,
        size_bytes=file_row.size_bytes,
        storage_backend=file_row.storage_backend,
        created_by_user_id=file_row.created_by_user_id,
        created_at=file_row.created_at,
        download_url=f"/api/v1/storage/files/{file_row.id}/download",
    )


def _validate_entity(entity_type: str | None, entity_id: int | None) -> tuple[str | None, int | None]:
    if entity_type is None:
        if entity_id is not None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="entity_id requires entity_type")
        return None, None

    normalized = entity_type.strip().lower()
    if normalized not in ALLOWED_ENTITY_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported entity_type")

    if normalized != "company" and entity_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="entity_id is required for this entity_type")

    return normalized, entity_id


def _read_company_profile_raw(db: Session) -> dict:
    setting = db.execute(select(AppSetting).where(AppSetting.key == COMPANY_PROFILE_KEY)).scalar_one_or_none()
    if not setting:
        return {}
    try:
        parsed = json.loads(setting.value_json or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _resolve_company_logo_file(db: Session) -> AssetFile | None:
    profile = _read_company_profile_raw(db)
    if not isinstance(profile, dict):
        return None

    for key in ("logo_light_wide_file_id", "logo_file_id"):
        logo_file_id = profile.get(key)
        if not isinstance(logo_file_id, int) or logo_file_id <= 0:
            continue
        row = db.get(AssetFile, logo_file_id)
        if not row or row.is_deleted:
            continue
        if row.entity_type and str(row.entity_type).strip().lower() != "company":
            continue
        return row
    return None


def _resolve_company_logo_file_for_variant(db: Session, variant: str) -> AssetFile | None:
    profile = _read_company_profile_raw(db)
    if not isinstance(profile, dict):
        return None

    field = LOGO_VARIANT_TO_FIELD.get(str(variant).strip().lower())
    if not field:
        return None

    logo_file_id = profile.get(field)
    if not isinstance(logo_file_id, int) or logo_file_id <= 0:
        return None

    row = db.get(AssetFile, logo_file_id)
    if not row or row.is_deleted:
        return None
    if row.entity_type and str(row.entity_type).strip().lower() != "company":
        return None
    return row


def _resolve_logo_download_url(db: Session, file_id: int | None) -> str | None:
    if not isinstance(file_id, int) or file_id <= 0:
        return None
    row = db.get(AssetFile, file_id)
    if not row or row.is_deleted:
        return None
    if row.entity_type and str(row.entity_type).strip().lower() != "company":
        return None
    return f"/api/v1/storage/files/{row.id}/download"


@router.get("/public/company-profile")
def get_public_company_profile(db: Session = Depends(get_db)):
    profile = _read_company_profile_raw(db)
    logo_file = _resolve_company_logo_file(db)

    def file_id(key: str) -> int | None:
        if not isinstance(profile, dict):
            return None
        value = profile.get(key)
        return value if isinstance(value, int) and value > 0 else None

    return {
        "company_name": profile.get("company_name") if isinstance(profile, dict) else None,
        "default_language": (profile.get("default_language") if isinstance(profile, dict) else None) or "en",
        "logo_url": "/api/v1/storage/public/company-logo" if logo_file else None,
        "logo_light_wide_url": "/api/v1/storage/public/company-logo/light-wide" if file_id("logo_light_wide_file_id") else None,
        "logo_light_small_url": "/api/v1/storage/public/company-logo/light-small" if file_id("logo_light_small_file_id") else None,
        "logo_dark_wide_url": "/api/v1/storage/public/company-logo/dark-wide" if file_id("logo_dark_wide_file_id") else None,
        "logo_dark_small_url": "/api/v1/storage/public/company-logo/dark-small" if file_id("logo_dark_small_file_id") else None,
    }


@router.get("/public/company-logo")
def download_public_company_logo(db: Session = Depends(get_db)):
    row = _resolve_company_logo_file(db)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Logo not found")

    storage = StorageService()
    return storage.build_download_response(
        storage_key=row.storage_key,
        content_type=row.content_type,
        download_filename=row.original_filename,
    )


@router.get("/public/company-logo/{variant}")
def download_public_company_logo_variant(variant: str, db: Session = Depends(get_db)):
    row = _resolve_company_logo_file_for_variant(db, variant)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Logo not found")

    storage = StorageService()
    return storage.build_download_response(
        storage_key=row.storage_key,
        content_type=row.content_type,
        download_filename=row.original_filename,
    )


@router.get("/public/product-image/{file_id}")
def download_public_product_image(file_id: int, db: Session = Depends(get_db)):
    row = db.get(AssetFile, file_id)
    if not row or row.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    if str(row.entity_type or "").strip().lower() != "product":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    if not str(row.content_type or "").lower().startswith("image/"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    product = db.get(Product, row.entity_id)
    if product is None or not product.is_public:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")

    storage = StorageService()
    return storage.build_download_response(
        storage_key=row.storage_key,
        content_type=row.content_type,
        download_filename=row.original_filename,
    )


@router.get("/public/files/{file_id}")
def download_public_file(file_id: int, token: str | None = None, db: Session = Depends(get_db)):
    """Anonymous download for assets that have been explicitly shared via a
    ``public_token`` (e.g. quote PDFs pushed to external CRMs). The token is
    required and secret; without a matching token the asset is not reachable."""
    row = db.get(AssetFile, file_id)
    if not row or row.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    if not row.public_token or row.public_token != token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    storage = StorageService()
    return storage.build_download_response(
        storage_key=row.storage_key,
        content_type=row.content_type,
        download_filename=row.original_filename,
    )


@router.post("/files", response_model=AssetFileRead, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    entity_type: str | None = Form(default=None),
    entity_id: int | None = Form(default=None),
    category: str | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AssetFileRead:
    entity_type, entity_id = _validate_entity(entity_type, entity_id)
    if not _may_upload(db, current_user, entity_type, entity_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Editor role required")
    if entity_type == "site" and db.get(Site, entity_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found")

    storage = StorageService()
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    if len(payload) > storage.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds {storage.max_upload_bytes // (1024 * 1024)}MB limit",
        )

    storage_key, stored_filename = storage.make_storage_key(
        entity_type=entity_type,
        category=category,
        original_filename=file.filename or "file",
    )
    storage.save_bytes(storage_key=storage_key, payload=payload, content_type=file.content_type)

    row = AssetFile(
        entity_type=entity_type,
        entity_id=entity_id,
        category=(category or "general").strip().lower() if category else None,
        original_filename=file.filename or stored_filename,
        stored_filename=stored_filename,
        content_type=file.content_type,
        size_bytes=len(payload),
        storage_backend=storage.backend,
        storage_key=storage_key,
        created_by_user_id=current_user.id if current_user.id else None,
    )
    db.add(row)
    db.commit()
    emit_realtime_event("storage.updated", {"entity": "asset_file", "action": "create", "id": row.id})
    db.refresh(row)
    return _to_schema(row)


@router.get("/files", response_model=list[AssetFileRead])
def list_files(
    entity_type: str | None = None,
    entity_id: int | None = None,
    category: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AssetFileRead]:
    stmt: Select[tuple[AssetFile]] = select(AssetFile).where(AssetFile.is_deleted.is_(False))
    if entity_type:
        normalized = entity_type.strip().lower()
        if normalized not in ALLOWED_ENTITY_TYPES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported entity_type")
        stmt = stmt.where(AssetFile.entity_type == normalized)
    if entity_id is not None:
        stmt = stmt.where(AssetFile.entity_id == entity_id)
    if category:
        stmt = stmt.where(AssetFile.category == category.strip().lower())

    rows = db.execute(stmt.order_by(AssetFile.created_at.desc())).scalars().all()
    return [_to_schema(r) for r in rows if _may_open(db, r, current_user)]


@router.get("/files/{file_id}", response_model=AssetFileRead)
def get_file_meta(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> AssetFileRead:
    row = db.get(AssetFile, file_id)
    if not row or row.is_deleted or not _may_open(db, row, user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    return _to_schema(row)


@router.get("/files/{file_id}/download")
def download_file(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(AssetFile, file_id)
    if not row or row.is_deleted or not _may_open(db, row, user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    storage = StorageService()
    return storage.build_download_response(
        storage_key=row.storage_key,
        content_type=row.content_type,
        download_filename=row.original_filename,
    )


@router.delete("/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_file(file_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    row = db.get(AssetFile, file_id)
    if not row or row.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    storage = StorageService()
    storage.delete(storage_key=row.storage_key)

    row.is_deleted = True
    db.add(row)
    db.commit()
    emit_realtime_event("storage.updated", {"entity": "asset_file", "action": "delete", "id": file_id})
