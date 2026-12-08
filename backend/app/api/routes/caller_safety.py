"""
Authenticated API Routes for Context-Aware Caller Safety & AI Output Guardrails.

All endpoints enforce authenticated workspace authorization:
- Never trust an arbitrary business_id from the frontend without verifying `Business.owner_id == current_user.id`.
- Cross-tenant access attempts are rejected without revealing another tenant's records.
- Permanent blocking requires `current_user.role == "admin"`.
"""

from datetime import datetime
import math
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser, get_current_user
from app.db.database import get_db
from app.db.models.business import Business
from app.db.models.caller_safety import (
    CallerSafetyEvent,
    CallerSafetyStrike,
    CallerViolation,
)
from app.schemas.caller_safety import (
    CallerBlocklistResponse,
    CallerSafetyEventResponse,
    CallerSafetySettingsResponse,
    CallerSafetySettingsUpdate,
    CallerSafetyStatisticsResponse,
    CallerViolationResponse,
    ManualBlockCreateRequest,
    RevokeBlockRequest,
    ViolationReviewRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.safety.blocklist_service import CallerBlocklistService
from app.services.safety.policy_service import CallerSafetyPolicyService

router = APIRouter(prefix="/caller-safety", tags=["Caller Safety & AI Guardrails"])


SENSITIVE_EVIDENCE_ROLES = {"admin", "manager", "supervisor", "owner"}


def _is_privileged_safety_role(current_user: AuthenticatedUser) -> bool:
    return (current_user.role or "").strip().lower() in SENSITIVE_EVIDENCE_ROLES


def _serialize_violation_for_user(
    viol: CallerViolation,
    current_user: AuthenticatedUser,
) -> CallerViolationResponse:
    """Restricts sensitive transcript excerpts and classifier context to authorized roles."""
    resp = CallerViolationResponse.model_validate(viol)
    if not _is_privileged_safety_role(current_user):
        resp.transcript_excerpt = "[Restricted to authorized roles]"
        resp.normalized_excerpt = None
        resp.context_window = None
        resp.evidence = "[Restricted to authorized roles]"
    return resp


def _resolve_authorized_business(
    db: Session,
    current_user: AuthenticatedUser,
    business_id: Optional[UUID] = None,
) -> Business:
    """
    Resolves the active workspace strictly scoped to `current_user.id`.
    If `business_id` is specified and does not belong to `current_user.id`,
    raises HTTP 404 without leaking cross-tenant existence.
    """
    if business_id is not None:
        biz = db.scalars(
            select(Business).where(
                Business.id == business_id,
                Business.owner_id == current_user.id,
            )
        ).first()
        if not biz:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Workspace not found or access denied.",
            )
        return biz

    biz = db.scalars(
        select(Business)
        .where(Business.owner_id == current_user.id)
        .order_by(Business.created_at.asc())
    ).first()
    if not biz:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No business workspace registered for the current user.",
        )
    return biz


# ─── Settings ─────────────────────────────────────────────────────────────────

