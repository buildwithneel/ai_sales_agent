"""
Telephony API Routes for Vidur AI Sales Agent.
Bridges Twilio PSTN carrier trunking directly to YOUR OWN internal AI infrastructure:
- TTS: Sarvam Bulbul v4 / Edge-TTS (backend/tts/engine.py)
- LLM: Groq Cloud / Anthropic Claude / Sarvam (backend/ai/brain.py)
- STT: Sarvam Saaras v3 / Faster-Whisper (backend/stt/engine.py)
- PSTN: Twilio is strictly the carrier pipe (dialer, media streaming & audio delivery)
"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple, Union
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import STRICT_ENVIRONMENTS, get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.core.session_store import TTLScaledStore
from app.db.database import SessionLocal, get_db
from app.db.models.business import Business
from app.db.models.call import Call
from app.db.models.call_webhook_event import CallWebhookEvent
from app.db.models.lead import Lead
from app.schemas.call import CallResponse
from app.services.call_lifecycle import TERMINAL_STATES, validate_call_transition
from app.services.call_service import CallService
from app.services.calendly_service import CalendlyService
from app.services.safety import (
    CallerBlockedError,
    CallerSafetyPolicyService,
    filter_ai_speech_output,
    parse_call_transcript_context,
)
from app.services.telephony_audio import (
    get_audio_bytes,
    store_audio_bytes,
    synthesize_speech_to_wav,
)
from app.services.telephony_service import TelephonyService
from app.services.twilio_service import VOICEMAIL_SCRIPTS, TwilioService
from ai.brain import AIBrain

logger = logging.getLogger("sales_platform.telephony_api")
router = APIRouter(prefix="/telephony", tags=["Telephony"])

# TTL-bounded brain instances per call session (prevents unbounded RAM leaks & cross-call leaks)
_CALL_BRAINS: TTLScaledStore[AIBrain] = TTLScaledStore(max_items=256, ttl_seconds=1800.0)
_ACTIVE_TWILIO_STREAMS_LOCK = threading.Lock()
_ACTIVE_TWILIO_STREAMS: set[str] = set()
_MAX_STREAM_MSG_BYTES = 65536
_STREAM_IDLE_TIMEOUT_S = 60.0
_MAX_CONCURRENT_STREAMS = 64


def create_stream_token(call_id: str) -> str:
    """Create a short HMAC token binding a Twilio Media Stream WebSocket to a call_id."""
    secret = get_settings().SECRET_KEY
    return hmac.new(secret.encode("utf-8"), f"twilio-stream:{call_id}".encode("utf-8"), hashlib.sha256).hexdigest()


def _verify_twilio_request(request: Request, form_data: Dict[str, Any]) -> None:
    tw_sig = request.headers.get("X-Twilio-Signature") or request.headers.get("x-twilio-signature")
    if not TwilioService.validate_webhook_signature(str(request.url), dict(form_data), tw_sig):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Twilio webhook signature")


def _record_twilio_webhook_event(
    db: Session,
    call: Optional[Call],
    event_id: str,
    event_type: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Record a Twilio webhook event in CallWebhookEvent for replay/idempotency protection.
    Returns True if this is a new event, False if already processed.
    """
    if not call or not event_id:
        return True
    try:
        with db.begin_nested():
            db.add(
                CallWebhookEvent(
                    call_id=call.id,
                    provider="twilio",
                    event_id=event_id[:255],
                    event_type=event_type[:100],
                    payload_metadata=metadata or {},
                )
            )
            db.flush()
        return True
    except IntegrityError:
        return False


def is_human_transfer_requested(text: str) -> bool:
    """Detects if lead requests to speak with a human agent, team member, or Calendly booking link."""
    from app.services.calendly_service import is_human_transfer_requested as _detect_transfer
    return _detect_transfer(text)


def get_or_create_brain(
    call: Optional[Call],
    language: str = "en",
    session_key: Optional[str] = None,
) -> AIBrain:
    """Instantiates or retrieves conversational memory brain for a call session (never shared across calls)."""
    call_id_str = str(call.id) if call else (session_key or f"ephemeral-{uuid.uuid4().hex}")
    existing = _CALL_BRAINS.get(call_id_str)
    if existing is not None:
        return existing

    company_name = "your company"
    company_info = "Leading enterprise technology provider"
    products_services = "AI sales voice automation and autonomous telephony workflows"
    campaign_goal = "Qualify enterprise requirements and book a 20-min technical architecture demo"

    if call and call.lead:
        lead = call.lead
        company_name = lead.company_name or company_name
        if hasattr(lead, "business") and lead.business:
            company_info = lead.business.description or company_info
            products_services = lead.business.description or products_services
        if lead.requirement:
            campaign_goal = f"Understand requirement for '{lead.requirement}' and schedule demonstration"

    brain = AIBrain(
        company_info=company_info,
        products_services=products_services,
        campaign_goal=campaign_goal,
        agent_name="Alex",
        company_name=company_name,
        default_language=language,
    )
    try:
        brain.warm_up()
    except Exception as e:
        logger.warning(f"[Telephony Brain] Brain warm-up notice: {type(e).__name__}")

    _CALL_BRAINS.set(call_id_str, brain)
    return brain


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# REQUEST MODELS
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

class DialRequest(BaseModel):
    lead_id: Union[UUID, str] = Field(..., description="ID of the lead to dial (UUID or string)")
    to_phone: Optional[str] = Field(None, description="Destination phone number")
    from_phone: Optional[str] = Field(None, description="Caller ID phone number")
    language: str = Field(default="en", description="Conversation language (en, hi, mr, gu)")
    carrier: str = Field(default="twilio", description="Carrier backend: 'twilio' or 'exotel'")
    enable_amd: bool = Field(default=True, description="Enable answering machine detection")
    custom_pitch: Optional[str] = Field(None, description="Pre-generated dynamic opening pitch")


class AMDCheckRequest(BaseModel):
    carrier_answered_by: Optional[str] = Field(None, description="Twilio/Exotel AnsweredBy signal")
    initial_transcript: Optional[str] = Field(None, description="Greeting transcript text")
    greeting_duration_seconds: Optional[float] = Field(None, description="Length of greeting in seconds")


class VoicemailDropRequest(BaseModel):
    call_id: Union[UUID, str] = Field(..., description="Active call ID")
    language: str = Field(default="en", description="Voicemail audio language")
    custom_message: Optional[str] = Field(None, description="Optional custom voicemail text")


class RetryCheckRequest(BaseModel):
    call_id: Union[UUID, str] = Field(..., description="Unanswered call ID")
    max_retries: int = Field(default=3, ge=1, le=10)
    retry_interval_minutes: int = Field(default=15, ge=1, le=1440)


