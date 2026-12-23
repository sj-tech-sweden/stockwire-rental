from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets

import bcrypt
import jwt

from app.config import settings
from app.domain.backups.folder import restored_at


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def compute_refresh_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _get_password_pepper_bytes() -> bytes:
    pepper = os.getenv("PASSWORD_PEPPER")
    if pepper:
        return pepper.encode("utf-8")
    app_env_raw = os.getenv("APP_ENV")
    if app_env_raw and app_env_raw.strip().lower() in {"development", "test"}:
        return b"stockwire-default-password-pepper"
    raise RuntimeError("PASSWORD_PEPPER must be set outside development/test environments")


def validate_password_pepper() -> None:
    """Call at application startup to fail fast if PASSWORD_PEPPER is misconfigured."""
    _get_password_pepper_bytes()


_PASSWORD_PBKDF2_ITERATIONS = 310_000


def _derive_long_password(password_bytes: bytes) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password_bytes,
        _get_password_pepper_bytes(),
        _PASSWORD_PBKDF2_ITERATIONS,
        dklen=32,
    )


def _prepare_password(password: str) -> bytes:
    b = password.encode("utf-8")
    # bcrypt input limit is 72 bytes; for longer inputs, use keyed preprocessing.
    if len(b) > 72:
        return _derive_long_password(b)
    return b


def hash_password(password: str) -> str:
    pw = _prepare_password(password)
    hashed = bcrypt.hashpw(pw, bcrypt.gensalt())
    return hashed.decode('utf-8')


def verify_password(plain: str, hashed: str) -> bool:
    hashed_bytes = hashed.encode("utf-8")
    try:
        pw = _prepare_password(plain)
        return bcrypt.checkpw(pw, hashed_bytes)
    except Exception:
        return False


def create_access_token(user_id: int, email: str, role: str, *, mcp_only: bool = False) -> str:
    """Sign an access token. With ``mcp_only`` it works for the MCP endpoint and not for the rest of the API."""
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.jwt_access_expire_minutes)
    payload = {"sub": str(user_id), "email": email, "role": role, "iat": now, "exp": expire}
    if mcp_only:
        payload["purpose"] = MCP_ACCESS
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def _decode(token: str) -> dict:
    # "iat" is not checked against this server's clock, which can be behind that of another one.
    return jwt.decode(
        token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm], options={"verify_iat": False}
    )


def _refuse_from_before_restore(claims: dict) -> None:
    """After a restore, the same user id can belong to someone else."""
    if int(claims.get("iat") or 0) < int(restored_at()):
        raise jwt.InvalidTokenError("Made before a backup was restored")


def decode_token(token: str, *, allow_mcp: bool = False) -> dict:
    """Decode an access token. Single-purpose tokens, such as reset links, are refused.

    So are the tokens given to MCP apps, unless ``allow_mcp`` is set.
    """
    claims = _decode(token)
    purpose = claims.get("purpose")
    if purpose and not (allow_mcp and purpose == MCP_ACCESS):
        raise jwt.InvalidTokenError("Not an access token")
    _refuse_from_before_restore(claims)
    return claims


PASSWORD_RESET = "password_reset"
MCP_SESSION = "mcp_session"
MCP_ACCESS = "mcp_access"


