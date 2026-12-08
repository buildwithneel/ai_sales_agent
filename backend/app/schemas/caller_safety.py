from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


SUPPORTED_LANG_VALUES = {"en", "hi", "hinglish", "gu"}


class CallerSafetySettingsResponse(BaseModel):
    id: UUID
    business_id: UUID
    enabled: bool
    monitor_caller: bool
    monitor_agent: bool
    supported_languages: List[str]
    warning_threshold: int
    block_threshold: int
    strike_window_days: int
    default_block_hours: int
    min_confidence: float
    severe_threat_immediate_block: bool
    updated_by: Optional[UUID] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class CallerSafetySettingsUpdate(BaseModel):
    enabled: Optional[bool] = None
    monitor_caller: Optional[bool] = None
    monitor_agent: Optional[bool] = None
    supported_languages: Optional[List[str]] = None
    warning_threshold: Optional[int] = Field(None, ge=1, le=5)
    block_threshold: Optional[int] = Field(None, ge=1, le=10)
    strike_window_days: Optional[int] = Field(None, ge=1, le=365)
    default_block_hours: Optional[int] = Field(None, ge=1, le=8760)
    min_confidence: Optional[float] = Field(None, ge=0.50, le=0.99)
    severe_threat_immediate_block: Optional[bool] = None

    @field_validator("supported_languages")
    @classmethod
    def validate_languages(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        cleaned = []
        for lang in v:
            code = str(lang).strip().lower()
            if code not in SUPPORTED_LANG_VALUES:
                raise ValueError(
                    f"Unsupported language '{lang}'. Supported: {sorted(SUPPORTED_LANG_VALUES)}"
                )
            if code not in cleaned:
                cleaned.append(code)
        if not cleaned:
            raise ValueError("At least one supported language must be selected.")
        return cleaned


class CallerViolationResponse(BaseModel):
    id: UUID
    business_id: UUID
    call_id: Optional[UUID] = None
    lead_id: Optional[UUID] = None
    call_session_ref: Optional[str] = None
    caller_phone: Optional[str] = None
    speaker: str
    speaker_confidence: Optional[float] = None
    incident_type: str
    language: str
    category: str
    target: Optional[str] = None
    severity: str
    confidence: float
    is_quoted: bool
    is_negated: bool
    is_targeted: bool
    matched_terms: List[str] = Field(default_factory=list)
    transcript_excerpt: str
    normalized_excerpt: Optional[str] = None
    context_window: Optional[List[Dict[str, Any]]] = None
    evidence: Optional[str] = None
    recommended_action: str
    enforcement_action: str
    strike_status: str
    review_status: str
    reviewed_by: Optional[UUID] = None
    reviewed_at: Optional[datetime] = None
    review_reason: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ViolationReviewRequest(BaseModel):
    decision: Literal["confirmed", "dismissed"]
    review_reason: str = Field(..., min_length=3, max_length=1000)

    @field_validator("review_reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        clean = v.strip()
        if len(clean) < 3:
            raise ValueError("review_reason must be at least 3 characters.")
        return clean


class CallerBlocklistResponse(BaseModel):
    id: UUID
    business_id: UUID
    caller_phone: str
    block_type: str
    status: str
    source: str
    reason: str
    violation_id: Optional[UUID] = None
    violation_count: int = 0
    created_by: Optional[UUID] = None
    blocked_at: datetime
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    revoked_by: Optional[UUID] = None
    revoke_reason: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ManualBlockCreateRequest(BaseModel):
    caller_phone: str = Field(..., min_length=7, max_length=32)
    block_type: Literal["temporary", "permanent"] = "temporary"
    duration_hours: Optional[int] = Field(24, ge=1, le=8760)
    reason: str = Field(..., min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        clean = v.strip()
        if len(clean) < 3:
            raise ValueError("reason must be at least 3 characters.")
        return clean


class RevokeBlockRequest(BaseModel):
    revoke_reason: str = Field(..., min_length=3, max_length=1000)

    @field_validator("revoke_reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        clean = v.strip()
        if len(clean) < 3:
            raise ValueError("revoke_reason must be at least 3 characters.")
        return clean


class CallerSafetyEventResponse(BaseModel):
    id: UUID
    event_type: str
    caller_phone: Optional[str] = None
    call_id: Optional[UUID] = None
    violation_id: Optional[UUID] = None
    block_id: Optional[UUID] = None
    details: Optional[Dict[str, Any]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CallerSafetyStatisticsResponse(BaseModel):
    business_id: UUID
    caller_violations_count: int
    ai_output_incidents_count: int
    active_blocks_count: int
    active_strikes_count: int
    warnings_issued_count: int
    confirmed_count: int
    dismissed_count: int
    pending_review_count: int
    false_positive_rate: float
    violations_by_language: Dict[str, int]
    violations_by_severity: Dict[str, int]
    recent_events: List[CallerSafetyEventResponse] = Field(default_factory=list)