class CallbackScheduleRequest(BaseModel):
    lead_id: Union[UUID, str] = Field(..., description="Lead ID")
    callback_time_iso: str = Field(..., description="ISO 8601 timestamp for callback")
    prospect_timezone: str = Field(default="Asia/Kolkata", description="Prospect's local timezone")
    notes: Optional[str] = Field(None, description="Context or notes for the callback")


class SendSmsRequest(BaseModel):
    call_id: Union[UUID, str] = Field(..., description="Call ID to associate with SMS")
    message: str = Field(..., max_length=1600, description="SMS message body")


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# CONFIG & VERIFICATION
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.get("/config", summary="Get carrier trunking configuration & Twilio readiness")
def get_carrier_config(current_user: AuthenticatedUser = Depends(get_current_user)):
    return TelephonyService.get_carrier_config()


@router.post("/twilio/verify", summary="Verify Twilio credentials against Twilio REST API")
def verify_twilio_credentials(current_user: AuthenticatedUser = Depends(get_current_user)):
    return TwilioService.verify_credentials()


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# SERVE INTERNAL TTS AUDIO TO TWILIO VIA <PLAY>
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.get("/audio/{audio_id}.wav", summary="Serve synthesized TTS audio for Twilio carrier playback", operation_id="get_telephony_audio_file")
@router.head("/audio/{audio_id}.wav", include_in_schema=False)
def get_telephony_audio(audio_id: str, request: Request):
    """
    Twilio fetches this endpoint to play audio generated by YOUR internal TTS engine
    (Sarvam Bulbul v4 / Edge-TTS) into the prospect's telephone call.
    """
    wav_bytes = get_audio_bytes(audio_id)
    if not wav_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audio file not found or expired")

    headers = {
        "Content-Length": str(len(wav_bytes)),
        "Accept-Ranges": "bytes",
        "Content-Type": "audio/wav",
        "Cache-Control": "public, max-age=3600",
    }
    if request.method == "HEAD":
        return Response(content=b"", media_type="audio/wav", headers=headers)
    return Response(content=wav_bytes, media_type="audio/wav", headers=headers)


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# PSTN OUTBOUND DIALING
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.post("/dial", response_model=CallResponse, status_code=status.HTTP_201_CREATED, summary="Place outbound PSTN carrier call")
def dial_outbound(
    request: DialRequest,
    req: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        base_url = TwilioService.get_public_base_url(fallback_url=str(req.base_url))

        call = TelephonyService.dial_outbound(
            db=db,
            lead_id=request.lead_id,
            owner_id=current_user.id,
            to_phone=request.to_phone,
            from_phone=request.from_phone,
            language=request.language,
            carrier=request.carrier,
            enable_amd=request.enable_amd,
            webhook_base_url=base_url,
            custom_pitch=request.custom_pitch,
        )
        return call
    except CallerBlockedError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


class CallLanguageUpdateRequest(BaseModel):
    language: str


@router.post("/calls/{call_id}/language", summary="Update active call language")
def update_call_language(
    call_id: str,
    request: CallLanguageUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Dynamically switches the active spoken language for an ongoing Twilio PSTN call owned by the user.
    """
    call = None
    try:
        call_uuid = uuid.UUID(str(call_id))
        call = CallService.get_call(db, call_uuid, owner_id=current_user.id)
    except Exception:
        call = db.scalars(
            select(Call)
            .join(Lead, Call.lead_id == Lead.id)
            .join(Business, Lead.business_id == Business.id)
            .where(Call.provider_call_id == str(call_id), Business.owner_id == current_user.id)
        ).first()

    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found.")

    clean_lang = request.language.strip().lower()
    if clean_lang not in ("en", "hi", "mr", "gu"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported language code.")

    call.language = clean_lang
    meta = dict(call.metadata_json or {})
    meta["language"] = clean_lang
    call.metadata_json = meta
    db.commit()
    logger.info(f"[Telephony] Switched active call {call.id} language to {clean_lang}")
    return {"status": "success", "call_id": str(call.id), "language": clean_lang}


@router.post("/calls/{call_id}/hangup", response_model=CallResponse, summary="Terminate active call session")
def hangup_call(
    call_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return TelephonyService.hangup_call(db=db, call_id=call_id, owner_id=current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/calls/{call_id}/redial", response_model=CallResponse, status_code=status.HTTP_201_CREATED, summary="Redial a previous call session (enforces caller safety blocklist)")
def redial_call(
    call_id: UUID,
    req: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        base_url = TwilioService.get_public_base_url(fallback_url=str(req.base_url))
        return TelephonyService.redial_call(
            db=db,
            call_id=call_id,
            owner_id=current_user.id,
            webhook_base_url=base_url,
        )
    except CallerBlockedError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/scheduled/{call_id}/dispatch", summary="Dispatch a scheduled retry/callback call (skips blocked callers cleanly)")
def dispatch_scheduled_call(
    call_id: UUID,
    req: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        base_url = TwilioService.get_public_base_url(fallback_url=str(req.base_url))
        return TelephonyService.dispatch_scheduled_call(
            db=db,
            call_id=call_id,
            owner_id=current_user.id,
            webhook_base_url=base_url,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/twilio/sms", summary="Send SMS follow-up via Twilio")
def send_twilio_sms(
    request: SendSmsRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return TelephonyService.send_sms(
            db=db,
            call_id=request.call_id,
            owner_id=current_user.id,
            message=request.message,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# TWILIO VOICE WEBHOOK (TWIML) 窶� POWERED BY YOUR INTERNAL AI & TTS
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.post("/twilio/voice", summary="Twilio Voice connect webhook", operation_id="twilio_voice_connect")
@router.get("/twilio/voice", include_in_schema=False)
async def twilio_voice_webhook(
    request: Request,
    call_id: Optional[str] = Query(None),
    lang: str = Query("en"),
    db: Session = Depends(get_db),
):
    """
    Invoked by Twilio when the outbound call connects.
    Generates dynamic opening pitch using YOUR internal AIBrain (Ollama / Sarvam),
    synthesizes audio using YOUR internal TTSEngine (Sarvam Bulbul v4 / Edge-TTS),
    and instructs Twilio to <Play> it over the telephone.
    """
    form_data = {}
    if request.method == "POST":
        try:
            form_data = await request.form()
        except Exception:
            pass

    _verify_twilio_request(request, dict(form_data))

    call_sid = form_data.get("CallSid")
    answered_by = form_data.get("AnsweredBy", "")

    base_url = TwilioService.get_public_base_url(fallback_url=str(request.base_url))

    # Look up call session in database
    call = None
    if call_id:
        try:
            call_uuid = uuid.UUID(str(call_id))
            call = db.scalars(select(Call).where(Call.id == call_uuid)).first()
        except Exception:
            call = db.scalars(select(Call).where(Call.provider_call_id == str(call_id))).first()
    if not call and call_sid:
        call = db.scalars(select(Call).where(Call.provider_call_id == call_sid)).first()

    # Validate CallSid ownership when both call and call_sid are present
    if call and call_sid and call.provider_call_id and call.provider_call_id != call_sid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CallSid mismatch.")

    # Reject reopening already-terminated calls
    if call and call.status in TERMINAL_STATES:
        twiml = TwilioService.generate_audio_response_twiml(audio_url="", hangup=True, language=lang)
        return Response(content=twiml, media_type="application/xml")

    # 1. Answering Machine Detection (AMD) Handling
    if answered_by and any(m in answered_by.lower() for m in ["machine", "voicemail"]):
        logger.info(f"[Twilio AMD] Machine detected on call {call_id} ('{answered_by}'). Synthesizing voicemail drop.")
        voicemail_text = VOICEMAIL_SCRIPTS.get(lang.lower(), VOICEMAIL_SCRIPTS.get("en", "Hello, following up from Vidur AI."))
        audio_id, _ = synthesize_speech_to_wav(voicemail_text, language=lang)
        audio_url = f"{base_url}/api/telephony/audio/{audio_id}.wav"

        if call:
            validate_call_transition(call.status, "completed")
            meta = dict(call.metadata_json or {})
            meta["voicemail_dropped"] = True
            meta["carrier_answered_by"] = answered_by
            call.metadata_json = meta
            call.outcome = "voicemail left"
            call.status = "completed"
            call.completed_at = datetime.now(timezone.utc)
            call.transcript = f"[Answering Machine Tone]\n[Agent Voicemail Drop]: {voicemail_text}"
            db.commit()
            _CALL_BRAINS.delete(str(call.id))

        twiml = TwilioService.generate_audio_voicemail_twiml(audio_url=audio_url)
        return Response(content=twiml, media_type="application/xml")

    # 2. Human Pickup — Serve pre-synthesized opening pitch or synthesize on demand
    meta = dict(call.metadata_json or {}) if call else {}
    cached_audio_id = meta.get("opening_audio_id")
    opening_pitch = meta.get("opening_pitch")

    brain_session_key = f"twilio-sid:{call_sid}" if call_sid else None
    if cached_audio_id and get_audio_bytes(cached_audio_id):
        audio_id = cached_audio_id
        logger.info(f"[Twilio Voice] Instant dispatch: Serving pre-synthesized audio ({audio_id}) for call {call_id}")
        if opening_pitch:
            brain = get_or_create_brain(call, language=lang, session_key=brain_session_key)
            if not any(t.role == "agent" for t in brain.memory.turns):
                brain.memory.add_turn("agent", opening_pitch, lang)
            brain._prev_language = lang
    else:
        company_name = "your company"
        prospect_name = "there"
        requirement = ""
        if call and call.lead:
            company_name = call.lead.company_name or company_name
            prospect_name = call.lead.contact_name or prospect_name
            requirement = call.lead.requirement or ""

        brain = get_or_create_brain(call, language=lang, session_key=brain_session_key)
        if not opening_pitch:
            opening_pitch = brain.generate_dynamic_opening_pitch(
                prospect_name=prospect_name,
                company_name=company_name,
                requirement=requirement,
                language=lang,
            )

        if not any(t.role == "agent" for t in brain.memory.turns):
            brain.memory.add_turn("agent", opening_pitch, lang)
        brain._prev_language = lang

        try:
            opening_guard = filter_ai_speech_output(
                text=opening_pitch,
                language=lang,
                db=db,
                business_id=call.lead.business_id if (call and call.lead) else None,
                call_id=call.id if call else None,
                lead_id=call.lead_id if call else None,
                caller_phone=(call.metadata_json or {}).get("destination_phone") if call else None,
            )
            opening_pitch = opening_guard.output_text
        except Exception as guard_err:
            logger.warning(f"[Twilio Voice Safety] Guardrail notice (falling back to stateless filter): {guard_err}")
            try:
                opening_pitch = filter_ai_speech_output(text=opening_pitch, language=lang, db=None).output_text
            except Exception:
                pass

        audio_id, _ = synthesize_speech_to_wav(opening_pitch, language=lang)

    audio_url = f"{base_url}/api/telephony/audio/{audio_id}.wav"
    gather_url = f"{base_url}/api/telephony/twilio/gather?call_id={call.id if call else ''}&lang={lang}"

    if call:
        if call.status == "scheduled":
            validate_call_transition(call.status, "in_progress")
            call.status = "in_progress"
        if opening_pitch and not call.transcript:
            call.transcript = f"[Agent]: {opening_pitch}"
        if answered_by:
            meta["carrier_answered_by"] = answered_by
            call.metadata_json = meta
        db.commit()

    logger.info(f"[Twilio Voice] Serving opening pitch via internal TTS ({audio_url}) for call {call_id}")
    twiml = TwilioService.generate_audio_greeting_twiml(
        audio_url=audio_url,
        gather_action_url=gather_url,
        fallback_text=opening_pitch,
        language=lang,
    )
    return Response(content=twiml, media_type="application/xml")


# ──────────────────────────────────────────────────────────────────────────────
# TWILIO SPEECH GATHER (CONVERSATION LOOP) — POWERED BY YOUR INTERNAL LLM & TTS
# ──────────────────────────────────────────────────────────────────────────────

@router.post("/twilio/gather", summary="Twilio Speech Gather conversation turn webhook", operation_id="twilio_gather_turn")
@router.get("/twilio/gather", include_in_schema=False)
async def twilio_gather_webhook(
    request: Request,
    call_id: Optional[str] = Query(None),
    lang: str = Query("en"),
    db: Session = Depends(get_db),
):
    """
    Invoked by Twilio when prospect speaks on their phone.
    Passes prospect utterance to YOUR internal AIBrain (Ollama / Sarvam LLM),
    synthesizes response audio with YOUR internal TTSEngine,
    and returns TwiML <Play> to stream back into the call.
    """
    form_data = {}
    try:
        form_data = await request.form()
    except Exception:
        pass

    _verify_twilio_request(request, dict(form_data))

    speech_result = (form_data.get("SpeechResult") or "").strip()
    call_sid = form_data.get("CallSid")

    base_url = TwilioService.get_public_base_url(fallback_url=str(request.base_url))

    call = None
    if call_id:
        try:
            call_uuid = uuid.UUID(str(call_id))
            call = db.scalars(select(Call).where(Call.id == call_uuid)).first()
        except Exception:
            call = db.scalars(select(Call).where(Call.provider_call_id == str(call_id))).first()
    if not call and call_sid:
        call = db.scalars(select(Call).where(Call.provider_call_id == call_sid)).first()

    # 1. Determine active call language: check call.language, then query param, default 'en'
    current_lang = "en"
    if call and call.language:
        current_lang = call.language.lower()
    elif lang:
        current_lang = lang.lower()

    # 2. Check if prospect text indicates a dynamic language switch (EN, HI, GU, MR)
    from ai.language import resolve_turn_language
    current_lang = resolve_turn_language(
        transcript=speech_result,
        stt_language=None,
        fallback_language=current_lang,
    )

    if call and call.language != current_lang:
        call.language = current_lang
        db.commit()

    next_gather_url = f"{base_url}/api/telephony/twilio/gather?call_id={call.id if call else ''}&lang={current_lang}"

    # Helper to detect concluding farewell from the AI agent
    def is_agent_farewell(text: str) -> bool:
        if not text:
            return False
        import re
        t_low = text.lower().strip()
        farewell_phrases = [
            "have a great day", "have a wonderful day", "have a good day", "goodbye", "good bye", "take care",
            "thank you so much for your time", "thank you for your time", "enjoy the rest of your day", "talk to you soon",
            "alvida", "aapka din shubh ho", "shubh din", "aavjo", "dhanyavaad", "namaste",
            "\u0906\u092a\u0915\u093e \u0926\u093f\u0928 \u0936\u0941\u092d \u0939\u094b",
            "\u0905\u0932\u0935\u093f\u0926\u093e",
            "\u0927\u0928\u094d\u092f\u0935\u093e\u0926",
            "\u0a86\u0ab5\u0a9c\u0acb",
            "\u0aa4\u0aae\u0abe\u0ab0\u0acb \u0aa6\u0abf\u0ab5\u0ab8 \u0ab8\u0abe\u0ab0\u0acb \u0ab0\u0ab9\u0acb",
            "\u0926\u093f\u0935\u0938 \u091a\u093e\u0902\u0917\u0932\u093e \u091c\u093e\u0913",
            "\u0915\u093e\u0933\u091c\u0940 \u0918\u094d\u092f\u093e"
        ]
        return any(p in t_low or p in text for p in farewell_phrases)

    # Handle silence / no speech captured
    if not speech_result:
        fallback_prompts = {
            "en": "I didn't quite hear that. Would you like me to send you our solution brief and schedule a demo?",
            "hi": "\u092e\u0941\u091d\u0947 \u0906\u092a\u0915\u0940 \u0906\u0935\u093e\u091c\u093c \u0938\u094d\u092a\u0937\u094d\u091f \u0928\u0939\u0940\u0902 \u0906\u0908\u0964 \u0915\u094d\u092f\u093e \u092e\u0948\u0902 \u0906\u092a\u0915\u094b \u0908\u092e\u0947\u0932 \u092a\u0930 \u091c\u093e\u0928\u0915\u093e\u0930\u0940 \u092d\u0947\u091c \u0938\u0915त\u093e \u0939\u0942\u0901?",
            "gu": "\u0aae\u0aa8\u0ac7 \u0aa4\u0aae\u0abe\u0ab0\u0acb \u0a85\u0ab5\u0abe\u0a9c \u0aac\u0ab0\u0abe\u0aac\u0ab0 \u0ab8\u0a82\u0aad\u0ab3\u0abe\u0aaf\u0acb \u0aa8\u0aa5\u0ac0. \u0ab6\u0ac1\u0a82 \u0ab9\u0ac1\u0a82 \u0aa4\u0aae\u0aa8\u0ac7 \u0a88\u0aae\u0ac7\u0a87\u0ab2 \u0aae\u0acb\u0a95\u0ab2\u0ac0 \u0a86\u0aaa\u0ac1\u0a82?",
            "mr": "\u092e\u0932\u093e \u0924\u0941\u092eचा \u0906\u0935\u093e\u091c \u0938\u094d\u092a\u0937\u094d\u091f \u0906ला \u0928ाही. \u092e\u0940 \u0908\u092e\u0947लवर \u092eाहिती \u092aाठवू \u0915ा?",
        }
        fallback_prompt = fallback_prompts.get(current_lang, fallback_prompts["en"])

        audio_id, _ = synthesize_speech_to_wav(fallback_prompt, language=current_lang)
        audio_url = f"{base_url}/api/telephony/audio/{audio_id}.wav"
        twiml = TwilioService.generate_audio_response_twiml(
            audio_url=audio_url,
            next_gather_url=next_gather_url,
            hangup=False,
            language=current_lang,
        )
        return Response(content=twiml, media_type="application/xml")

    # 3. Caller Safety Check on finalized prospect speech + Check exit/transfer intents
    lower_speech = speech_result.lower()
    safety_handled = False
    should_hangup = False
    outcome = None
    ai_reply = ""

    business_id = call.lead.business_id if (call and call.lead) else None
    caller_phone = (
        (call.metadata_json or {}).get("destination_phone")
        if call and isinstance(call.metadata_json, dict)
        else None
    ) or (call.lead.contact_phone if (call and call.lead) else None) or form_data.get("From")

    if business_id:
        seq_num = (
            form_data.get("SequenceNumber")
            or request.headers.get("I-Twilio-Idempotency-Token")
            or request.headers.get("X-Twilio-Idempotency-Token")
            or request.headers.get("Idempotency-Key")
        )
        dedupe_key = (
            f"twilio:{call_sid or (call.id if call else 'anon')}:{seq_num}"
            if seq_num
            else None
        )
        stt_conf_raw = form_data.get("Confidence")
        try:
            stt_conf = float(stt_conf_raw) if stt_conf_raw is not None else None
        except (TypeError, ValueError):
            stt_conf = None

        raw_speaker = str(form_data.get("Speaker") or "caller").strip()
        spk_conf_raw = form_data.get("SpeakerConfidence")
        try:
            spk_conf = float(spk_conf_raw) if spk_conf_raw is not None else None
        except (TypeError, ValueError):
            spk_conf = 0.0
        is_mixed_audio = str(form_data.get("IsMixedAudio") or "").strip().lower() in ("true", "1", "yes")
        # Twilio <Gather> captures exclusively the remote PSTN leg unless overridden as unknown/mixed/agent
        is_deterministic_gather = (
            raw_speaker.lower() in ("caller", "prospect", "customer", "user", "lead", "inbound_caller")
            and not is_mixed_audio
            and spk_conf is None
        )

        ctx_turns = parse_call_transcript_context(call.transcript if call else None, limit=3)
        recent_agent = next((t["text"] for t in reversed(ctx_turns) if t["speaker"] == "agent"), None)

        try:
            safety_policy = CallerSafetyPolicyService()
            safety_decision = safety_policy.evaluate_caller_utterance(
                db=db,
                business_id=business_id,
                caller_phone=caller_phone,
                text=speech_result,
                call_id=call.id if call else None,
                lead_id=call.lead_id if call else None,
                call_session_ref=call_sid or (str(call.id) if call else None),
                raw_speaker=raw_speaker,
                speaker_confidence=spk_conf,
                stt_confidence=stt_conf,
                is_mixed_audio=is_mixed_audio,
                recent_agent_utterance=recent_agent,
                language_hint=current_lang,
                context_window=ctx_turns,
                dedupe_key=dedupe_key,
                deterministic_channel=is_deterministic_gather,
            )

            if safety_decision.action == "terminate_and_block":
                safety_handled = True
                should_hangup = True
                outcome = "safety_terminated"
                ai_reply = safety_decision.termination_message or "Ending this call now."
                if call and call.provider_call_id:
                    try:
                        TwilioService.hangup_call(call.provider_call_id)
                    except Exception as hang_err:
                        logger.warning(f"[Twilio Safety] Hangup notification warning: {hang_err}")
            elif safety_decision.action == "warn":
                safety_handled = True
                should_hangup = False
                outcome = None
                ai_reply = safety_decision.warning_message or "Please keep the conversation respectful."
        except Exception as safety_err:
            # Classification/policy failure must NEVER crash an active live call
            logger.warning(f"[Twilio Safety] Policy evaluation error (continuing call safely): {safety_err}")

    # Check if user requested to cut/end/hangup the call
    cut_call_keywords = [
        # English
        "cut the call", "cut call", "cut this call", "cut it", "cut phone", "cut the phone", "cut",
        "hang up", "hangup", "hang the call", "disconnect", "disconnect the call",
        "end the call", "end call", "stop the call", "stop call", "stop calling", "i have to go",
        "bye", "goodbye", "good bye", "byebye", "see you", "not interested", "dont call", "don't call",
        "leave me alone", "wrong number", "remove my number",
        # Hindi / Hinglish
        "call kaat do", "call kato", "call kaato", "call kaat", "phone kaat do", "phone kato", "phone kaato",
        "phone rakho", "phone rakh do", "phone rakh", "call cut", "phone cut", "call cut karo", "phone cut karo",
        "band karo", "call band karo", "alvida", "chalo bye", "baad mein baat",
        "\u0905\u0932\u0935\u093f\u0926\u093e", "\u092c\u093e\u092f", "\u092b\u094b\u0928 \u0930\u0916\u094b", "\u092b\u094b\u0928 \u0930\u0916 \u0926\u094b",
        "\u0915\u0949\u0932 \u0915\u093e\u091f\u094b", "\u0915\u0949\u0932 \u0915\u093e\u091f \u0926\u094b", "\u0915\u093e\u091f \u0926\u094b",
        "\u092b\u094b\u0928 \u0915\u093e\u091f \u0926\u094b", "\u092c\u0902\u0926 \u0915\u0930\u094b", "\u0928\u0939\u0940\u0902 \u091a\u093e\u0939\u093f\u090f",
        # Gujarati / Gujlish
        "phone muko", "phone muki dyo", "phone muki do", "call kato", "call kaapo", "call cut", "call cut karo",
        "bandh karo", "aavjo", "chalo aavjo", "nathi joitu",
        "\u0aab\u0acb\u0aa8 \u0aae\u0ac2\u0a95\u0acb", "\u0aab\u0acb\u0aa8 \u0aae\u0ac2\u0a95\u0ac0 \u0aa6\u0acb", "\u0a95\u0acd\u0a95\u0ac9\u0ab2 \u0a95\u0abe\u0aaa\u0acb",
        "\u0a95\u0acd\u0a95\u0ac9\u0ab2 \u0a95\u0a9f \u0a95\u0ab0\u0acb", "\u0a95\u0a9f \u0a95\u0ab0\u0acb", "\u0a95\u0abe\u0aaa\u0acb",
        "\u0aac\u0a82\u0aa7 \u0a95\u0ab0\u0acb", "\u0a86\u0ab5\u0a9c\u0acb", "\u0aac\u0abe\u0aaf", "\u0aa8\u0aa5\u0ac0 \u0a9c\u0acb\u0a88\u0aa4\u0ac1\u0a82",
        # Marathi / Marathlish
        "phone theva", "phone thev", "call thambva", "call cut kara", "call band kara", "nirop",
        "\u092b\u094b\u0928 \u0920\u0947\u0935\u093e", "\u0915\u0949\u0932 \u0925\u093e\u0902\u092c\u0935\u093e", "\u0915\u0949\u0932 \u0915\u091f \u0915\u0930\u093e",
        "\u0915\u0949\u0932 \u092c\u0902\u0926 \u0915\u0930\u093e", "\u0928\u093f\u0930\u094b\u092a", "\u092c\u093e\u092f",
    ]
    is_cut_call = any(k in lower_speech for k in cut_call_keywords)
    if not is_cut_call:
        import re
        patterns = [
            r"\b(cut|hang\s*up|disconnect|end|close|stop)\b.*\b(call|phone|line)\b",
            r"\b(call|phone)\b.*\b(cut|kaat|kato|kaato|rakh|rakho|muko|muki|kaapo|end|band|disconnect|stop)\b",
            r"\b(cut\s*the\s*call|cut\s*call|cut\s*it|hang\s*up|disconnect)\b",
            r"\b(please|can you|just)\b.*\b(cut|hang up|disconnect|end)\b",
            r"\b(bye|goodbye|byebye|alvida|aavjo)\b",
        ]
        is_cut_call = any(re.search(pat, lower_speech) for pat in patterns)

    if safety_handled:
        pass
    elif is_cut_call:
        logger.info(f"[Twilio Gather] User requested to cut call (chars={len(speech_result)}). Disconnecting gracefully.")
        should_hangup = True
        outcome = "call_ended_by_user"

        if current_lang == "hi":
            ai_reply = "\u091c\u0940 \u092c\u093f\u0932\u094d\u0915\u0941\u0932, \u0906\u092a\u0915\u0947 \u0938\u092e\u092f \u0915\u0947 \u0932\u093f\u090f \u0927\u0928\u094d\u092f\u0935\u093e\u0926, \u0928\u092e\u0938\u094d\u0915\u093e\u0930!"
        elif current_lang == "gu":
            ai_reply = "\u0a9a\u0acb\u0a95\u0acd\u0a95\u0ab8, \u0aa4\u0aae\u0abe\u0ab0\u0abe \u0ab8\u0aae\u0aaf \u0aac\u0aa6\u0ab2 \u0a96\u0ac2\u0aac \u0a86\u0aad\u0abe\u0ab0. \u0a86\u0ab5\u0a9c\u0acb!"
        elif current_lang == "mr":
            ai_reply = "\u0928\u0915\u094d\u0915\u0940\u091a, \u0906\u092a\u0932\u094d\u092f\u093e \u0935\u0947\u0933\u093e\u092c\u0926\u094d\u0926\u0932 \u0927\u0928\u094d\u092f\u0935\u093e\u0926. \u0928\u092e\u0938\u094d\u0915\u093e\u0930!"
        else:
            ai_reply = "Understood. Thank you for your time, have a great day. Goodbye!"

    # 4. Check for human agent request (Calendly Link Dispatch)
    elif is_human_transfer_requested(speech_result):
        logger.info(f"[Twilio Gather] Human transfer requested by prospect (chars={len(speech_result)}). Dispatching Calendly link SMS.")
        should_hangup = True
        outcome = "human_transfer_requested"

        if current_lang == "hi":
            ai_reply = "\u092e\u0948\u0902 \u092c\u093f\u0932\u094d\u0915\u0941\u0932 \u0938\u092e\u091d\u0924\u093e \u0939\u0942\u0901! \u092e\u0948\u0902\u0928\u0947 \u0905\u092d\u0940 \u0906\u092a\u0915\u0947 \u092b\u093c\u094b\u0928 \u092a\u0930 \u090f\u0938\u090f\u092e\u090f\u0938 \u0914\u0930 \u0908\u092e\u0947\u0932 \u0926\u094d\u0935\u093e\u0930\u093e \u0939\u092e\u093e\u0930\u0940 \u091f\u0940\u092e \u0915\u093e \u0938\u0940\u0927\u093e \u0915\u0948\u0932\u0947\u0902\u0921\u0930 \u0932\u093f\u0902\u0915 \u092d\u0947\u091c \u0926\u093f\u092f\u093e \u0939\u0948\u0964 \u0927\u0928\u094d\u092f\u0935\u093e\u0926!"
        elif current_lang == "gu":
            ai_reply = "\u0ab9\u0ac1\u0a82 \u0aac\u0abf\u0ab2\u0a95\u0ac1\u0ab2 \u0ab8\u0aae\u0a9c\u0ac1\u0a82 \u0a9b\u0ac1\u0a82! \u0aae\u0ac7\u0a82 \u0aa4\u0aae\u0abe\u0ab0\u0abe \u0aab\u0acb\u0aa8 \u0aaa\u0ab0 SMS \u0a85\u0aa8\u0ac7 \u0a87\u0aae\u0ac7\u0a87\u0ab2 \u0aa6\u0acd\u0ab5\u0abe\u0ab0\u0abe \u0a85\u0aae\u0abe\u0ab0\u0ac0 \u0a9f\u0ac0\u0aae\u0aa8\u0ac0 \u0a95\u0ac7\u0ab2\u0ac7\u0aa8\u0acd\u0aa1\u0ab0 \u0ab2\u0abf\u0a82\u0a95 \u0aae\u0acb\u0a95\u0ab2\u0ac0 \u0a86\u0aaa\u0ac0 \u0a9b\u0ac7. \u0a86\u0aad\u0abe\u0ab0!"
        elif current_lang == "mr":
            ai_reply = "\u092e\u0932\u093e \u092a\u0942\u0930\u094d\u0923\u092a\u0923े \u0938म\u091cत\u0947! \u092e\u0940 \u0924ुमच्या \u092bोनवर \u090fसएमएस \u0906णि \u0908मेलद्वारे \u0925ेट \u0915ॅलेंडर \u0932िंक \u092aाठवली \u0906हे. \u0927न्यवाद!"
        else:
            ai_reply = "I completely understand! I've just sent a text message to your phone and an email with our team's direct calendar booking link so you can pick whatever time works best for you. Talk soon!"

        if call and call.lead_id:
            try:
                CalendlyService.dispatch_calendly_sms_and_track(
                    db=db,
                    lead_id=call.lead_id,
                    call_id=call.id,
                    language=current_lang,
                    server_base_url=base_url,
                    followup_hours=24.0,
                )
            except Exception as ex:
                logger.error(f"[Twilio Gather] Error dispatching Calendly SMS: {ex}")
    else:
        # Feed user speech into YOUR internal LLM (AIBrain)
        brain = get_or_create_brain(call, language=current_lang, session_key=(f"twilio-sid:{call_sid}" if call_sid else None))
        meta = call.metadata_json or {} if call else {}
        pitch = meta.get("opening_pitch")
        if pitch and not any(t.role == "agent" for t in brain.memory.turns):
            brain.memory.add_turn("agent", pitch, current_lang)
        brain._prev_language = current_lang
        logger.info(f"[Twilio Gather] Prospect [{current_lang}] speech received (chars={len(speech_result)}). Generating LLM response with internal brain...")

        try:
            sentences = list(brain.think(speech_result, detected_language=current_lang))
            ai_reply = " ".join(sentences).strip()
            if not ai_reply:
                ai_reply = brain._get_fallback_response(current_lang)
        except Exception as e:
            logger.error(f"[Twilio Gather] Brain thinking error ({e}). Using conversational fallback.")
            ai_reply = brain._get_fallback_response(current_lang)

        # 5. Detect call outcome / completion signals
        text_lower = speech_result.lower()
        should_hangup = False
        outcome = None

        if (
            is_cut_call
            or any(k in text_lower for k in ["not interested", "dont call", "don't call", "stop", "remove", "cut the call", "cut call", "bye", "hang up", "disconnect"])
            or is_agent_farewell(ai_reply)
        ):
            should_hangup = True
            outcome = "call_ended_by_user"
        elif any(k in text_lower for k in ["busy", "call back", "later", "driving", "meeting"]):
            should_hangup = True
            outcome = "callback_requested"
        elif any(k in text_lower for k in ["demo", "yes", "sure", "book", "schedule", "pricing", "interested"]):
            outcome = "meeting_booked"

    # 6. AI Output Guardrail check BEFORE TTS synthesis (never penalizes caller for AI incidents)
    if not safety_handled and ai_reply:
        ctx_for_ai = parse_call_transcript_context(call.transcript if call else None, limit=3)
        try:
            ai_guard = filter_ai_speech_output(
                text=ai_reply,
                language=current_lang,
                db=db,
                business_id=business_id,
                call_id=call.id if call else None,
                lead_id=call.lead_id if call else None,
                call_session_ref=call_sid or (str(call.id) if call else None),
                caller_phone=caller_phone,
                context_window=ctx_for_ai,
            )
            ai_reply = ai_guard.output_text
        except Exception as ai_guard_err:
            logger.warning(f"[Twilio Safety] AI guardrail fallback (stateless): {ai_guard_err}")
            try:
                ai_reply = filter_ai_speech_output(
                    text=ai_reply,
                    language=current_lang,
                    db=None,
                    context_window=ctx_for_ai,
                ).output_text
            except Exception:
                pass

    # 7. Synthesize response using YOUR internal TTSEngine (Sarvam Bulbul v4 / Edge-TTS)
    audio_id, _ = synthesize_speech_to_wav(ai_reply, language=current_lang)
    audio_url = f"{base_url}/api/telephony/audio/{audio_id}.wav"

    # 7. Record Transcript & State in DB
    if call:
        prev = call.transcript or ""
        call.transcript = f"{prev}\n[Prospect]: {speech_result}\n[Agent]: {ai_reply}".strip()
        if outcome:
            call.outcome = outcome
        if should_hangup:
            if call.status not in TERMINAL_STATES:
                validate_call_transition(call.status, "completed")
                call.status = "completed"
                call.completed_at = datetime.now(timezone.utc)
            _CALL_BRAINS.delete(str(call.id))
        db.commit()

    # 8. Return TwiML with <Play> pointing to your synthesized audio and dynamic language
    twiml = TwilioService.generate_audio_response_twiml(
        audio_url=audio_url,
        next_gather_url=next_gather_url if not should_hangup else None,
        hangup=should_hangup,
        language=current_lang,
    )
    return Response(content=twiml, media_type="application/xml")


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# TWILIO REAL-TIME MEDIA STREAM WEBSOCKET (DIRECT BIDIRECTIONAL AUDIO BRIDGE)
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.websocket("/twilio/stream/{call_id}")
async def twilio_media_stream_websocket(
    websocket: WebSocket,
    call_id: str,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """
    Twilio Media Stream bidirectional WebSocket endpoint.
    Requires a signed stream token (or valid Twilio signature), binds to a legitimate active call,
    rejects duplicate streams, enforces connection/payload/idle limits, and cleans up safely.
    """
    # 1. Authenticate stream handshake before accepting payload traffic
    expected_token = create_stream_token(call_id)
    token_ok = bool(token and hmac.compare_digest(token, expected_token))
    if not token_ok:
        tw_sig = websocket.headers.get("X-Twilio-Signature") or websocket.headers.get("x-twilio-signature")
        token_ok = bool(
            tw_sig and TwilioService.validate_webhook_signature(str(websocket.url), {}, tw_sig)
        )
    if not token_ok:
        await websocket.close(code=1008, reason="Unauthorized media stream")
        return

    # 2. Bind to a legitimate active Call record
    try:
        call_uuid = UUID(call_id)
    except (ValueError, TypeError):
        await websocket.close(code=1008, reason="Invalid call ID")
        return

    call = db.scalars(select(Call).where(Call.id == call_uuid)).first()
    if not call or call.status in TERMINAL_STATES:
        await websocket.close(code=1008, reason="Call not active")
        return
    expected_call_sid = call.provider_call_id

    # 3. Enforce concurrency limit and reject duplicate active streams for the same call
    with _ACTIVE_TWILIO_STREAMS_LOCK:
        if call_id in _ACTIVE_TWILIO_STREAMS:
            await websocket.close(code=1008, reason="Duplicate media stream")
            return
        if len(_ACTIVE_TWILIO_STREAMS) >= _MAX_CONCURRENT_STREAMS:
            await websocket.close(code=1013, reason="Media stream capacity exceeded")
            return
        _ACTIVE_TWILIO_STREAMS.add(call_id)

    await websocket.accept()
    logger.info(f"[Twilio Stream] Authenticated WebSocket connected for call session: {call_id}")

    stream_sid = None
    try:
        while True:
            try:
                message = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=_STREAM_IDLE_TIMEOUT_S,
                )
            except asyncio.TimeoutError:
                logger.warning(f"[Twilio Stream] Idle timeout for call: {call_id}")
                await websocket.close(code=1000, reason="Stream idle timeout")
                break

            if len(message.encode("utf-8")) > _MAX_STREAM_MSG_BYTES:
                logger.warning(f"[Twilio Stream] Oversized message rejected for call: {call_id}")
                await websocket.close(code=1009, reason="Payload too large")
                break

            try:
                data = json.loads(message)
            except json.JSONDecodeError:
                await websocket.close(code=1003, reason="Malformed JSON event")
                break

            if not isinstance(data, dict):
                await websocket.close(code=1003, reason="Invalid event envelope")
                break

            event = data.get("event")
            if event == "start":
                start_meta = data.get("start") or {}
                if not isinstance(start_meta, dict):
                    await websocket.close(code=1003, reason="Invalid start payload")
                    break
                incoming_call_sid = start_meta.get("callSid")
                if expected_call_sid and incoming_call_sid and incoming_call_sid != expected_call_sid:
                    await websocket.close(code=1008, reason="Mismatched CallSid")
                    break
                incoming_stream_sid = start_meta.get("streamSid")
                if stream_sid and incoming_stream_sid and incoming_stream_sid != stream_sid:
                    await websocket.close(code=1008, reason="Duplicate start streamSid")
                    break
                stream_sid = incoming_stream_sid or f"MZ-{uuid.uuid4().hex[:12]}"
                logger.info(f"[Twilio Stream] Stream started: {stream_sid}")

            elif event == "media":
                media_meta = data.get("media") or {}
                payload_b64 = media_meta.get("payload") if isinstance(media_meta, dict) else None
                if not isinstance(payload_b64, str) or len(payload_b64) > _MAX_STREAM_MSG_BYTES:
                    await websocket.close(code=1009, reason="Invalid media payload")
                    break
                try:
                    raw_audio = base64.b64decode(payload_b64, validate=True)
                except Exception:
                    await websocket.close(code=1003, reason="Invalid base64 audio")
                    break
                if len(raw_audio) > 32768:
                    await websocket.close(code=1009, reason="Audio frame exceeds limit")
                    break

            elif event == "stop":
                logger.info(f"[Twilio Stream] Stream stopped for call: {call_id}")
                break

    except WebSocketDisconnect:
        logger.info(f"[Twilio Stream] WebSocket disconnected for call: {call_id}")
    except Exception as e:
        logger.error(f"[Twilio Stream] WebSocket stream error ({type(e).__name__})")
    finally:
        with _ACTIVE_TWILIO_STREAMS_LOCK:
            _ACTIVE_TWILIO_STREAMS.discard(call_id)


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# TWILIO STATUS & AMD CALLBACKS
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.post("/twilio/status-callback", summary="Twilio Call Status Lifecycle webhook")
async def twilio_status_callback(
    request: Request,
    call_id: Optional[UUID] = Query(None),
    db: Session = Depends(get_db),
):
    form_data = dict(await request.form())
    _verify_twilio_request(request, form_data)

    call_sid = form_data.get("CallSid")
    call_status = (form_data.get("CallStatus") or "").strip().lower()
    call_duration = form_data.get("CallDuration")
    sequence_num = str(form_data.get("SequenceNumber") or "")

    call = None
    if call_id:
        call = db.scalars(select(Call).where(Call.id == call_id)).first()
    elif call_sid:
        call = db.scalars(select(Call).where(Call.provider_call_id == call_sid)).first()

    if not call:
        return {"status": "ignored", "reason": "call_not_found"}

    # Prevent an unrelated CallSid from modifying another user's call record
    if call_sid and call.provider_call_id and call.provider_call_id != call_sid:
        logger.warning(f"[Twilio Status] CallSid mismatch rejected for call {call.id}")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CallSid mismatch")

    event_id = f"status:{call_sid or call.id}:{call_status}:{sequence_num}"
    if not _record_twilio_webhook_event(
        db,
        call,
        event_id=event_id,
        event_type="twilio.status_callback",
        metadata={"call_status": call_status, "sequence": sequence_num},
    ):
        db.commit()
        return {"status": "duplicate", "call_id": str(call.id), "current_status": call.status}

    logger.info(f"[Twilio Status] Call {call.id}: {call_status}")

    # Synchronize state machine strictly via validate_call_transition
    target_status = None
    if call_status == "completed":
        target_status = "completed"
    elif call_status in ("busy", "no-answer"):
        target_status = "no_answer"
    elif call_status in ("failed", "canceled"):
        target_status = "failed"
    elif call_status == "in-progress":
        target_status = "in_progress"

    if target_status and call.status != target_status:
        try:
            validate_call_transition(call.status, target_status)
        except ValueError:
            db.commit()
            return {"status": "ignored_transition", "call_id": str(call.id), "current_status": call.status}

        call.status = target_status
        if target_status == "completed":
            call.completed_at = datetime.now(timezone.utc)
            if call_duration:
                try:
                    call.duration = int(call_duration)
                except (ValueError, TypeError):
                    pass
            _CALL_BRAINS.delete(str(call.id))
            db.commit()
            try:
                if call.lead and call.lead.business:
                    TelephonyService.generate_call_analysis(db, call.id, call.lead.business.owner_id)
            except Exception as e:
                logger.warning(f"[Twilio] Post-call analysis notice: {type(e).__name__}")
        elif target_status == "no_answer":
            call.outcome = "no_answer"
            _CALL_BRAINS.delete(str(call.id))
            db.commit()
            try:
                if call.lead and call.lead.business:
                    TelephonyService.process_unanswered_retry(db, call.id, call.lead.business.owner_id)
            except Exception as e:
                logger.warning(f"[Twilio] Retry schedule notice: {type(e).__name__}")
        elif target_status == "failed":
            _CALL_BRAINS.delete(str(call.id))
            db.commit()
        else:
            db.commit()
    else:
        db.commit()

    return {"status": "ok", "call_id": str(call.id), "current_status": call.status}


@router.post("/twilio/amd-callback", summary="Twilio AMD Answering Machine Detection webhook")
async def twilio_amd_callback(
    request: Request,
    call_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    form_data = dict(await request.form())
    _verify_twilio_request(request, form_data)

    answered_by = str(form_data.get("AnsweredBy") or "")
    call_sid = form_data.get("CallSid")

    call = None
    if call_id:
        try:
            call_uuid = UUID(str(call_id))
            call = db.scalars(select(Call).where(Call.id == call_uuid)).first()
        except Exception:
            call = db.scalars(select(Call).where(Call.provider_call_id == str(call_id))).first()
    if not call and call_sid:
        call = db.scalars(select(Call).where(Call.provider_call_id == call_sid)).first()

    if not call:
        return {"status": "ignored", "answered_by": answered_by}

    if call_sid and call.provider_call_id and call.provider_call_id != call_sid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CallSid mismatch")

    if not _record_twilio_webhook_event(
        db,
        call,
        event_id=f"amd:{call_sid or call.id}:{answered_by}",
        event_type="twilio.amd_callback",
        metadata={"answered_by": answered_by},
    ):
        db.commit()
        return {"status": "duplicate", "answered_by": answered_by}

    if answered_by and call.status not in TERMINAL_STATES:
        meta = dict(call.metadata_json or {})
        meta["carrier_answered_by"] = answered_by
        call.metadata_json = meta

        if any(m in answered_by.lower() for m in ["machine", "voicemail"]):
            try:
                validate_call_transition(call.status, "completed")
                call.outcome = "voicemail left"
                call.status = "completed"
                call.completed_at = datetime.now(timezone.utc)
                meta["voicemail_dropped"] = True
                call.metadata_json = meta
                _CALL_BRAINS.delete(str(call.id))
            except ValueError:
                pass

    db.commit()
    return {"status": "ok", "answered_by": answered_by}


# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏
# AMD, VOICEMAIL & RETRY UTILITIES
# 笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏笏

@router.post("/amd-detect", summary="Analyze Answering Machine Detection (AMD) signal")
def check_amd(
    request: AMDCheckRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    result = TelephonyService.detect_answering_machine(
        carrier_answered_by=request.carrier_answered_by,
        initial_transcript=request.initial_transcript,
        greeting_duration_seconds=request.greeting_duration_seconds,
    )
    return result.to_dict()


@router.post("/voicemail-drop", response_model=CallResponse, summary="Execute automated voicemail drop")
def drop_voicemail(
    request: VoicemailDropRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        call = TelephonyService.drop_voicemail(
            db=db,
            call_id=request.call_id,
            owner_id=current_user.id,
            language=request.language,
            custom_message=request.custom_message,
        )
        return call
    except CallerBlockedError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/retry-check", summary="Process unanswered call retry policy")
def process_retry(
    request: RetryCheckRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return TelephonyService.process_unanswered_retry(
            db=db,
            call_id=request.call_id,
            owner_id=current_user.id,
            max_retries=request.max_retries,
            retry_interval_minutes=request.retry_interval_minutes,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/schedule-callback", response_model=CallResponse, status_code=status.HTTP_201_CREATED, summary="Schedule callback in prospect timezone")
def schedule_callback(
    request: CallbackScheduleRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        call = TelephonyService.schedule_callback(
            db=db,
            lead_id=request.lead_id,
            owner_id=current_user.id,
            callback_time_iso=request.callback_time_iso,
            prospect_timezone=request.prospect_timezone,
            notes=request.notes,
        )
        return call
    except CallerBlockedError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