@router.get(
    "/settings",
    response_model=CallerSafetySettingsResponse,
    summary="Get workspace caller safety and AI guardrail settings",
)
def get_safety_settings(
    business_id: Optional[UUID] = Query(None, description="Authorized workspace business ID"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)
    return CallerSafetyPolicyService.get_or_create_settings(db, biz.id)


@router.put(
    "/settings",
    response_model=CallerSafetySettingsResponse,
    summary="Update workspace caller safety and AI guardrail settings",
)
def update_safety_settings(
    payload: CallerSafetySettingsUpdate,
    business_id: Optional[UUID] = Query(None, description="Authorized workspace business ID"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _is_privileged_safety_role(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Modifying caller safety settings requires an authorized admin or manager role.",
        )
    biz = _resolve_authorized_business(db, current_user, business_id)
    updates = payload.model_dump(exclude_unset=True)
    if (
        "warning_threshold" in updates
        and "block_threshold" in updates
        and updates["block_threshold"] < updates["warning_threshold"]
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="block_threshold must be greater than or equal to warning_threshold.",
        )

    existing = CallerSafetyPolicyService.get_or_create_settings(db, biz.id)
    next_warn = updates.get("warning_threshold", existing.warning_threshold)
    next_block = updates.get("block_threshold", existing.block_threshold)
    if next_block < next_warn:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="block_threshold must be greater than or equal to warning_threshold.",
        )

    return CallerSafetyPolicyService.update_settings(
        db=db,
        business_id=biz.id,
        updates=updates,
        actor_id=current_user.id,
    )


# ─── Violations & AI Incidents ────────────────────────────────────────────────

@router.get(
    "/violations",
    response_model=PaginatedResponse[CallerViolationResponse],
    summary="List caller violations and AI output incidents with filtering and pagination",
)
def list_violations(
    business_id: Optional[UUID] = Query(None),
    incident_type: Optional[str] = Query(None, description="caller_violation | ai_output_incident"),
    speaker: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    review_status: Optional[str] = Query(None),
    strike_status: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None, description="Filter records created at or after ISO datetime"),
    date_to: Optional[datetime] = Query(None, description="Filter records created at or before ISO datetime"),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)

    query = select(CallerViolation).where(CallerViolation.business_id == biz.id)
    count_query = select(func.count(CallerViolation.id)).where(CallerViolation.business_id == biz.id)

    filters = []
    if incident_type and incident_type != "all":
        filters.append(CallerViolation.incident_type == incident_type)
    if speaker and speaker != "all":
        filters.append(CallerViolation.speaker == speaker)
    if language and language != "all":
        filters.append(CallerViolation.language == language)
    if severity and severity != "all":
        filters.append(CallerViolation.severity == severity)
    if review_status and review_status != "all":
        filters.append(CallerViolation.review_status == review_status)
    if strike_status and strike_status != "all":
        filters.append(CallerViolation.strike_status == strike_status)
    if date_from is not None:
        filters.append(CallerViolation.created_at >= date_from)
    if date_to is not None:
        filters.append(CallerViolation.created_at <= date_to)
    if search and search.strip():
        escaped = (
            search.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        term = f"%{escaped}%"
        search_expr = (
            (CallerViolation.caller_phone.ilike(term, escape="\\"))
            | (CallerViolation.category.ilike(term, escape="\\"))
            | (CallerViolation.call_session_ref.ilike(term, escape="\\"))
        )
        if _is_privileged_safety_role(current_user):
            search_expr = search_expr | CallerViolation.transcript_excerpt.ilike(term, escape="\\")
        filters.append(search_expr)

    for f in filters:
        query = query.where(f)
        count_query = count_query.where(f)

    total = db.scalar(count_query) or 0
    offset = (page - 1) * page_size
    raw_items = list(
        db.scalars(
            query.order_by(CallerViolation.created_at.desc())
            .offset(offset)
            .limit(page_size)
        ).all()
    )
    items = [_serialize_violation_for_user(v, current_user) for v in raw_items]
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[CallerViolationResponse](
        items=items,
        total=int(total),
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get(
    "/violations/{violation_id}",
    response_model=CallerViolationResponse,
    summary="Get a single violation or AI incident by ID",
)
def get_violation(
    violation_id: UUID,
    business_id: Optional[UUID] = Query(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)
    viol = db.scalars(
        select(CallerViolation).where(
            CallerViolation.id == violation_id,
            CallerViolation.business_id == biz.id,
        )
    ).first()
    if not viol:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Violation record not found.",
        )
    return _serialize_violation_for_user(viol, current_user)


@router.post(
    "/violations/{violation_id}/review",
    response_model=CallerViolationResponse,
    summary="Confirm or dismiss a violation (dismissal revokes strike and recalculates block)",
)
def review_violation(
    violation_id: UUID,
    payload: ViolationReviewRequest,
    business_id: Optional[UUID] = Query(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _is_privileged_safety_role(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reviewing caller safety violations requires an authorized admin or manager role.",
        )
    biz = _resolve_authorized_business(db, current_user, business_id)
    policy = CallerSafetyPolicyService()
    try:
        viol = policy.review_violation(
            db=db,
            business_id=biz.id,
            violation_id=violation_id,
            decision=payload.decision,
            review_reason=payload.review_reason,
            actor_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if not viol:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Violation record not found.",
        )
    return _serialize_violation_for_user(viol, current_user)


# ─── Blocklist ────────────────────────────────────────────────────────────────

@router.get(
    "/blocklist",
    response_model=PaginatedResponse[CallerBlocklistResponse],
    summary="List caller safety blocklist entries (active, expired, revoked)",
)
def list_blocklist(
    business_id: Optional[UUID] = Query(None),
    block_status: Optional[str] = Query("all", alias="status"),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)
    raw_items, total = CallerBlocklistService.list_blocks(
        db=db,
        business_id=biz.id,
        status_filter=block_status,
        search=search,
        page=page,
        page_size=page_size,
    )
    phones = {blk.caller_phone for blk in raw_items if blk.caller_phone}
    violation_counts: dict[str, int] = {}
    if phones:
        rows = db.execute(
            select(CallerViolation.caller_phone, func.count(CallerViolation.id))
            .where(
                CallerViolation.business_id == biz.id,
                CallerViolation.incident_type != "ai_output_incident",
                CallerViolation.caller_phone.in_(phones),
            )
            .group_by(CallerViolation.caller_phone)
        ).all()
        violation_counts = {str(phone): int(cnt) for phone, cnt in rows if phone}

    items = []
    for blk in raw_items:
        resp = CallerBlocklistResponse.model_validate(blk)
        resp.violation_count = violation_counts.get(blk.caller_phone, 0)
        items.append(resp)

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse[CallerBlocklistResponse](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post(
    "/blocklist",
    response_model=CallerBlocklistResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Manually block a caller phone number in the workspace",
)
def create_manual_block(
    payload: ManualBlockCreateRequest,
    business_id: Optional[UUID] = Query(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)
    try:
        return CallerBlocklistService.add_block(
            db=db,
            business_id=biz.id,
            caller_phone=payload.caller_phone,
            reason=payload.reason,
            source="manual",
            block_type=payload.block_type,
            duration_hours=payload.duration_hours if payload.block_type == "temporary" else None,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/blocklist/{block_id}/revoke",
    response_model=CallerBlocklistResponse,
    summary="Revoke an active caller safety block",
)
def revoke_block_entry(
    block_id: UUID,
    payload: RevokeBlockRequest,
    business_id: Optional[UUID] = Query(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)
    try:
        blk = CallerBlocklistService.revoke_block(
            db=db,
            business_id=biz.id,
            block_id=block_id,
            actor_id=current_user.id,
            actor_role=current_user.role,
            revoke_reason=payload.revoke_reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if not blk:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Blocklist entry not found.",
        )
    return blk


# ─── Statistics ───────────────────────────────────────────────────────────────

@router.get(
    "/statistics",
    response_model=CallerSafetyStatisticsResponse,
    summary="Get caller safety and AI guardrail overview statistics",
)
def get_safety_statistics(
    business_id: Optional[UUID] = Query(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = _resolve_authorized_business(db, current_user, business_id)
    CallerBlocklistService.expire_due_blocks(db, business_id=biz.id, commit=True)
    CallerSafetyPolicyService.expire_due_strikes(db, business_id=biz.id, commit=True)

    violations = list(
        db.scalars(
            select(CallerViolation).where(CallerViolation.business_id == biz.id)
        ).all()
    )
    caller_viols = [v for v in violations if v.incident_type != "ai_output_incident"]
    ai_incidents = [v for v in violations if v.incident_type == "ai_output_incident"]

    active_blocks = CallerBlocklistService.list_blocks(
        db, business_id=biz.id, status_filter="active", page=1, page_size=1
    )[1]

    active_strikes = db.scalar(
        select(func.count(CallerSafetyStrike.id)).where(
            CallerSafetyStrike.business_id == biz.id,
            CallerSafetyStrike.status == "active",
        )
    ) or 0

    warnings_issued = sum(1 for v in caller_viols if v.enforcement_action == "warning_issued")
    confirmed = sum(1 for v in caller_viols if v.review_status == "confirmed")
    dismissed = sum(1 for v in caller_viols if v.review_status == "dismissed")
    pending = sum(1 for v in caller_viols if v.review_status == "pending")

    reviewed_total = confirmed + dismissed
    fp_rate = round((dismissed / reviewed_total) * 100.0, 2) if reviewed_total > 0 else 0.0

    by_language: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for v in caller_viols:
        by_language[v.language] = by_language.get(v.language, 0) + 1
        by_severity[v.severity] = by_severity.get(v.severity, 0) + 1

    recent_events = list(
        db.scalars(
            select(CallerSafetyEvent)
            .where(CallerSafetyEvent.business_id == biz.id)
            .order_by(CallerSafetyEvent.created_at.desc())
            .limit(15)
        ).all()
    )

    return CallerSafetyStatisticsResponse(
        business_id=biz.id,
        caller_violations_count=len(caller_viols),
        ai_output_incidents_count=len(ai_incidents),
        active_blocks_count=int(active_blocks),
        active_strikes_count=int(active_strikes),
        warnings_issued_count=int(warnings_issued),
        confirmed_count=int(confirmed),
        dismissed_count=int(dismissed),
        pending_review_count=int(pending),
        false_positive_rate=fp_rate,
        violations_by_language=by_language,
        violations_by_severity=by_severity,
        recent_events=[CallerSafetyEventResponse.model_validate(e) for e in recent_events],
    )
