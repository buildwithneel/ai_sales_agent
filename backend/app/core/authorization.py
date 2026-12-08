"""
Centralized Multi-Tenant Workspace Authorization & Resource Access Helpers.
Prevents IDOR / BOLA across businesses, leads, calls, and filesystem adapter paths.
"""
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.db.models.business import Business
from app.db.models.call import Call
from app.db.models.lead import Lead


def is_admin(user: AuthenticatedUser) -> bool:
    """Return True only for server-verified admin role."""
    return (user.role or "").strip().lower() == "admin"


def get_owned_business(
    db: Session,
    business_id: UUID,
    current_user: AuthenticatedUser,
    *,
    allow_admin: bool = False,
) -> Business:
    """Fetch a Business only if owned by current_user (or admin when explicitly permitted)."""
    biz = db.scalars(select(Business).where(Business.id == business_id)).first()
    if not biz:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    if biz.owner_id != current_user.id and not (allow_admin and is_admin(current_user)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to workspace")
    return biz


def get_owned_lead(
    db: Session,
    lead_id: UUID,
    current_user: AuthenticatedUser,
    *,
    allow_admin: bool = False,
) -> Lead:
    """Fetch a Lead scoped to a Business owned by current_user."""
    lead = db.scalars(select(Lead).where(Lead.id == lead_id)).first()
    if not lead:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    biz = db.scalars(select(Business).where(Business.id == lead.business_id)).first()
    if not biz or (biz.owner_id != current_user.id and not (allow_admin and is_admin(current_user))):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to lead")
    return lead


def get_owned_call(
    db: Session,
    call_id: UUID,
    current_user: AuthenticatedUser,
    *,
    allow_admin: bool = False,
) -> Call:
    """Fetch a Call scoped via its Lead's Business ownership."""
    call = db.scalars(select(Call).where(Call.id == call_id)).first()
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    lead = db.scalars(select(Lead).where(Lead.id == call.lead_id)).first()
    biz = db.scalars(select(Business).where(Business.id == lead.business_id)).first() if lead else None
    if not biz or (biz.owner_id != current_user.id and not (allow_admin and is_admin(current_user))):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to call")
    return call


def validate_safe_adapter_path(adapter_path: str, allowed_base_dir: Optional[Path] = None) -> Path:
    """
    Resolve an adapter filesystem path and ensure it stays strictly inside the allowed adapters directory.
    Prevents arbitrary file read or path traversal.
    """
    if not adapter_path or "\x00" in adapter_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid adapter path")

    allowed_bases = [
        (allowed_base_dir or Path("models/adapters")).resolve(),
        (Path(__file__).resolve().parents[2] / "models" / "adapters").resolve(),
    ]
    candidate = Path(adapter_path)
    for base in allowed_bases:
        resolved = (candidate if candidate.is_absolute() else (base / candidate)).resolve()
        try:
            resolved.relative_to(base)
            return resolved
        except ValueError:
            # Fallback: candidate might be cwd-relative 'models/adapters/...'
            if not candidate.is_absolute():
                cwd_resolved = candidate.resolve()
                try:
                    cwd_resolved.relative_to(base)
                    return cwd_resolved
                except ValueError:
                    pass

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Adapter path escapes permitted adapters directory",
    )
