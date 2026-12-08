import re
import uuid
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship, validates

from app.db.database import Base

JSONType = JSON().with_variant(JSONB, "postgresql")

DEFAULT_SUPPORTED_LANGUAGES = ["en", "hi", "hinglish", "gu"]

VALID_SPEAKERS = {"caller", "agent", "unknown"}
VALID_INCIDENT_TYPES = {"caller_violation", "ai_output_incident"}
VALID_SEVERITIES = {"low", "medium", "high", "critical"}
VALID_STRIKE_STATUSES = {"active", "expired", "revoked"}
VALID_VIOLATION_STRIKE_STATUSES = {"none", "active", "expired", "revoked"}
VALID_REVIEW_STATUSES = {"pending", "confirmed", "dismissed", "auto_resolved"}
VALID_BLOCK_TYPES = {"temporary", "permanent"}
VALID_BLOCK_STATUSES = {"active", "expired", "revoked"}
VALID_BLOCK_SOURCES = {"automatic", "manual", "severe_threat"}


def normalize_e164_phone(phone: str, default_country_code: str = "+91") -> str:
    """Normalize a phone string to strict E.164 (+[country][digits]) before DB persistence."""
    if not phone or not isinstance(phone, str):
        raise ValueError("Phone number is required.")
    raw = phone.strip()
    if not raw or re.search(r"[a-zA-Z]", raw):
        raise ValueError(f"Invalid phone number format: '{phone}'.")

    has_plus = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    if not has_plus:
        if digits.startswith("00") and len(digits) > 9:
            digits = digits[2:]
        elif digits.startswith("0") and len(digits) == 11:
            digits = default_country_code.lstrip("+") + digits[1:]
        elif len(digits) == 10:
            digits = default_country_code.lstrip("+") + digits

    if len(digits) < 7 or len(digits) > 15:
        raise ValueError(f"Phone number '{phone}' must contain 7-15 digits.")
    return f"+{digits}"


