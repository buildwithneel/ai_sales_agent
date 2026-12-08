"""
Shared Telephony & Voice Pipeline Integration Hooks for Caller Safety and AI Guardrails.

Provides:
- CallerBlockedError (subclass of ValueError for clean HTTP 400/403 propagation)
- ensure_outbound_allowed(): unified pre-dial blocklist check for manual, campaign, retry, redial, and follow-up calls
- filter_ai_speech_output(): unified pre-TTS AI guardrail check
- parse_call_transcript_context(): extracts recent turns for context window
"""

from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.caller_safety import CallerBlocklist, CallerSafetyEvent
from app.services.safety.ai_guardrail_service import AIGuardrailDecision, AIOutputGuardrailService
from app.services.safety.blocklist_service import CallerBlocklistService

logger = logging.getLogger("sales_platform.safety_telephony")


class CallerBlockedError(ValueError):
    """Raised when an outbound call attempt targets an actively blocked caller in the workspace."""

    def __init__(
        self,
        message: str,
        caller_phone: Optional[str] = None,
        block_id: Optional[UUID] = None,
        expires_at: Optional[datetime] = None,
    ):
        super().__init__(message)
        self.caller_phone = caller_phone
        self.block_id = block_id
        self.expires_at = expires_at


def ensure_outbound_allowed(
    db: Optional[Session],
    business_id: Optional[UUID],
    caller_phone: Optional[str],
    context_label: str = "outbound_call",
    call_id: Optional[UUID] = None,
    actor_id: Optional[UUID] = None,
) -> Tuple[bool, Optional[CallerBlocklist]]:
    """
    Verifies that `caller_phone` is not actively blocked in `business_id` before initiating a call.
    Raises CallerBlockedError if blocked; returns (True, None) otherwise.
    """
    if db is None or business_id is None or not caller_phone:
        return True, None

    blocked, blk = CallerBlocklistService.is_blocked(
        db=db,
        business_id=business_id,
        caller_phone=caller_phone,
    )
    if blocked and blk is not None:
        try:
            db.add(
                CallerSafetyEvent(
                    business_id=business_id,
                    call_id=call_id,
                    block_id=blk.id,
                    actor_id=actor_id,
                    caller_phone=blk.caller_phone,
                    event_type="outbound_call_blocked",
                    details={
                        "context": context_label,
                        "block_type": blk.block_type,
                        "source": blk.source,
                        "reason": blk.reason,
                        "expires_at": blk.expires_at.isoformat() if blk.expires_at else None,
                    },
                    created_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
        except Exception as exc:
            logger.warning(f"[CallerSafety] Failed to record outbound_call_blocked event: {exc}")
            db.rollback()

        expiry_note = (
            f" until {blk.expires_at.isoformat()}"
            if blk.expires_at and blk.block_type == "temporary"
            else " (permanent)"
        )
        raise CallerBlockedError(
            f"Outbound call blocked by caller safety policy for {blk.caller_phone}{expiry_note}: {blk.reason}",
            caller_phone=blk.caller_phone,
            block_id=blk.id,
            expires_at=blk.expires_at,
        )

    return True, None


def filter_ai_speech_output(
    text: str,
    language: str = "en",
    db: Optional[Session] = None,
    business_id: Optional[UUID] = None,
    call_id: Optional[UUID] = None,
    lead_id: Optional[UUID] = None,
    call_session_ref: Optional[str] = None,
    caller_phone: Optional[str] = None,
    context_window: Optional[List[Dict[str, str]]] = None,
    dedupe_key: Optional[str] = None,
) -> AIGuardrailDecision:
    """Runs AIOutputGuardrailService before any AI text reaches TTS or telephony."""
    guard = AIOutputGuardrailService()
    return guard.inspect_and_filter(
        text=text,
        language=language,
        db=db,
        business_id=business_id,
        call_id=call_id,
        lead_id=lead_id,
        call_session_ref=call_session_ref,
        caller_phone=caller_phone,
        context_window=context_window,
        dedupe_key=dedupe_key,
    )


def parse_call_transcript_context(transcript_raw: Optional[str], limit: int = 4) -> List[Dict[str, str]]:
    """Extracts the last `limit` turns from a Call.transcript string or JSON array."""
    if not transcript_raw:
        return []
    raw = transcript_raw.strip()
    if raw.startswith("["):
        try:
            items = json.loads(raw)
            if isinstance(items, list):
                out = []
                for it in items[-limit:]:
                    if isinstance(it, dict) and it.get("text"):
                        out.append({
                            "speaker": str(it.get("speaker", "unknown")),
                            "text": str(it.get("text", "")),
                        })
                return out
        except Exception:
            pass

    turns: List[Dict[str, str]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("[Agent]:"):
            turns.append({"speaker": "agent", "text": line[len("[Agent]:"):].strip()})
        elif line.startswith("[Prospect]:"):
            turns.append({"speaker": "caller", "text": line[len("[Prospect]:"):].strip()})
    return turns[-limit:]
