import base64
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import jwt
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

from pydantic import BaseModel

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_admin, require_profile
from app.domain.auth.models import APIKey, Role, User, UserInvitation, UserRole, UserSession
from app.domain.auth.schemas import (
    ForgotPasswordRequest,
    OIDCExchangeRequest,
    ResetPasswordRequest,
    SAMLAssertionRequest,
    SSOProviderSummary,
    Token,
    UserCreate,
    UserLogin,
    UserSelfUpdate,
    UserSummary,
    UserUpdate,
)
from app.domain.auth.security import (
    PASSWORD_RESET,
    compute_refresh_token_hash,
    create_access_token,
    create_single_purpose_token,
    decode_single_purpose_token,
    generate_refresh_token,
    hash_api_key,
    hash_api_key_lookup,
    hash_password,
    token_matches_password,
    verify_password,
)
from app.domain.auth.sso import (
    build_oidc_authorize_url,
    claims_to_identity,
    exchange_oidc_code,
    get_oidc_provider,
    get_runtime_sso_config,
    get_saml_provider,
    list_enabled_providers,
    parse_saml_response,
    upsert_external_user,
    verify_oidc_state,
)
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.first_start import start_guide

router = APIRouter(prefix="/auth", tags=["auth"])

limiter = Limiter(key_func=get_remote_address, enabled=settings.app_env != "test")


def _derive_full_name(first_name: str, last_name: str, fallback_full_name: str = "") -> str:
    """Derive full_name from first_name and last_name, with fallback."""
    combined = f"{first_name} {last_name}".strip()
    return combined if combined else fallback_full_name


def _update_names(user: User, payload: UserUpdate | UserSelfUpdate) -> None:
    """Update the names from a form that may send only the full name."""
    first_name, last_name = payload.first_name.strip(), payload.last_name.strip()
    full_name = payload.full_name.strip()
    if first_name or last_name:
        user.first_name = first_name or user.first_name
        user.last_name = last_name or user.last_name
        user.full_name = _derive_full_name(user.first_name, user.last_name)
    elif full_name and full_name != user.full_name:
        user.first_name, _, user.last_name = full_name.partition(" ")
        user.full_name = full_name


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    max_age = settings.jwt_refresh_expire_days * 24 * 60 * 60
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        samesite="none",
        secure=True,
        path="/api/v1/auth",
        max_age=max_age,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.set_cookie(
        key="refresh_token",
        value="",
        httponly=True,
        samesite="none",
        secure=True,
        path="/api/v1/auth",
        max_age=0,
    )


def _decode_saml_relay_state(relay_state: str) -> dict[str, Any]:
    if not relay_state:
        return {}
    try:
        decoded = base64.urlsafe_b64decode(relay_state.encode()).decode("utf-8")
        parsed = json.loads(decoded)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _decode_saml_relay_state_provider(relay_state: str) -> str | None:
    return _decode_saml_relay_state(relay_state).get("provider")


def _decode_saml_relay_state_redirect(relay_state: str) -> str | None:
    redirect = _decode_saml_relay_state(relay_state).get("redirect")
    if not isinstance(redirect, str):
        return None

    # Normalize browser-accepted backslashes before validation.
    candidate = redirect.replace("\\", "/")
    parsed = urlparse(candidate)

    # Only allow internal relative paths.
    if (
        candidate.startswith("/")
        and not candidate.startswith("//")
        and not parsed.scheme
        and not parsed.netloc
    ):
        return candidate
    return None


def _saml_error_redirect(detail: str) -> RedirectResponse:
    encoded = base64.urlsafe_b64encode(detail.encode("utf-8")).decode().rstrip("=")
    target = f"{settings.effective_frontend_base_url}/login?reason=saml_error&detail={encoded}"
    return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)


