"""
auth.py — Authentication API routes.
POST /api/auth/register        → Create new user (hashed password, role='sales_rep')
POST /api/auth/login           → Validate credentials, enforce DB-backed throttling, return JWTs
POST /api/auth/refresh         → Rotate refresh token & detect reuse
POST /api/auth/logout          → Revoke current access/refresh tokens
GET  /api/auth/me              → Return current user info
POST /api/auth/change-password → Change password & revoke existing sessions
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import AuthenticatedUser, get_current_user, hash_token
from app.db.database import get_db
from app.db.models.profile import Profile
from app.db.models.security import RefreshSession
from app.services.activity_log_service import log_activity
from app.services.auth_service import (
    authenticate_user,
    change_user_password,
    check_lockout,
    issue_session_tokens,
    record_failed_attempt,
    register_user,
    reset_attempts,
    revoke_single_token,
    rotate_refresh_session,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_ip(request: Optional[Request]) -> Optional[str]:
    if not request or not request.client:
        return None
    return request.client.host


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    full_name: Optional[str] = Field(None, max_length=255)

    @field_validator("full_name", mode="before")
    @classmethod
    def clean_full_name(cls, v):
        if v is None:
            return None
        cleaned = str(v).replace("\x00", "").strip()
        return cleaned if cleaned else None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=16, max_length=4096)


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = Field(None, max_length=4096)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in: Optional[int] = None
    user_id: str
    email: str
    role: str
    full_name: Optional[str] = None
    must_change_password: bool = False


class UserResponse(BaseModel):
    user_id: str
    email: str
    role: str
    full_name: Optional[str] = None
    subscription_tier: str = "Starter"
    must_change_password: bool = False


class ChangePasswordRequest(BaseModel):
    old_password: Optional[str] = Field(None, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=72)


class UpdateSubscriptionRequest(BaseModel):
    subscription_tier: str  # "Starter", "Growth", or "Enterprise"


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Creates a new sales_rep Profile with a bcrypt-hashed password and issues session tokens."""
    try:
        profile = register_user(
            db=db,
            email=str(body.email),
            password=body.password,
            full_name=body.full_name,
            role="sales_rep",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

    access_token, refresh_token = issue_session_tokens(db, profile, ip_address=_client_ip(request))
    expires_in = int(getattr(get_settings(), "ACCESS_TOKEN_EXPIRE_MINUTES", 60) or 60) * 60

    try:
        log_activity(db, profile.id, "register", metadata={"role": profile.role})
    except Exception:
        pass

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user_id=str(profile.id),
        email=profile.email or "",
        role=profile.role,
        full_name=profile.full_name,
        must_change_password=bool(getattr(profile, "must_change_password", False)),
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login with email and password",
)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """
    Validates credentials against the database (bcrypt).
    Enforces DB-backed IP and account throttling with exponential backoff.
    """
    email = body.email.lower().strip()
    client_ip = _client_ip(request)

    lockout_remaining = check_lockout(email, db=db, ip_address=client_ip)
    if lockout_remaining is not None:
        wait_secs = int(lockout_remaining) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Please try again in {wait_secs} seconds.",
            headers={"Retry-After": str(wait_secs)},
        )

    profile = authenticate_user(db, email, body.password)
    if not profile:
        _, new_lockout = record_failed_attempt(email, db=db, ip_address=client_ip)
        if new_lockout is not None:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many failed login attempts. Please try again in {int(new_lockout)} seconds.",
                headers={"Retry-After": str(int(new_lockout))},
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password. Please check your credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    reset_attempts(email, db=db, ip_address=client_ip)

    access_token, refresh_token = issue_session_tokens(db, profile, ip_address=client_ip)
    expires_in = int(getattr(get_settings(), "ACCESS_TOKEN_EXPIRE_MINUTES", 60) or 60) * 60

    try:
        log_activity(db, profile.id, "login", metadata={"user_id": str(profile.id)})
    except Exception:
        pass

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user_id=str(profile.id),
        email=profile.email or "",
        role=profile.role,
        full_name=profile.full_name,
        must_change_password=bool(getattr(profile, "must_change_password", False)),
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate refresh token and issue a new access token",
)
def refresh_tokens(body: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    try:
        profile, access_token, new_refresh = rotate_refresh_session(
            db, body.refresh_token, ip_address=_client_ip(request)
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        )

    expires_in = int(getattr(get_settings(), "ACCESS_TOKEN_EXPIRE_MINUTES", 60) or 60) * 60
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh,
        expires_in=expires_in,
        user_id=str(profile.id),
        email=profile.email or "",
        role=profile.role,
        full_name=profile.full_name,
        must_change_password=bool(getattr(profile, "must_change_password", False)),
    )