class CallerSafetySetting(Base):
    __tablename__ = "caller_safety_settings"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    business_id = Column(
        Uuid,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    enabled = Column(Boolean, nullable=False, default=True)
    monitor_caller = Column(Boolean, nullable=False, default=True)
    monitor_agent = Column(Boolean, nullable=False, default=True)
    supported_languages = Column(
        JSONType,
        nullable=False,
        default=lambda: list(DEFAULT_SUPPORTED_LANGUAGES),
    )
    warning_threshold = Column(Integer, nullable=False, default=1)
    block_threshold = Column(Integer, nullable=False, default=2)
    strike_window_days = Column(Integer, nullable=False, default=30)
    default_block_hours = Column(Integer, nullable=False, default=24)
    min_confidence = Column(Float, nullable=False, default=0.85)
    severe_threat_immediate_block = Column(Boolean, nullable=False, default=True)
    updated_by = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    business = relationship("Business")
    updated_by_user = relationship("Profile", foreign_keys=[updated_by])


class CallerViolation(Base):
    __tablename__ = "caller_violations"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    business_id = Column(
        Uuid,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    call_id = Column(
        Uuid,
        ForeignKey("calls.id", ondelete="SET NULL"),
        nullable=True,
    )
    lead_id = Column(
        Uuid,
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
    )
    call_session_ref = Column(String(255), nullable=True)
    caller_phone = Column(String(50), nullable=True)

    # Speaker & Incident Separation
    speaker = Column(String(32), nullable=False)  # caller | agent | unknown
    speaker_confidence = Column(Float, nullable=True)
    incident_type = Column(
        String(32),
        nullable=False,
        default="caller_violation",
    )  # caller_violation | ai_output_incident

    # Context-Aware Classification Output
    language = Column(String(32), nullable=False, default="en")
    category = Column(String(64), nullable=False)
    target = Column(String(64), nullable=True)
    severity = Column(String(32), nullable=False, default="low")
    confidence = Column(Float, nullable=False, default=0.0)
    is_quoted = Column(Boolean, nullable=False, default=False)
    is_negated = Column(Boolean, nullable=False, default=False)
    is_targeted = Column(Boolean, nullable=False, default=False)
    matched_terms = Column(JSONType, nullable=False, default=list)

    # Privacy-conscious Excerpt & Context
    transcript_excerpt = Column(Text, nullable=False)
    normalized_excerpt = Column(Text, nullable=True)
    context_window = Column(JSONType, nullable=True)
    evidence = Column(Text, nullable=True)

    # Policy Enforcement & Admin Review
    recommended_action = Column(String(64), nullable=False, default="none")
    enforcement_action = Column(String(64), nullable=False, default="none")
    strike_status = Column(String(32), nullable=False, default="none")  # none | active | expired | revoked
    review_status = Column(String(32), nullable=False, default="pending")  # pending | confirmed | dismissed | auto_resolved
    reviewed_by = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_reason = Column(Text, nullable=True)

    # Idempotency & Episode Deduplication
    dedupe_key = Column(String(255), nullable=True)
    episode_key = Column(String(255), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("business_id", "dedupe_key", name="uq_caller_violations_biz_dedupe"),
        Index("ix_caller_violations_biz_created", "business_id", "created_at"),
        Index("ix_caller_violations_biz_call", "business_id", "call_id"),
        Index("ix_caller_violations_biz_phone_created", "business_id", "caller_phone", "created_at"),
        Index("ix_caller_violations_biz_review_created", "business_id", "review_status", "created_at"),
    )

    business = relationship("Business")
    call = relationship("Call")
    lead = relationship("Lead")
    reviewer = relationship("Profile", foreign_keys=[reviewed_by])
    strike = relationship(
        "CallerSafetyStrike",
        back_populates="violation",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @validates("caller_phone")
    def _validate_phone(self, key, value):
        return normalize_e164_phone(value) if value is not None and str(value).strip() else None

    @validates("speaker")
    def _validate_speaker(self, key, value):
        v = (value or "").strip().lower()
        if v not in VALID_SPEAKERS:
            raise ValueError(f"Invalid speaker '{value}'.")
        return v

    @validates("incident_type")
    def _validate_incident_type(self, key, value):
        v = (value or "caller_violation").strip().lower()
        if v not in VALID_INCIDENT_TYPES:
            raise ValueError(f"Invalid incident_type '{value}'.")
        return v

    @validates("severity")
    def _validate_severity(self, key, value):
        v = (value or "low").strip().lower()
        if v not in VALID_SEVERITIES:
            raise ValueError(f"Invalid severity '{value}'.")
        return v

    @validates("strike_status")
    def _validate_strike_status(self, key, value):
        v = (value or "none").strip().lower()
        if v not in VALID_VIOLATION_STRIKE_STATUSES:
            raise ValueError(f"Invalid strike_status '{value}'.")
        return v

    @validates("review_status")
    def _validate_review_status(self, key, value):
        v = (value or "pending").strip().lower()
        if v not in VALID_REVIEW_STATUSES:
            raise ValueError(f"Invalid review_status '{value}'.")
        return v


class CallerSafetyStrike(Base):
    __tablename__ = "caller_safety_strikes"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    business_id = Column(
        Uuid,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    violation_id = Column(
        Uuid,
        ForeignKey("caller_violations.id", ondelete="CASCADE"),
        nullable=False,
    )
    caller_phone = Column(String(50), nullable=False)
    call_id = Column(
        Uuid,
        ForeignKey("calls.id", ondelete="SET NULL"),
        nullable=True,
    )
    strike_number = Column(Integer, nullable=False, default=1)
    severity = Column(String(32), nullable=False, default="high")
    status = Column(String(32), nullable=False, default="active")  # active | expired | revoked
    issued_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    revoke_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("violation_id", name="uq_caller_safety_strikes_violation_id"),
        Index("ix_caller_safety_strikes_biz_phone_status", "business_id", "caller_phone", "status"),
        Index("ix_caller_safety_strikes_biz_phone_issued", "business_id", "caller_phone", "issued_at"),
        Index("ix_caller_safety_strikes_biz_created", "business_id", "created_at"),
    )

    business = relationship("Business")
    call = relationship("Call")
    revoker = relationship("Profile", foreign_keys=[revoked_by])
    violation = relationship("CallerViolation", back_populates="strike")

    @validates("caller_phone")
    def _validate_phone(self, key, value):
        return normalize_e164_phone(value)

    @validates("status")
    def _validate_status(self, key, value):
        v = (value or "active").strip().lower()
        if v not in VALID_STRIKE_STATUSES:
            raise ValueError(f"Invalid strike status '{value}'.")
        return v

    @validates("severity")
    def _validate_severity(self, key, value):
        v = (value or "high").strip().lower()
        if v not in VALID_SEVERITIES:
            raise ValueError(f"Invalid severity '{value}'.")
        return v


class CallerBlocklist(Base):
    __tablename__ = "caller_blocklist"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    business_id = Column(
        Uuid,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    caller_phone = Column(String(50), nullable=False)
    block_type = Column(String(32), nullable=False, default="temporary")  # temporary | permanent
    status = Column(String(32), nullable=False, default="active")  # active | expired | revoked
    source = Column(String(32), nullable=False, default="automatic")  # automatic | manual | severe_threat
    reason = Column(Text, nullable=False)
    violation_id = Column(
        Uuid,
        ForeignKey("caller_violations.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    blocked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    revoke_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_caller_blocklist_biz_phone_status", "business_id", "caller_phone", "status"),
        Index("ix_caller_blocklist_biz_status_created", "business_id", "status", "created_at"),
        Index("ix_caller_blocklist_biz_created", "business_id", "created_at"),
        Index(
            "uq_caller_blocklist_active_phone",
            "business_id",
            "caller_phone",
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )

    business = relationship("Business")
    violation = relationship("CallerViolation")
    creator = relationship("Profile", foreign_keys=[created_by])
    revoker = relationship("Profile", foreign_keys=[revoked_by])

    @validates("caller_phone")
    def _validate_phone(self, key, value):
        return normalize_e164_phone(value)

    @validates("block_type")
    def _validate_block_type(self, key, value):
        v = (value or "temporary").strip().lower()
        if v not in VALID_BLOCK_TYPES:
            raise ValueError(f"Invalid block_type '{value}'.")
        return v

    @validates("status")
    def _validate_status(self, key, value):
        v = (value or "active").strip().lower()
        if v not in VALID_BLOCK_STATUSES:
            raise ValueError(f"Invalid block status '{value}'.")
        return v

    @validates("source")
    def _validate_source(self, key, value):
        v = (value or "automatic").strip().lower()
        if v not in VALID_BLOCK_SOURCES:
            raise ValueError(f"Invalid block source '{value}'.")
        return v


class CallerSafetyEvent(Base):
    __tablename__ = "caller_safety_events"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    business_id = Column(
        Uuid,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    call_id = Column(
        Uuid,
        ForeignKey("calls.id", ondelete="SET NULL"),
        nullable=True,
    )
    violation_id = Column(
        Uuid,
        ForeignKey("caller_violations.id", ondelete="SET NULL"),
        nullable=True,
    )
    block_id = Column(
        Uuid,
        ForeignKey("caller_blocklist.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_id = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    caller_phone = Column(String(50), nullable=True)
    event_type = Column(String(64), nullable=False)
    details = Column(JSONType, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_caller_safety_events_biz_created", "business_id", "created_at"),
        Index("ix_caller_safety_events_biz_call", "business_id", "call_id"),
    )

    business = relationship("Business")
    call = relationship("Call")
    violation = relationship("CallerViolation")
    block = relationship("CallerBlocklist")
    actor = relationship("Profile", foreign_keys=[actor_id])

    @validates("caller_phone")
    def _validate_phone(self, key, value):
        return normalize_e164_phone(value) if value is not None and str(value).strip() else None