def _password_fingerprint(password_hash: str) -> str:
    return hmac.new(
        settings.jwt_secret_key.encode("utf-8"), password_hash.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def create_single_purpose_token(purpose: str, user_id: int, password_hash: str, *, minutes: int) -> str:
    """Sign a token that works for one purpose, and only until the user's password changes."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "purpose": purpose,
        "pwd": _password_fingerprint(password_hash),
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_single_purpose_token(purpose: str, token: str) -> dict:
    """Decode the token. The caller must also check ``token_matches_password``."""
    claims = _decode(token)
    if claims.get("purpose") != purpose or not str(claims.get("sub") or "").isdigit():
        raise jwt.InvalidTokenError(f"Not a {purpose} token")
    _refuse_from_before_restore(claims)
    return claims


def token_matches_password(claims: dict, password_hash: str) -> bool:
    """False once the password was changed after the token was made."""
    return hmac.compare_digest(str(claims.get("pwd") or ""), _password_fingerprint(password_hash))


def _get_api_key_pepper() -> str:
    pepper = os.getenv("API_KEY_PEPPER")
    if pepper:
        return pepper
    app_env_raw = os.getenv("APP_ENV")
    if app_env_raw and app_env_raw.strip().lower() in {"development", "test"}:
        return "stockwire-default-api-key-pepper"
    raise RuntimeError("API_KEY_PEPPER must be set outside development/test environments")


def validate_api_key_pepper() -> None:
    """Call at application startup to fail fast if API_KEY_PEPPER is misconfigured."""
    _get_api_key_pepper()


_DEFAULT_PBKDF2_ITERATIONS = 310_000
_MIN_PBKDF2_ITERATIONS = 100_000
_MAX_PBKDF2_ITERATIONS = 1_000_000
_PBKDF2_SALT_BYTES = 16
_PBKDF2_DIGEST_BYTES = 32


def _get_pbkdf2_iterations() -> int:
    raw = os.getenv("API_KEY_PBKDF2_ITERATIONS", str(_DEFAULT_PBKDF2_ITERATIONS))
    try:
        iterations = int(raw)
    except (TypeError, ValueError):
        return _DEFAULT_PBKDF2_ITERATIONS
    if iterations < _MIN_PBKDF2_ITERATIONS or iterations > _MAX_PBKDF2_ITERATIONS:
        return _DEFAULT_PBKDF2_ITERATIONS
    return iterations


def hash_api_key(raw: str) -> str:
    """Return versioned PBKDF2-HMAC-SHA256 hash string for API keys."""
    pepper = _get_api_key_pepper()
    iterations = _get_pbkdf2_iterations()
    salt = secrets.token_bytes(_PBKDF2_SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        f"{raw}{pepper}".encode("utf-8"),
        salt,
        iterations,
    )
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def hash_api_key_lookup(raw: str) -> str:
    """Return a fast, deterministic PBKDF2 lookup digest for indexed API key fetches.

    Uses a single PBKDF2-HMAC-SHA256 iteration with the pepper as salt.  This is
    intentionally cheap to compute (unlike the full verification hash) so indexed
    lookups add negligible latency, while still being keyed with the application
    secret to prevent offline precomputation.
    """
    pepper = _get_api_key_pepper()
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), pepper.encode("utf-8"), 1)
    return dk.hex()


def verify_api_key_hash(raw: str, stored_hash: str) -> bool:
    """Verify a raw API key against supported PBKDF2 stored hash formats.

    Supported formats:
    - ``pbkdf2_sha256$<iterations>$<salt_hex>$<digest_hex>`` (current)
    - ``pbkdf2_sha256$<iterations>$<digest_hex>`` (legacy PBKDF2 format)
    """
    try:
        if len(stored_hash) > 512:
            return False
        parts = stored_hash.split("$")
        if len(parts) == 4:
            algorithm, iterations_raw, salt_hex, expected_hex = parts
            if len(salt_hex) != _PBKDF2_SALT_BYTES * 2 or len(expected_hex) != _PBKDF2_DIGEST_BYTES * 2:
                return False
            salt = bytes.fromhex(salt_hex)
            expected_digest = bytes.fromhex(expected_hex)
            raw_bytes = f"{raw}{_get_api_key_pepper()}".encode("utf-8")
        elif len(parts) == 3:
            algorithm, iterations_raw, expected_hex = parts
            if len(expected_hex) != _PBKDF2_DIGEST_BYTES * 2:
                return False
            expected_digest = bytes.fromhex(expected_hex)
            salt = _get_api_key_pepper().encode("utf-8")
            raw_bytes = raw.encode("utf-8")
        else:
            return False

        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_raw)
        if iterations < 1 or iterations > _MAX_PBKDF2_ITERATIONS:
            return False
    except (TypeError, ValueError):
        return False

    dk = hashlib.pbkdf2_hmac(
        "sha256",
        raw_bytes,
        salt,
        iterations,
    )
    return secrets.compare_digest(dk, expected_digest)
