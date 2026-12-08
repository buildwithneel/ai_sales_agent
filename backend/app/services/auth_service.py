"""
auth_service.py — Authentication service for Vidur Sales OS.

Provides:
- Password hashing and verification (native bcrypt)
- Shared database-backed login throttling (with in-memory unit-test compatibility)
- Constant-time credential verification
- Session revocation & refresh token rotation helpers
"""

from datetime import datetime, timezone
import threading
import time
import uuid
from typing import Optional, Tuple

import bcrypt as _bcrypt
from sqlalchemy.orm import Session

from app.core.security import create_access_token, create_refresh_token, decode_jwt_token, hash_token
from app.db.models.profile import Profile
from app.db.models.security import LoginThrottle, RefreshSession, RevokedToken

# Pre-computed dummy bcrypt hash so missing-user login checks take ~constant time
_DUMMY_BCRYPT_HASH = _bcrypt.hashpw(b"dummy-timing-equalizer-password", _bcrypt.gensalt()).decode("utf-8")
ALLOWED_USER_ROLES = {"sales_rep", "admin"}


# ---------------------------------------------------------------------------
# Password hashing (native bcrypt)
# ---------------------------------------------------------------------------

def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    salt = _bcrypt.gensalt()
    hashed = _bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against a bcrypt hash."""
    try:
        return _bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Throttling / Lockout Tracker (DB-backed for multi-worker + in-memory unit fallback)
# ---------------------------------------------------------------------------

_lockout_lock = threading.Lock()
_login_attempts: dict = {}
_MAX_MEM_ENTRIES = 10000

MAX_ATTEMPTS = 5               # pair (email + IP) or unit-level threshold
IP_MAX_ATTEMPTS = 25           # per-IP threshold across accounts (password spray defense)
EMAIL_SOFT_MAX_ATTEMPTS = 15   # cross-IP threshold per account (mitigates lockout DoS)
LOCKOUT_BASE_SECONDS = 30
ATTEMPT_WINDOW_SECONDS = 300


def _get_lockout_seconds(count: int, threshold: int = MAX_ATTEMPTS) -> float:
    """Exponential backoff: 30s, 60s, 120s, 240s … capped at 15min."""
    multiplier = max(0, count - threshold)
    duration = LOCKOUT_BASE_SECONDS * (2 ** multiplier)
    return min(duration, 900)


def _evict_stale_mem_attempts(now: float) -> None:
    if len(_login_attempts) < _MAX_MEM_ENTRIES:
        return
    expired_keys = [
        k for k, v in _login_attempts.items()
        if (now - v.get("first_attempt", now) > ATTEMPT_WINDOW_SECONDS) and (v.get("locked_until", 0) <= now)
    ]
    for k in expired_keys:
        _login_attempts.pop(k, None)
    if len(_login_attempts) >= _MAX_MEM_ENTRIES:
        _login_attempts.clear()


def _throttle_keys(email: str, ip_address: Optional[str]) -> list[Tuple[str, int]]:
    clean_email = email.lower().strip()
    if ip_address and ip_address.strip():
        clean_ip = ip_address.strip()[:64]
        return [
            (f"pair:{clean_email}|{clean_ip}", MAX_ATTEMPTS),
            (f"ip:{clean_ip}", IP_MAX_ATTEMPTS),
            (f"email:{clean_email}", EMAIL_SOFT_MAX_ATTEMPTS),
        ]
    return [(f"email:{clean_email}", MAX_ATTEMPTS)]


def check_lockout(
    email: str,
    db: Optional[Session] = None,
    ip_address: Optional[str] = None,
) -> Optional[float]:
    """Check if login is currently throttled for the email/IP pair or client IP."""
    now = time.time()
    if db is not None:
        max_remaining: Optional[float] = None
        for key, _ in _throttle_keys(email, ip_address):
            row = db.query(LoginThrottle).filter(LoginThrottle.key == key).first()
            if row and row.locked_until and now < row.locked_until:
                rem = row.locked_until - now
                if max_remaining is None or rem > max_remaining:
                    max_remaining = rem
        return max_remaining

    key = email.lower().strip()
    with _lockout_lock:
        info = _login_attempts.get(key)
        if not info:
            return None
        locked_until = info.get("locked_until", 0)
        if locked_until and now < locked_until:
            return locked_until - now
        return None


def record_failed_attempt(
    email: str,
    db: Optional[Session] = None,
    ip_address: Optional[str] = None,
) -> Tuple[int, Optional[float]]:
    """Record a failed login attempt across DB (when session provided) or local fallback."""
    now = time.time()
    if db is not None:
        highest_count = 0
        max_lockout: Optional[float] = None
        for key, threshold in _throttle_keys(email, ip_address):
            row = db.query(LoginThrottle).filter(LoginThrottle.key == key).first()
            if not row:
                row = LoginThrottle(key=key, attempt_count=0, window_started_at=now, locked_until=None)
                db.add(row)
            elif (now - row.window_started_at > ATTEMPT_WINDOW_SECONDS) and not (row.locked_until and row.locked_until > now):
                row.attempt_count = 0
                row.window_started_at = now
                row.locked_until = None

            row.attempt_count = int(row.attempt_count or 0) + 1
            if row.attempt_count >= threshold:
                duration = _get_lockout_seconds(row.attempt_count, threshold=threshold)
                row.locked_until = now + duration
                if max_lockout is None or duration > max_lockout:
                    max_lockout = duration
            if key.startswith("pair:") or (not ip_address and key.startswith("email:")):
                highest_count = row.attempt_count
        db.commit()
        return highest_count, max_lockout

    key = email.lower().strip()
    with _lockout_lock:
        _evict_stale_mem_attempts(now)
        info = _login_attempts.get(key, {"count": 0, "locked_until": 0, "first_attempt": now})
        if now - info.get("first_attempt", now) > ATTEMPT_WINDOW_SECONDS and not (info.get("locked_until", 0) > now):
            info = {"count": 0, "locked_until": 0, "first_attempt": now}
        info["count"] = info.get("count", 0) + 1
        lockout_remaining = None
        if info["count"] >= MAX_ATTEMPTS:
            duration = _get_lockout_seconds(info["count"])
            info["locked_until"] = now + duration
            lockout_remaining = duration
        _login_attempts[key] = info
        return info["count"], lockout_remaining


def reset_attempts(
    email: str,
    db: Optional[Session] = None,
    ip_address: Optional[str] = None,
) -> None:
    """Reset the failed attempt counter after a successful login."""
    if db is not None:
        clean_email = email.lower().strip()
        keys_to_clear = [f"email:{clean_email}"]
        if ip_address and ip_address.strip():
            keys_to_clear.append(f"pair:{clean_email}|{ip_address.strip()[:64]}")
        db.query(LoginThrottle).filter(LoginThrottle.key.in_(keys_to_clear)).delete(synchronize_session=False)
        db.commit()
        return

    key = email.lower().strip()
    with _lockout_lock:
        _login_attempts.pop(key, None)


# ---------------------------------------------------------------------------
# User authentication & session management
# ---------------------------------------------------------------------------

def authenticate_user(db: Session, email: str, password: str) -> Optional[Profile]:
    """
    Authenticate a user by email and password in near-constant time.
    Returns the active Profile on success, None on failure.
    """
    profile = db.query(Profile).filter(
        Profile.email == email.lower().strip()
    ).first()

    if not profile or not profile.hashed_password:
        verify_password(password, _DUMMY_BCRYPT_HASH)
        return None

    if not bool(getattr(profile, "is_active", True)):
        verify_password(password, _DUMMY_BCRYPT_HASH)
        return None

    if not verify_password(password, profile.hashed_password):
        return None

    return profile


def register_user(
    db: Session,
    email: str,
    password: str,
    full_name: Optional[str] = None,
    role: str = "sales_rep",
    must_change_password: bool = False,
) -> Profile:
    """
    Register a new user with hashed password and validated role.
    Raises ValueError if the email already exists or role is invalid.
    """
    clean_role = (role or "sales_rep").strip().lower()
    if clean_role not in ALLOWED_USER_ROLES:
        raise ValueError(f"Invalid role '{role}'. Allowed roles: {sorted(ALLOWED_USER_ROLES)}.")

    email = email.lower().strip()
    existing = db.query(Profile).filter(Profile.email == email).first()
    if existing:
        raise ValueError(f"A user with email '{email}' already exists.")

    profile = Profile(
        id=uuid.uuid4(),
        email=email,
        full_name=full_name or email.split("@")[0],
        hashed_password=hash_password(password),
        role=clean_role,
        must_change_password=must_change_password,
        is_active=True,
        token_version=1,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def issue_session_tokens(
    db: Session,
    profile: Profile,
    ip_address: Optional[str] = None,
) -> Tuple[str, str]:
    """Issue a signed access token and tracked refresh token pair."""
    ver = int(getattr(profile, "token_version", 1) or 1)
    access_token = create_access_token(
        user_id=profile.id,
        email=profile.email,
        role=profile.role,
        token_version=ver,
    )
    family_id = uuid.uuid4().hex
    refresh_token = create_refresh_token(
        user_id=profile.id,
        family_id=family_id,
        token_version=ver,
    )
    payload = decode_jwt_token(refresh_token, expected_type="refresh")
    exp_dt = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
    db.add(
        RefreshSession(
            user_id=profile.id,
            family_id=family_id,
            token_hash=hash_token(refresh_token),
            expires_at=exp_dt,
            ip_address=(ip_address or "")[:64] or None,
        )
    )
    db.commit()
    return access_token, refresh_token


def rotate_refresh_session(
    db: Session,
    raw_refresh_token: str,
    ip_address: Optional[str] = None,
) -> Tuple[Profile, str, str]:
    """
    Validate and rotate a refresh token.
    Detects refresh token reuse and revokes the entire token family + user sessions.
    """
    payload = decode_jwt_token(raw_refresh_token, expected_type="refresh")
    user_id = uuid.UUID(str(payload["sub"]))
    profile = db.query(Profile).filter(Profile.id == user_id).first()
    if not profile or not bool(getattr(profile, "is_active", True)):
        raise ValueError("User account is inactive or missing.")

    token_ver = int(payload.get("ver", 1))
    if token_ver != int(getattr(profile, "token_version", 1) or 1):
        raise ValueError("Session has been invalidated.")

    token_hash_val = hash_token(raw_refresh_token)
    session_row = db.query(RefreshSession).filter(RefreshSession.token_hash == token_hash_val).first()
    now = datetime.now(timezone.utc)
    if not session_row:
        raise ValueError("Refresh session not recognized.")

    if session_row.used_at is not None or session_row.revoked_at is not None:
        # Refresh token reuse detected -> revoke entire token family and bump token_version
        db.query(RefreshSession).filter(RefreshSession.family_id == session_row.family_id).update(
            {"revoked_at": now}, synchronize_session=False
        )
        profile.token_version = int(getattr(profile, "token_version", 1) or 1) + 1
        db.commit()
        raise ValueError("Refresh token reuse detected. All sessions have been revoked.")

    session_row.used_at = now
    new_ver = int(getattr(profile, "token_version", 1) or 1)
    new_access = create_access_token(
        user_id=profile.id,
        email=profile.email,
        role=profile.role,
        token_version=new_ver,
    )
    new_refresh = create_refresh_token(
        user_id=profile.id,
        family_id=session_row.family_id,
        token_version=new_ver,
    )
    new_payload = decode_jwt_token(new_refresh, expected_type="refresh")
    new_exp = datetime.fromtimestamp(int(new_payload["exp"]), tz=timezone.utc)
    db.add(
        RefreshSession(
            user_id=profile.id,
            family_id=session_row.family_id,
            token_hash=hash_token(new_refresh),
            expires_at=new_exp,
            ip_address=(ip_address or "")[:64] or None,
        )
    )
    db.commit()
    return profile, new_access, new_refresh


def revoke_user_sessions(
    db: Session,
    profile: Profile,
    access_jti: Optional[str] = None,
    access_exp: Optional[datetime] = None,
    reason: str = "session_revoked",
) -> None:
    """Invalidate all active tokens for a user via token_version bump and refresh revocation."""
    now = datetime.now(timezone.utc)
    profile.token_version = int(getattr(profile, "token_version", 1) or 1) + 1
    db.query(RefreshSession).filter(
        RefreshSession.user_id == profile.id,
        RefreshSession.revoked_at.is_(None),
    ).update({"revoked_at": now}, synchronize_session=False)
    if access_jti and access_exp:
        existing = db.query(RevokedToken).filter(RevokedToken.jti == access_jti).first()
        if not existing:
            db.add(
                RevokedToken(
                    jti=access_jti,
                    user_id=profile.id,
                    token_type="access",
                    expires_at=access_exp,
                    reason=reason,
                )
            )
    db.commit()


def revoke_single_token(
    db: Session,
    jti: str,
    user_id: uuid.UUID,
    expires_at: datetime,
    token_type: str = "access",
    reason: str = "logout",
) -> None:
    existing = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
    if not existing:
        db.add(
            RevokedToken(
                jti=jti,
                user_id=user_id,
                token_type=token_type,
                expires_at=expires_at,
                reason=reason,
            )
        )
        db.commit()


def change_user_password(
    db: Session,
    user_id: uuid.UUID,
    new_password: str,
    old_password: Optional[str] = None,
    require_old_password_check: bool = True,
) -> Profile:
    """
    Change a user's password and invalidate all existing sessions.
    """
    profile = db.query(Profile).filter(Profile.id == user_id).first()
    if not profile:
        raise ValueError("User not found.")

    if require_old_password_check:
        if not old_password or not verify_password(old_password, profile.hashed_password or ""):
            raise ValueError("Current password verification failed.")

    profile.hashed_password = hash_password(new_password)
    profile.must_change_password = False
    profile.password_changed_at = datetime.now(timezone.utc)
    profile.token_version = int(getattr(profile, "token_version", 1) or 1) + 1
    now = datetime.now(timezone.utc)
    db.query(RefreshSession).filter(
        RefreshSession.user_id == profile.id,
        RefreshSession.revoked_at.is_(None),
    ).update({"revoked_at": now}, synchronize_session=False)
    db.commit()
    db.refresh(profile)
    return profile
