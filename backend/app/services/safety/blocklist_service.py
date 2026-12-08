"""
Tenant-scoped Caller Blocklist Service.

Responsibilities:
- Validate and normalize phone numbers to E.164.
- Check tenant-scoped active blocks (automatically expiring stale temporary blocks).
- Add manual and automatic blocks transaction-safely without duplicates.
- Enforce administrator role for permanent blocks.
- Expire temporary blocks and revoke blocks with full audit logging.
"""

from datetime import datetime, timedelta, timezone
import re
from typing import List, Optional, Tuple
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models.caller_safety import CallerBlocklist, CallerSafetyEvent


def _ensure_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class CallerBlocklistService:
    """Manages business-scoped caller safety blocks (distinct from DNC/opt-out)."""

    @staticmethod
    def normalize_phone(phone: str, default_country_code: str = "+91") -> str:
        """
        Validates and normalizes a phone number into strict E.164 format (+[country][number]).
        Raises ValueError if invalid.
        """
        if not phone or not isinstance(phone, str):
            raise ValueError("Phone number is required.")

        raw = phone.strip()
        if not raw:
            raise ValueError("Phone number cannot be empty.")

        # Reject strings containing letters (other than optional whitespace/punctuation)
        if re.search(r"[a-zA-Z]", raw):
            raise ValueError(f"Invalid phone number format: '{phone}'.")

        has_plus = raw.startswith("+")
        digits = re.sub(r"\D", "", raw)

        if not has_plus:
            # Handle leading 00 international prefix
            if digits.startswith("00") and len(digits) > 9:
                digits = digits[2:]
            # Handle single leading 0 domestic India number (e.g. 09876543210 -> +919876543210)
            elif digits.startswith("0") and len(digits) == 11:
                digits = default_country_code.lstrip("+") + digits[1:]
            elif len(digits) == 10:
                digits = default_country_code.lstrip("+") + digits
            elif len(digits) == 11 and digits.startswith("1"):
                pass
            elif len(digits) == 12 and digits.startswith("91"):
                pass

        if len(digits) < 7 or len(digits) > 15:
            raise ValueError(
                f"Phone number '{phone}' must contain between 7 and 15 digits in E.164 format."
            )

        return f"+{digits}"

    @classmethod
    def expire_due_blocks(
        cls,
        db: Session,
        business_id: Optional[UUID] = None,
        now: Optional[datetime] = None,
        commit: bool = False,
    ) -> int:
        """Marks any active temporary blocks past their expires_at timestamp as expired."""
        current_time = _ensure_aware(now) or datetime.now(timezone.utc)
        stmt = select(CallerBlocklist).where(
            CallerBlocklist.status == "active",
            CallerBlocklist.block_type == "temporary",
            CallerBlocklist.expires_at.isnot(None),
        )
        if business_id is not None:
            stmt = stmt.where(CallerBlocklist.business_id == business_id)

        candidates = list(db.scalars(stmt).all())
        expired_count = 0
        for blk in candidates:
            exp = _ensure_aware(blk.expires_at)
            if exp is not None and exp <= current_time:
                blk.status = "expired"
                db.add(
                    CallerSafetyEvent(
                        business_id=blk.business_id,
                        block_id=blk.id,
                        violation_id=blk.violation_id,
                        caller_phone=blk.caller_phone,
                        event_type="block_expired",
                        details={
                            "expired_at": current_time.isoformat(),
                            "original_expires_at": exp.isoformat(),
                        },
                    )
                )
                expired_count += 1

        if expired_count > 0:
            if commit:
                db.commit()
            else:
                db.flush()
        return expired_count

    @classmethod
    def get_active_block(
        cls,
        db: Session,
        business_id: UUID,
        caller_phone: str,
        now: Optional[datetime] = None,
        commit: bool = True,
    ) -> Optional[CallerBlocklist]:
        """
        Checks whether `caller_phone` has an active safety block within `business_id`.
        Automatically expires overdue temporary blocks before returning.
        """
        normalized = cls.normalize_phone(caller_phone)
        current_time = _ensure_aware(now) or datetime.now(timezone.utc)

        # Ensure due blocks are transitioned deterministically
        cls.expire_due_blocks(db, business_id=business_id, now=current_time, commit=commit)

        return db.scalars(
            select(CallerBlocklist).where(
                CallerBlocklist.business_id == business_id,
                CallerBlocklist.caller_phone == normalized,
                CallerBlocklist.status == "active",
            )
        ).first()

    @classmethod
    def is_blocked(
        cls,
        db: Session,
        business_id: UUID,
        caller_phone: str,
        now: Optional[datetime] = None,
    ) -> Tuple[bool, Optional[CallerBlocklist]]:
        try:
            blk = cls.get_active_block(db, business_id=business_id, caller_phone=caller_phone, now=now)
            return (blk is not None), blk
        except ValueError:
            return False, None

    @classmethod
    def add_block(
        cls,
        db: Session,
        business_id: UUID,
        caller_phone: str,
        reason: str,
        source: str = "manual",
        block_type: str = "temporary",
        duration_hours: Optional[int] = 24,
        violation_id: Optional[UUID] = None,
        actor_id: Optional[UUID] = None,
        actor_role: Optional[str] = None,
        now: Optional[datetime] = None,
        commit: bool = True,
    ) -> CallerBlocklist:
        """
        Adds a tenant-scoped caller block transaction-safely.
        Permanent blocking strictly requires an authorized administrator (`actor_role == "admin"`).
        """
        clean_type = (block_type or "temporary").strip().lower()
        if clean_type not in ("temporary", "permanent"):
            raise ValueError("block_type must be 'temporary' or 'permanent'.")

        if clean_type == "permanent" and (actor_role or "").strip().lower() != "admin":
            raise PermissionError("Permanent blocking requires an authorized administrator.")

        clean_reason = (reason or "").strip()
        if not clean_reason:
            raise ValueError("A reason is required when blocking a caller.")

        normalized_phone = cls.normalize_phone(caller_phone)
        current_time = _ensure_aware(now) or datetime.now(timezone.utc)

        # Expire any overdue blocks for this business before checking active entry
        cls.expire_due_blocks(db, business_id=business_id, now=current_time, commit=False)

        existing = db.scalars(
            select(CallerBlocklist).where(
                CallerBlocklist.business_id == business_id,
                CallerBlocklist.caller_phone == normalized_phone,
                CallerBlocklist.status == "active",
            )
        ).first()

        if existing:
            # Allow upgrading temporary block -> permanent block by admin
            if clean_type == "permanent" and existing.block_type != "permanent":
                existing.block_type = "permanent"
                existing.expires_at = None
                existing.reason = clean_reason
                existing.source = source
                existing.created_by = actor_id or existing.created_by
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        block_id=existing.id,
                        violation_id=violation_id or existing.violation_id,
                        actor_id=actor_id,
                        caller_phone=normalized_phone,
                        event_type="block_upgraded_permanent",
                        details={"reason": clean_reason, "source": source},
                    )
                )
                if commit:
                    db.commit()
                    db.refresh(existing)
                else:
                    db.flush()
            elif source == "severe_threat" and existing.source != "severe_threat":
                # Escalate an existing temporary block to severe_threat so dismissing an older
                # minor violation never silently revokes a severe-threat block.
                existing.source = "severe_threat"
                existing.reason = clean_reason
                existing.violation_id = violation_id or existing.violation_id
                if existing.block_type == "temporary":
                    hours = max(1, int(duration_hours if duration_hours is not None else 24))
                    proposed_expiry = current_time + timedelta(hours=hours)
                    cur_expiry = _ensure_aware(existing.expires_at)
                    if cur_expiry is None or cur_expiry < proposed_expiry:
                        existing.expires_at = proposed_expiry
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        block_id=existing.id,
                        violation_id=violation_id or existing.violation_id,
                        actor_id=actor_id,
                        caller_phone=normalized_phone,
                        event_type="block_escalated",
                        details={"reason": clean_reason, "source": "severe_threat"},
                    )
                )
                if commit:
                    db.commit()
                    db.refresh(existing)
                else:
                    db.flush()
            return existing

        expires_at = None
        if clean_type == "temporary":
            hours = int(duration_hours if duration_hours is not None else 24)
            if hours < 1:
                hours = 24
            expires_at = current_time + timedelta(hours=hours)

        blk = CallerBlocklist(
            business_id=business_id,
            caller_phone=normalized_phone,
            block_type=clean_type,
            status="active",
            source=source,
            reason=clean_reason,
            violation_id=violation_id,
            created_by=actor_id,
            blocked_at=current_time,
            expires_at=expires_at,
        )
        # Use a savepoint so concurrent unique-index collisions do not roll back
        # an outer policy transaction's violation/strike records.
        try:
            with db.begin_nested():
                db.add(blk)
                db.flush()
        except IntegrityError:
            existing_after = db.scalars(
                select(CallerBlocklist).where(
                    CallerBlocklist.business_id == business_id,
                    CallerBlocklist.caller_phone == normalized_phone,
                    CallerBlocklist.status == "active",
                )
            ).first()
            if existing_after:
                return existing_after
            raise

        db.add(
            CallerSafetyEvent(
                business_id=business_id,
                block_id=blk.id,
                violation_id=violation_id,
                actor_id=actor_id,
                caller_phone=normalized_phone,
                event_type="caller_blocked",
                details={
                    "block_type": clean_type,
                    "source": source,
                    "reason": clean_reason,
                    "expires_at": expires_at.isoformat() if expires_at else None,
                },
            )
        )
        if commit:
            try:
                db.commit()
                db.refresh(blk)
            except Exception:
                db.rollback()
                raise
        else:
            db.flush()
        return blk

    @classmethod
    def revoke_block(
        cls,
        db: Session,
        business_id: UUID,
        block_id: UUID,
        actor_id: UUID,
        revoke_reason: str,
        actor_role: Optional[str] = None,
        now: Optional[datetime] = None,
        commit: bool = True,
    ) -> Optional[CallerBlocklist]:
        if actor_id is None:
            raise ValueError("An authorized actor_id is required to revoke a block.")
        clean_reason = (revoke_reason or "").strip()
        if not clean_reason:
            raise ValueError("A revoke reason is required.")

        current_time = _ensure_aware(now) or datetime.now(timezone.utc)
        blk = db.scalars(
            select(CallerBlocklist).where(
                CallerBlocklist.id == block_id,
                CallerBlocklist.business_id == business_id,
            )
        ).first()
        if not blk:
            return None

        if (
            blk.block_type == "permanent"
            and actor_role is not None
            and actor_role.strip().lower() != "admin"
        ):
            raise PermissionError("Revoking a permanent block requires an authorized administrator.")

        if blk.status != "revoked":
            blk.status = "revoked"
            blk.revoked_at = current_time
            blk.revoked_by = actor_id
            blk.revoke_reason = clean_reason
            db.add(
                CallerSafetyEvent(
                    business_id=business_id,
                    block_id=blk.id,
                    violation_id=blk.violation_id,
                    actor_id=actor_id,
                    caller_phone=blk.caller_phone,
                    event_type="block_revoked",
                    details={"revoke_reason": clean_reason, "block_type": blk.block_type},
                )
            )
            if commit:
                try:
                    db.commit()
                    db.refresh(blk)
                except Exception:
                    db.rollback()
                    raise
            else:
                db.flush()
        return blk

    @classmethod
    def list_blocks(
        cls,
        db: Session,
        business_id: UUID,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
        now: Optional[datetime] = None,
    ) -> Tuple[List[CallerBlocklist], int]:
        cls.expire_due_blocks(db, business_id=business_id, now=now, commit=True)

        query = select(CallerBlocklist).where(CallerBlocklist.business_id == business_id)
        count_query = select(func.count(CallerBlocklist.id)).where(
            CallerBlocklist.business_id == business_id
        )

        if status_filter and status_filter.lower() != "all":
            sf = status_filter.strip().lower()
            query = query.where(CallerBlocklist.status == sf)
            count_query = count_query.where(CallerBlocklist.status == sf)

        if search and search.strip():
            escaped = (
                search.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            term = f"%{escaped}%"
            query = query.where(
                (CallerBlocklist.caller_phone.ilike(term, escape="\\"))
                | (CallerBlocklist.reason.ilike(term, escape="\\"))
            )
            count_query = count_query.where(
                (CallerBlocklist.caller_phone.ilike(term, escape="\\"))
                | (CallerBlocklist.reason.ilike(term, escape="\\"))
            )

        total = db.scalar(count_query) or 0
        offset = max(0, (page - 1) * page_size)
        items = list(
            db.scalars(
                query.order_by(CallerBlocklist.created_at.desc())
                .offset(offset)
                .limit(page_size)
            ).all()
        )
        return items, int(total)