def _create_refresh_session(db: Session, user: User) -> str:
    refresh_token = generate_refresh_token()
    token_hash = compute_refresh_token_hash(refresh_token)
    expires_at = datetime.now(UTC) + timedelta(days=settings.jwt_refresh_expire_days)
    session = UserSession(
        session_id=token_hash,
        user_id=user.id,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    return refresh_token


def _end_user_sessions(db: Session, user_id: int, keep_session_of: Request | None = None) -> None:
    """Sign a user out everywhere, except in the session that sent ``keep_session_of``. Does not commit.

    Access tokens already handed out stay valid until they expire (minutes).
    """
    from app.assistant.mcp_oauth_models import McpAuthCode, McpRefreshToken

    tokens: list[str | None] = []
    if keep_session_of is not None:
        tokens = [keep_session_of.headers.get("X-Refresh-Token"), keep_session_of.cookies.get("refresh_token")]
    keep = [compute_refresh_token_hash(token) for token in tokens if token]
    db.execute(delete(UserSession).where(UserSession.user_id == user_id, UserSession.session_id.not_in(keep)))
    db.execute(delete(McpRefreshToken).where(McpRefreshToken.user_id == user_id))
    db.execute(delete(McpAuthCode).where(McpAuthCode.user_id == user_id))


def _ensure_another_admin(db: Session, user: User) -> None:
    """Refuse a change that would leave nobody able to manage the system."""
    if user.role != "admin" or not user.is_active:
        return
    # Lock every active admin, in one order, so two admins cannot remove each other at once.
    admin_ids = db.scalars(
        select(User.id).where(User.role == "admin", User.is_active.is_(True)).order_by(User.id).with_for_update()
    ).all()
    if not any(admin_id != user.id for admin_id in admin_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This is the last active admin. Make another user an admin first.",
        )


def _make_token_response(user: User, response: Response, db: Session) -> Token:
    access_token_str = create_access_token(user.id, user.email, user.role)
    refresh_token = _create_refresh_session(db, user)
    _set_refresh_cookie(response, refresh_token)
    token = Token(access_token=access_token_str, user=UserSummary.model_validate(user))
    token.refresh_token = refresh_token
    return token


@router.get("/sso/providers", response_model=list[SSOProviderSummary])
def sso_providers(db: Session = Depends(get_db)) -> list[SSOProviderSummary]:
    runtime = get_runtime_sso_config(db)
    if not runtime.enabled:
        return []
    return list_enabled_providers(db)


@router.get("/sso/saml-provider-config/{provider}")
def saml_provider_config(provider: str, db: Session = Depends(get_db)) -> dict:
    runtime = get_runtime_sso_config(db)
    if not runtime.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")
    saml = get_saml_provider(provider, db)
    return {
        "provider": saml.key,
        "kind": "saml",
        "display_name": saml.display_name,
        "enabled": saml.enabled,
        "auto_create_users": saml.allow_auto_create,
        "idp_entity_id": saml.idp_entity_id,
        "idp_sso_url": saml.idp_sso_url,
        "sp_entity_id": saml.sp_entity_id,
        "acs_url": saml.acs_url,
    }


@router.get("/sso/oidc/authorize/{provider}")
def oidc_authorize(
    provider: str,
    redirect_uri: str,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    runtime = get_runtime_sso_config(db)
    if not runtime.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")
    oidc = get_oidc_provider(provider, db)
    if not redirect_uri:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="redirect_uri is required")
    authorize_url, state = build_oidc_authorize_url(oidc, redirect_uri)
    # Bind the state to the browser session via a Secure, HttpOnly, SameSite cookie
    # so that the exchange endpoint can verify the state originated from this browser.
    response.set_cookie(
        key="oidc_state",
        value=state,
        httponly=True,
        secure=settings.app_env not in ("development", "test"),
        samesite="lax",
        path="/api/v1/auth",
        max_age=600,
    )
    return {"authorize_url": authorize_url, "state": state}


@router.post("/sso/oidc/exchange", response_model=Token)
def oidc_exchange(
    payload: OIDCExchangeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Token:
    runtime = get_runtime_sso_config(db)
    if not runtime.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")

    # Verify OIDC state parameter to prevent CSRF attacks.
    # Use the state stored in the HttpOnly cookie as the expected value so the
    # state is bound to the browser session that initiated the authorize request.
    expected_state = request.cookies.get("oidc_state")
    if not verify_oidc_state(payload.state, expected_state):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired OIDC state")
    # Clear the one-time state cookie after successful verification
    response.delete_cookie("oidc_state")

    oidc = get_oidc_provider(payload.provider, db)
    claims = exchange_oidc_code(oidc, payload.code, payload.redirect_uri)
    identity = claims_to_identity(oidc, claims)
    user = upsert_external_user(
        db,
        provider_key=oidc.key,
        source="oidc",
        subject=identity["subject"],
        email=identity["email"],
        email_verified=identity["email_verified"],
        full_name=identity["full_name"],
        groups=identity["groups"],
        allow_auto_create=oidc.allow_auto_create,
        runtime=runtime,
    )
    return _make_token_response(user, response, db)


@router.post("/sso/saml/login", response_model=Token)
def saml_login(payload: SAMLAssertionRequest, response: Response, db: Session = Depends(get_db)) -> Token:
    runtime = get_runtime_sso_config(db)
    if not runtime.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")

    saml = get_saml_provider(payload.provider, db)
    identity = parse_saml_response(saml, payload.saml_response)
    user = upsert_external_user(
        db,
        provider_key=saml.key,
        source="saml",
        subject=identity["subject"],
        email=identity["email"],
        email_verified=identity["email_verified"],
        full_name=identity["full_name"],
        groups=identity["groups"],
        allow_auto_create=saml.allow_auto_create,
        runtime=runtime,
    )
    return _make_token_response(user, response, db)


@router.post("/sso/saml/acs")
def saml_acs(
    response: Response,
    db: Session = Depends(get_db),
    saml_response: str = Form(..., alias="SAMLResponse"),
    relay_state: str = Form(default="", alias="RelayState"),
) -> Response:
    """Browser SAML ACS endpoint: receives IdP HTTP-POST response and redirects back to the SPA.

    The tokens are placed in the URL fragment so they are not sent to the server on the
    next request and the frontend can store them in localStorage.
    """
    runtime = get_runtime_sso_config(db)
    if not runtime.enabled:
        return _saml_error_redirect("SSO not enabled")

    provider_key = _decode_saml_relay_state_provider(relay_state)
    if not provider_key:
        return _saml_error_redirect("Invalid SAML relay state")

    try:
        saml = get_saml_provider(provider_key, db)
    except HTTPException as exc:
        return _saml_error_redirect(str(exc.detail))

    try:
        identity = parse_saml_response(saml, saml_response)
        user = upsert_external_user(
            db,
            provider_key=saml.key,
            source="saml",
            subject=identity["subject"],
            email=identity["email"],
            email_verified=identity["email_verified"],
            full_name=identity["full_name"],
            groups=identity["groups"],
            allow_auto_create=saml.allow_auto_create,
            runtime=runtime,
        )
    except HTTPException as exc:
        return _saml_error_redirect(str(exc.detail))

    access_token_str = create_access_token(user.id, user.email, user.role)
    refresh_token = _create_refresh_session(db, user)
    _set_refresh_cookie(response, refresh_token)

    redirect_path = _decode_saml_relay_state_redirect(relay_state) or "/"
    fragment = f"access_token={access_token_str}&refresh_token={refresh_token}"
    target = f"{settings.effective_frontend_base_url}{redirect_path}#{fragment}"
    return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/bootstrap-status")
def bootstrap_status(db: Session = Depends(get_db)) -> dict:
    """Returns whether first-time setup is still needed (no users exist)."""
    count = db.scalar(select(func.count()).select_from(User))
    return {"setup_needed": count == 0}


@router.post("/setup", response_model=Token, status_code=status.HTTP_201_CREATED)
@limiter.limit("3/minute")
def setup_admin(request: Request, payload: UserCreate, response: Response, db: Session = Depends(get_db)) -> Token:
    """Create the first admin account. Only works when no users exist."""
    count = db.scalar(select(func.count()).select_from(User))
    if count and count > 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Setup already complete")
    first_name = payload.first_name.strip()
    last_name = payload.last_name.strip()
    full_name = _derive_full_name(first_name, last_name, payload.full_name)
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        first_name=first_name,
        last_name=last_name,
        full_name=full_name,
        role="admin",
        is_active=True,
        is_admin=True,
        created_at=datetime.now(UTC),
    )
    db.add(user)
    start_guide(db)
    db.commit()
    db.refresh(user)
    return _make_token_response(user, response, db)


@router.post("/login", response_model=Token)
@limiter.limit("5/minute")
def login(request: Request, payload: UserLogin, response: Response, db: Session = Depends(get_db)) -> Token:
    identifier = str(payload.email or "").strip().lower()
    user = None

    if identifier:
        # Try exact email first.
        user = db.scalar(select(User).where(func.lower(User.email) == identifier))

    if user is None and identifier and "@" not in identifier:
        # Backward-compatible convenience: allow login by email local-part (before @) when unique.
        matches = list(
            db.scalars(
                select(User).where(func.lower(User.email).like(f"{identifier}@%"))
            ).all()
        )
        if len(matches) == 1:
            user = matches[0]

    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    password_ok = verify_password(payload.password, user.password_hash)
    if not password_ok:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    return _make_token_response(user, response, db)


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("3/minute")
def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> None:
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if user is None:
        return

    reset_token = create_single_purpose_token(
        PASSWORD_RESET, user.id, user.password_hash, minutes=settings.password_reset_expire_minutes
    )
    reset_url = f"{settings.effective_password_reset_base_url}/reset-password/{reset_token}"

    try:
        from app.services.email import EmailMessage, send_email

        send_email(
            EmailMessage(
                to=user.email,
                subject="Password Reset Request",
                text_body=f"Click the following link to reset your password: {reset_url}",
                html_body=_build_password_reset_email(reset_url),
            ),
            db=db,
        )
    except Exception:
        logger.exception("Failed to send password reset email to %s", user.email)


def _build_password_reset_email(reset_url: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; background: #f4f4f4; margin: 0; padding: 0;">
  <table width="100%" cellpadding="0" cellspacing="0">
    <tr><td align="center" style="padding: 40px 20px;">
      <table width="600" cellpadding="0" cellspacing="0" style="background: #ffffff; border-radius: 8px; overflow: hidden;">
        <tr><td style="padding: 32px 40px; background: #1976d2;">
          <h1 style="color: #ffffff; margin: 0; font-size: 24px;">Stockwire Rental</h1>
        </td></tr>
        <tr><td style="padding: 32px 40px;">
          <h2 style="color: #333; margin: 0 0 16px;">Password Reset Request</h2>
          <p style="color: #555; line-height: 1.6; margin: 0 0 24px;">
            You recently requested to reset your password. Click the button below to choose a new one.
            This link expires in {settings.password_reset_expire_minutes} minutes.
          </p>
          <table cellpadding="0" cellspacing="0">
            <tr>
              <td align="center" style="background: #1976d2; border-radius: 4px;">
                <a href="{reset_url}" style="display: inline-block; padding: 12px 32px; color: #ffffff; text-decoration: none; font-size: 16px;">Reset Password</a>
              </td>
            </tr>
          </table>
          <p style="color: #999; font-size: 13px; margin: 24px 0 0;">
            If you did not request a password reset, please ignore this email.
          </p>
        </td></tr>
        <tr><td style="padding: 16px 40px; background: #f4f4f4; text-align: center;">
          <p style="color: #999; font-size: 12px; margin: 0;">&copy; Stockwire Rental &mdash; All rights reserved.</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> None:
    invalid = HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired token")
    try:
        claims = decode_single_purpose_token(PASSWORD_RESET, payload.token)
        user_id = int(claims["sub"])
    except jwt.PyJWTError:
        raise invalid from None

    # Locked so that two uses of the same link cannot both pass the check.
    user = db.get(User, user_id, with_for_update=True)
    if user is None or not token_matches_password(claims, user.password_hash):
        raise invalid

    user.password_hash = hash_password(payload.new_password)
    _end_user_sessions(db, user.id)
    db.commit()


@router.post("/refresh", response_model=Token)
def refresh_token(
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
) -> Token:
    refresh_token = request.headers.get("X-Refresh-Token") or request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token missing")

    token_hash = compute_refresh_token_hash(refresh_token)
    session = db.get(UserSession, token_hash)
    if session is None:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    # Always compare timezone-aware datetimes. Postgres preserves the offset,
    # while SQLite returns naive UTC values, so make both sides aware.
    now = datetime.now(UTC)
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        db.delete(session)
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        db.delete(session)
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")

    # Keep the old session valid for a short grace period so that concurrent
    # refresh attempts (e.g. from multiple tabs using the same token) do not
    # immediately log the user out. After the grace period it will expire naturally.
    session.expires_at = datetime.now(UTC) + timedelta(
        seconds=settings.jwt_refresh_reuse_grace_seconds
    )
    db.add(session)
    db.commit()

    new_token = create_access_token(user.id, user.email, user.role)
    new_refresh = _create_refresh_session(db, user)
    _set_refresh_cookie(response, new_refresh)

    result = Token(access_token=new_token, user=UserSummary.model_validate(user))
    result.refresh_token = new_refresh
    return result


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    refresh_token = request.cookies.get("refresh_token") or request.headers.get("X-Refresh-Token")
    if refresh_token:
        token_hash = compute_refresh_token_hash(refresh_token)
        session = db.get(UserSession, token_hash)
        if session is not None:
            db.delete(session)
            db.commit()
    _clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserSummary)
def me(current_user: User = Depends(get_current_user)) -> User:
    require_profile(current_user)
    return current_user


@router.put("/me", response_model=UserSummary)
def update_me(
    payload: UserSelfUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    require_profile(current_user)
    auth_source = str(current_user.auth_source or "local").strip().lower()
    if auth_source in {"oidc", "saml"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Profile updates are managed by your SSO provider",
        )

    normalized_email = str(payload.email or "").strip().lower()
    if not normalized_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")

    existing = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if existing and existing.id != current_user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    current_user.email = normalized_email
    _update_names(current_user, payload)
    current_user.notification_channel = payload.notification_channel

    if payload.password:
        current_user.password_hash = hash_password(payload.password)
        # Sign out everywhere else; the caller sends its refresh token to stay signed in.
        _end_user_sessions(db, current_user.id, keep_session_of=request)

    db.add(current_user)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "user", "action": "update", "id": current_user.id})
    db.refresh(current_user)
    return current_user


