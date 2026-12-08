from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Callable, List, Optional
from uuid import UUID, uuid4
import jwt
from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config import STRICT_ENVIRONMENTS, get_settings, validate_secret_strength
from app.db.database import SessionLocal, get_db

settings = get_settings()

ALLOWED_SYMMETRIC_ALGORITHMS = {"HS256", "HS384", "HS512"}
ALLOWED_ASYMMETRIC_ALGORITHMS = {"RS256", "ES256"}


class AuthenticatedUser(BaseModel):
    id: UUID
    email: Optional[str] = None
    role: str = "sales_rep"  # "sales_rep" or "admin"
    token_jti: Optional[str] = None
    token_exp: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


def require_role(*allowed_roles: str) -> Callable:
    """
    FastAPI dependency factory for Role-Based Access Control (RBAC).
    Uses authoritative server-side user role loaded by get_current_user.
    """
    async def _check_role(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: insufficient permissions.",
            )
        return current_user
    return _check_role


def get_jwt_secret() -> str:
    """Return the active JWT signing secret, enforcing strength in strict environments."""
    active = get_settings()
    secret = (active.SUPABASE_JWT_SECRET or active.SECRET_KEY or "").strip()
    if (active.ENVIRONMENT or "").strip().lower() in STRICT_ENVIRONMENTS:
        validate_secret_strength(secret)
    return secret


def get_jwt_verification_secrets() -> List[str]:
    """Return active + optional previous secret keys to support zero-downtime rotation."""
    active = get_settings()
    primary = get_jwt_secret()
    keys = [primary]
    prev = (getattr(active, "PREVIOUS_SECRET_KEY", None) or "").strip()
    if prev and prev not in keys:
        if (active.ENVIRONMENT or "").strip().lower() in STRICT_ENVIRONMENTS:
            validate_secret_strength(prev)
        keys.append(prev)
    return keys


def _get_allowed_algorithms(active_settings) -> List[str]:
    """Explicitly restrict JWT algorithms to prevent HS/RS algorithm-confusion attacks."""
    alg = (getattr(active_settings, "JWT_ALGORITHM", "HS256") or "HS256").strip().upper()
    if alg in ALLOWED_SYMMETRIC_ALGORITHMS:
        return [alg]
    if alg in ALLOWED_ASYMMETRIC_ALGORITHMS and (active_settings.SUPABASE_JWT_SECRET or "").strip().startswith("-----BEGIN"):
        return [alg]
    return ["HS256"]


def create_access_token(
    user_id: UUID,
    email: Optional[str] = None,
    role: str = "sales_rep",
    expires_delta: Optional[timedelta] = None,
    token_version: int = 1,
    jti: Optional[str] = None,
) -> str:
    """Create a signed JWT access token with strict claims (iss, aud, typ, jti, ver, exp)."""
    active = get_settings()
    now = datetime.now(timezone.utc)
    default_minutes = int(getattr(active, "ACCESS_TOKEN_EXPIRE_MINUTES", 60) or 60)
    expire = now + (expires_delta or timedelta(minutes=default_minutes))

    payload = {
        "sub": str(user_id),
        "iss": getattr(active, "JWT_ISSUER", "vidur-sales-os"),
        "aud": getattr(active, "JWT_AUDIENCE", "authenticated"),
        "typ": "access",
        "jti": jti or uuid4().hex,
        "ver": int(token_version),
        "role": role,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }

    alg = _get_allowed_algorithms(active)[0]
    return jwt.encode(payload, get_jwt_secret(), algorithm=alg)


