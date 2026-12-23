from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.models import User, APIKey
from app.domain.offline.saved_changes import recognise
from app.domain.auth.security import decode_token, verify_api_key_hash, hash_api_key_lookup

# Make bearer optional so we can accept either JWT or API keys
bearer = HTTPBearer(auto_error=False)

PARTNER_KEY_ALLOWED_PREFIXES = ("/api/v1/partner/", "/api/v1/jobs/subrentals/")


def _api_key_user(candidate: APIKey, request: Request) -> User:
    if (candidate.scope or "full") == "partner" and not request.url.path.startswith(PARTNER_KEY_ALLOWED_PREFIXES):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Partner API keys cannot access this endpoint")
    # A key is not a user. Without an id, a change made with a key is saved without a user, because
    # PostgreSQL refuses a row that points to a user that doesn't exist.
    return User(id=None, email=f"api-key:{candidate.name}", password_hash="", full_name=candidate.name, role="admin", is_active=True, is_admin=True)


def require_profile(user: User) -> None:
    """Refuse an API key where someone reads or changes what belongs to themselves."""
    if user.id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="An API key has no user profile")


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    # Try JWT first if present
    token = creds.credentials if creds else None
    if token:
        try:
            payload = decode_token(token)
            user_id = int(payload["sub"])
            user = db.get(User, user_id)
            if user is None or not user.is_active:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
            # Read by FinanceRedactionMiddleware (see finance_access.py).
            request.state.hide_finances = user.role not in {"admin", "manager"}
            recognise(request, db)
            return user
        except (JWTError, KeyError, ValueError):
            # Fall through to API key handling
            pass

    # Fallback: check X-API-Key header or Authorization: ******
    api_key_raw = request.headers.get("X-API-Key") or (token if token else None)
    if api_key_raw:
        api_lookup = hash_api_key_lookup(api_key_raw)

        # Fast indexed lookup by precomputed lookup digest
        candidates = (
            db.query(APIKey)
            .filter(
                APIKey.is_active.is_(True),
                APIKey.is_admin.is_(True),
                APIKey.api_key_lookup == api_lookup,
            )
            .all()
        )
        for candidate in candidates:
            if verify_api_key_hash(api_key_raw, candidate.api_key_hash):
                user = _api_key_user(candidate, request)
                recognise(request, db)
                return user

        # Fallback: scan for keys created before the lookup-digest migration.
        # On a successful match the lookup digest is backfilled so future requests
        # use the fast indexed path.  Stream rows to avoid loading all into memory.
        null_candidates = (
            db.query(APIKey)
            .filter(
                APIKey.is_active.is_(True),
                APIKey.is_admin.is_(True),
                APIKey.api_key_lookup.is_(None),
            )
            .yield_per(50)
        )
        for candidate in null_candidates:
            if verify_api_key_hash(api_key_raw, candidate.api_key_hash):
                try:
                    candidate.api_key_lookup = api_lookup
                    db.commit()
                except Exception:
                    db.rollback()
                user = _api_key_user(candidate, request)
                recognise(request, db)
                return user

        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credentials not provided")


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user or current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return current_user


def require_editor(current_user: User = Depends(get_current_user)) -> User:
    if not current_user or current_user.role not in {"admin", "manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Editor role required")
    return current_user


def require_warehouse(current_user: User = Depends(get_current_user)) -> User:
    """Scanning and other hands-on warehouse work, without changing prices, products or jobs."""
    if not current_user or current_user.role not in {"admin", "manager", "warehouse"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Warehouse role required")
    return current_user
