"""Single sign-on (SSO) settings."""

import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.auth.sso import default_sso_settings_payload, normalize_sso_settings_payload
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.schemas import (
    AuthSSOSettingsRead,
    AuthSSOSettingsUpdate,
)
from app.domain.settings.store import AUTH_SSO_SETTINGS_KEY, _get_or_create_setting

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])


@router.get("/auth-sso", response_model=AuthSSOSettingsRead)
def get_auth_sso_settings(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> AuthSSOSettingsRead:
    setting = _get_or_create_setting(db, AUTH_SSO_SETTINGS_KEY, default_sso_settings_payload())
    try:
        parsed = json.loads(setting.value_json or "{}")
    except Exception:
        parsed = {}
    normalized = normalize_sso_settings_payload(parsed)
    return AuthSSOSettingsRead(**normalized)


@router.put("/auth-sso", response_model=AuthSSOSettingsRead)
def update_auth_sso_settings(
    payload: AuthSSOSettingsUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> AuthSSOSettingsRead:
    setting = _get_or_create_setting(db, AUTH_SSO_SETTINGS_KEY, default_sso_settings_payload())
    normalized = normalize_sso_settings_payload(payload.model_dump())
    setting.value_json = json.dumps(normalized)
    db.commit()
    emit_realtime_event("settings.updated", {"entity": "auth_sso", "action": "update", "id": None})
    return AuthSSOSettingsRead(**normalized)