@router.get("/users", response_model=list[UserSummary])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id)).all())


@router.post("/users", response_model=UserSummary, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> User:
    normalized_email = str(payload.email or "").strip().lower()
    if not normalized_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    existing = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    first_name = payload.first_name.strip()
    last_name = payload.last_name.strip()
    full_name = _derive_full_name(first_name, last_name, payload.full_name)
    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        first_name=first_name,
        last_name=last_name,
        full_name=full_name,
        role=payload.role,
        notification_channel=payload.notification_channel,
        is_active=payload.is_active,
        is_admin=payload.role == "admin",
        created_at=datetime.now(UTC),
    )
    db.add(user)
    db.execute(delete(UserInvitation).where(UserInvitation.email == normalized_email))
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "user", "action": "create", "id": user.id})
    db.refresh(user)
    return user


@router.get("/users/{user_id}", response_model=UserSummary)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.put("/users/{user_id}", response_model=UserSummary)
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    # Normalize email
    normalized_email = str(payload.email or "").strip().lower()
    if not normalized_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    existing = db.scalar(select(User).where(func.lower(User.email) == normalized_email, User.id != user_id))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    if payload.role != "admin" or not payload.is_active:
        _ensure_another_admin(db, user)
    # Update fields
    user.email = normalized_email
    if payload.password:
        user.password_hash = hash_password(payload.password)
        _end_user_sessions(db, user.id, keep_session_of=request if user.id == current_user.id else None)
    _update_names(user, payload)
    user.role = payload.role
    user.is_active = payload.is_active
    user.is_admin = payload.role == "admin"
    db.add(user)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "user", "action": "update", "id": user_id})
    db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    _ensure_another_admin(db, user)
    db.delete(user)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "user", "action": "delete", "id": user_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Schemas for API keys and roles