def create_refresh_token(
    user_id: UUID,
    family_id: str,
    token_version: int = 1,
    expires_delta: Optional[timedelta] = None,
    jti: Optional[str] = None,
) -> str:
    """Create a signed JWT refresh token bound to a session family for rotation."""
    active = get_settings()
    now = datetime.now(timezone.utc)
    default_days = int(getattr(active, "REFRESH_TOKEN_EXPIRE_DAYS", 7) or 7)
    expire = now + (expires_delta or timedelta(days=default_days))

    payload = {
        "sub": str(user_id),
        "iss": getattr(active, "JWT_ISSUER", "vidur-sales-os"),
        "aud": getattr(active, "JWT_AUDIENCE", "authenticated"),
        "typ": "refresh",
        "jti": jti or uuid4().hex,
        "fam": family_id,
        "ver": int(token_version),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    alg = _get_allowed_algorithms(active)[0]
    return jwt.encode(payload, get_jwt_secret(), algorithm=alg)


def generate_secure_token(length: int = 32) -> str:
    """Generate a cryptographically secure random token."""
    return secrets.token_urlsafe(length)


def hash_token(token: str) -> str:
    """Hash a token using SHA-256 with SECRET_KEY as salt."""
    active = get_settings()
    return hmac.new(
        active.SECRET_KEY.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_token(token: str, expected_hash: str) -> bool:
    """Safely verify a token hash against an expected hash using constant-time comparison."""
    computed_hash = hash_token(token)
    return hmac.compare_digest(computed_hash, expected_hash)


def is_dev_mock_user_allowed(cfg=None) -> bool:
    """
    Development mock-user fallback is prohibited in production, staging, and test
    environments, and disabled by default unless explicitly opted in during development.
    """
    active_settings = cfg or get_settings()
    env = (active_settings.ENVIRONMENT or "").strip().lower()
    return env == "development" and not bool(getattr(active_settings, "DISABLE_DEV_MOCK_USER", True))


def decode_jwt_token(token: str, expected_type: str = "access") -> dict:
    """
    Decode and validate a JWT against allowed algorithms, issuer, audience,
    expiration, subject UUID, and token type across active/rotated keys.
    """
    active = get_settings()
    allowed_algs = _get_allowed_algorithms(active)
    expected_iss = getattr(active, "JWT_ISSUER", "vidur-sales-os")
    expected_aud = getattr(active, "JWT_AUDIENCE", "authenticated")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or malformed authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    alg = str(header.get("alg") or "").upper()
    if not alg or alg == "NONE" or alg not in allowed_algs:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token algorithm.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        secrets_to_try = get_jwt_verification_secrets()
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication configuration error.",
        )

    payload = None
    last_exc: Optional[Exception] = None
    for secret in secrets_to_try:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=allowed_algs,
                issuer=expected_iss,
                audience=expected_aud,
                options={
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_aud": True,
                    "verify_iss": True,
                    "require": ["sub", "exp", "iat", "iss", "aud", "typ"],
                },
            )
            break
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token has expired.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        except jwt.InvalidTokenError as exc:
            last_exc = exc

    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from last_exc

    if payload.get("typ") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    sub = payload.get("sub")
    try:
        UUID(str(sub))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID format in token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


def authenticate_bearer_token(token: str, db: Session) -> AuthenticatedUser:
    """Validate a raw Bearer JWT against signature, claims, revocation store, and DB Profile."""
    from app.db.models.profile import Profile
    from app.db.models.security import RevokedToken

    payload = decode_jwt_token(token, expected_type="access")
    user_id = UUID(str(payload["sub"]))
    jti = payload.get("jti")

    if jti:
        revoked = db.query(RevokedToken).filter(RevokedToken.jti == str(jti)).first()
        if revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication session has been revoked.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    profile = db.query(Profile).filter(Profile.id == user_id).first()
    if not profile or not bool(getattr(profile, "is_active", True)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_ver = int(payload.get("ver", 1))
    current_ver = int(getattr(profile, "token_version", 1) or 1)
    if token_ver != current_ver:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    pw_changed_at = getattr(profile, "password_changed_at", None)
    if pw_changed_at is not None:
        if pw_changed_at.tzinfo is None:
            pw_changed_at = pw_changed_at.replace(tzinfo=timezone.utc)
        iat_ts = int(payload.get("iat", 0))
        if iat_ts < int(pw_changed_at.timestamp()):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session invalidated by password update. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    exp_ts = payload.get("exp")
    exp_dt = datetime.fromtimestamp(int(exp_ts), tz=timezone.utc) if exp_ts else None

    return AuthenticatedUser(
        id=profile.id,
        email=profile.email or payload.get("email"),
        role=profile.role,
        token_jti=str(jti) if jti else None,
        token_exp=exp_dt,
    )


async def get_current_user(
    authorization: Optional[str] = Header(None, description="Bearer <token>"),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    """
    FastAPI security dependency.
    Validates Bearer JWT, checks revocation & token_version, and loads authoritative server-side role.
    """
    if not authorization:
        active_settings = get_settings()
        if is_dev_mock_user_allowed(active_settings):
            return AuthenticatedUser(
                id=UUID("00000000-0000-0000-0000-000000000001"),
                email="demo-owner@cloudscale.example.internal",
                role="sales_rep",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header. Expected Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = parts[1].strip()
    if isinstance(db, Session):
        return authenticate_bearer_token(token, db)

    local_db = SessionLocal()
    try:
        return authenticate_bearer_token(token, local_db)
    finally:
        local_db.close()