@router.post(
    "/logout",
    summary="Revoke current access and optional refresh token",
)
def logout(
    body: Optional[LogoutRequest] = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.token_jti and current_user.token_exp:
        revoke_single_token(
            db=db,
            jti=current_user.token_jti,
            user_id=current_user.id,
            expires_at=current_user.token_exp,
            reason="logout",
        )
    if body and body.refresh_token:
        sess = db.query(RefreshSession).filter(
            RefreshSession.token_hash == hash_token(body.refresh_token),
            RefreshSession.user_id == current_user.id,
        ).first()
        if sess and sess.revoked_at is None:
            sess.revoked_at = datetime.now(timezone.utc)
            db.commit()
    return {"status": "success", "message": "Session revoked."}


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current authenticated user",
)
def me(current_user: AuthenticatedUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Returns profile information for the currently authenticated user using authoritative DB state."""
    profile = db.query(Profile).filter(Profile.id == current_user.id).first()
    return UserResponse(
        user_id=str(current_user.id),
        email=(profile.email if profile else None) or current_user.email or "",
        role=profile.role if profile else current_user.role,
        full_name=profile.full_name if profile else None,
        subscription_tier=getattr(profile, "subscription_tier", "Starter") if profile else "Starter",
        must_change_password=bool(getattr(profile, "must_change_password", False)) if profile else False,
    )


@router.post(
    "/change-password",
    summary="Change password for authenticated user",
)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Changes the authenticated user's password and revokes prior sessions.
    Always requires old_password unless must_change_password is True.
    """
    profile = db.query(Profile).filter(Profile.id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found.")

    clean_new = body.new_password.strip()
    if len(clean_new) < 8:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must be at least 8 characters.")

    require_old = not bool(getattr(profile, "must_change_password", False))
    try:
        updated_profile = change_user_password(
            db=db,
            user_id=profile.id,
            new_password=clean_new,
            old_password=body.old_password,
            require_old_password_check=require_old,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if current_user.token_jti and current_user.token_exp:
        revoke_single_token(
            db=db,
            jti=current_user.token_jti,
            user_id=profile.id,
            expires_at=current_user.token_exp,
            reason="password_changed",
        )

    new_access, new_refresh = issue_session_tokens(db, updated_profile, ip_address=_client_ip(request))

    try:
        log_activity(db, updated_profile.id, "change_password", metadata={"user_id": str(updated_profile.id)})
    except Exception:
        pass

    return {
        "status": "success",
        "message": "Password changed successfully. Prior sessions have been invalidated.",
        "must_change_password": False,
        "access_token": new_access,
        "refresh_token": new_refresh,
    }


@router.put(
    "/subscription",
    summary="Update subscription tier (admin or verified billing required)",
)
def update_subscription(
    body: UpdateSubscriptionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Prevents unverified self-service plan escalation; requires administrator authorization."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Subscription tier changes require administrator or verified billing authorization.",
        )

    allowed_tiers = ["Starter", "Growth", "Enterprise"]
    if body.subscription_tier not in allowed_tiers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid subscription tier. Allowed: {', '.join(allowed_tiers)}",
        )

    profile = db.query(Profile).filter(Profile.id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found.")

    old_tier = getattr(profile, "subscription_tier", "Starter")
    profile.subscription_tier = body.subscription_tier
    db.commit()
    db.refresh(profile)

    try:
        log_activity(
            db,
            profile.id,
            "subscription_change",
            metadata={"old_tier": old_tier, "new_tier": body.subscription_tier},
        )
    except Exception:
        pass

    return {
        "status": "success",
        "message": f"Subscription tier updated to {body.subscription_tier}",
        "subscription_tier": body.subscription_tier,
        "old_tier": old_tier,
    }