class APIKeyCreate(BaseModel):
    name: str
    is_admin: bool = False
    raw_key: str


class APIKeyOut(BaseModel):
    id: int
    name: str
    is_admin: bool
    created_at: datetime


@router.get("/api-keys", response_model=list[APIKeyOut])
def list_api_keys(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return list(db.scalars(select(APIKey).where(APIKey.is_active.is_(True)).order_by(APIKey.id)).all())


@router.post("/api-keys", response_model=APIKeyOut, status_code=status.HTTP_201_CREATED)
def create_api_key(payload: APIKeyCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    # Store only the hash
    api_lookup = hash_api_key_lookup(payload.raw_key)
    api_hash = hash_api_key(payload.raw_key)
    ak = APIKey(name=payload.name, api_key_lookup=api_lookup, api_key_hash=api_hash, is_active=True, is_admin=payload.is_admin)
    db.add(ak)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "api_key", "action": "create", "id": ak.id})
    db.refresh(ak)
    return ak


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_api_key(key_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    ak = db.get(APIKey, key_id)
    if ak is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    ak.is_active = False
    db.add(ak)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "api_key", "action": "delete", "id": key_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class RoleCreate(BaseModel):
    name: str
    display_name: str | None = None
    permissions: list[str] | None = None


class RoleAssign(BaseModel):
    role_id: int


@router.get("/roles")
def list_roles(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return list(db.scalars(select(Role).order_by(Role.id)).all())


@router.post("/roles", status_code=status.HTTP_201_CREATED)
def create_role(payload: RoleCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    role = Role(name=payload.name, display_name=payload.display_name, permissions=payload.permissions or [])
    db.add(role)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "role", "action": "create", "id": role.id})
    db.refresh(role)
    return role


# User role assignment endpoints
@router.get("/users/{user_id}/roles")
def list_user_roles(user_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return [r for r in user.roles]


@router.post("/users/{user_id}/roles", status_code=status.HTTP_201_CREATED)
def assign_role_to_user(user_id: int, payload: RoleAssign, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    role = db.get(Role, payload.role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    # Create user_roles mapping if not exists
    existing = db.query(UserRole).filter(UserRole.user_id == user_id, UserRole.role_id == role.id).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already has role")
    ur = UserRole(user_id=user_id, role_id=role.id, is_active=True)
    db.add(ur)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "user", "action": "update", "id": user_id})
    return role


@router.delete("/users/{user_id}/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_role_from_user(user_id: int, role_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    ur = db.query(UserRole).filter(UserRole.user_id == user_id, UserRole.role_id == role_id).first()
    if ur is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role assignment not found")
    db.delete(ur)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "user", "action": "update", "id": user_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
