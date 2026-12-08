#!/usr/bin/env python3
"""
FastAPI Server for AI Sales Voice Agent - MVP with Real Voice Interaction
When user clicks "Start Call", this actually runs the voice agent so they can talk to it
"""

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import asyncio
import json
import logging
import sys
import os
import time
import uuid
import threading
import queue

# Add current directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from pipeline.orchestrator import PipelineOrchestrator
from app.core.authorization import get_owned_call, get_owned_lead, is_admin, validate_safe_adapter_path
from app.core.config import STRICT_ENVIRONMENTS, get_settings, validate_production_config
from app.core.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from app.core.security import AuthenticatedUser, authenticate_bearer_token, get_current_user, require_role
from app.core.session_store import RedisSessionCoordinator, TTLScaledStore

from contextlib import asynccontextmanager

logger = logging.getLogger("sales_platform.api_server")
_WS_IDLE_TIMEOUT_S = 300.0
_WS_MAX_MSG_BYTES = 65536


def _on_session_evict(session_id: str, session: Dict[str, Any]) -> None:
    """Release pipeline resources and close tracked WebSocket connection lists on TTL/capacity eviction."""
    pipeline = session.get("pipeline")
    if pipeline is not None:
        try:
            pipeline._running = False
            if hasattr(pipeline, "audio") and pipeline.audio:
                pipeline.audio.stop_recording()
            if hasattr(pipeline, "unload_all"):
                pipeline.unload_all()
        except Exception:
            pass
    active_connections.pop(session_id, None)


def _assert_session_owner(session: Dict[str, Any], current_user: AuthenticatedUser) -> None:
    owner_id = session.get("ownerId")
    if owner_id != str(current_user.id) and not is_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to call session")


# Active call sessions with their pipelines and threads (TTL + capacity bounded)
active_sessions: TTLScaledStore[Dict[str, Any]] = TTLScaledStore(
    max_items=128,
    ttl_seconds=3600.0,
    on_evict=_on_session_evict,
)
session_coordinator = RedisSessionCoordinator()
active_connections: Dict[str, List[WebSocket]] = {}
main_loop: Optional[asyncio.AbstractEventLoop] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global main_loop
    main_loop = asyncio.get_running_loop()
    validate_production_config()
    app_settings = get_settings()
    env_lower = (app_settings.ENVIRONMENT or "development").strip().lower()
    try:
        from app.db.database import init_db
        import app.db.database as db_mod
        init_db()
        engine_type = "SQLite" if db_mod.is_sqlite else "PostgreSQL"
        logger.info(f"Database initialized successfully ({engine_type}).")
        if env_lower not in STRICT_ENVIRONMENTS:
            try:
                from seed_users import seed_dev_users
                from app.db.database import SessionLocal
                db = SessionLocal()
                try:
                    seed_dev_users(db)
                finally:
                    db.close()
            except Exception as seed_u_err:
                logger.warning(f"User seed notice: {type(seed_u_err).__name__}")
            try:
                from seed_discovery_leads import parse_and_seed_discovery_leads
                parse_and_seed_discovery_leads()
            except Exception as seed_err:
                logger.warning(f"Discovery lead seed notice: {type(seed_err).__name__}")
    except Exception as e:
        logger.warning(f"Database initialization warning: {type(e).__name__}")

    # Automated 24-hour Calendly follow-up re-call background worker
    async def _calendly_recall_background_worker():
        while True:
            try:
                await asyncio.sleep(60)  # Check every 60 seconds
                from app.db.database import SessionLocal
                from app.services.calendly_service import CalendlyService
                db_worker = SessionLocal()
                try:
                    CalendlyService.check_and_process_due_recalls(db_worker)
                finally:
                    db_worker.close()
            except asyncio.CancelledError:
                break
            except Exception as worker_err:
                logger.warning(f"[Calendly Worker Notice] {type(worker_err).__name__}")

    worker_task = asyncio.create_task(_calendly_recall_background_worker())

    yield

    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass
    active_sessions.clear()


_startup_settings = get_settings()
_is_strict_env = (_startup_settings.ENVIRONMENT or "").strip().lower() in STRICT_ENVIRONMENTS

app = FastAPI(
    title="AI Sales Voice Agent API",
    version="1.0.0",
    docs_url=None if _is_strict_env else "/docs",
    redoc_url=None if _is_strict_env else "/redoc",
    openapi_url=None if _is_strict_env else "/openapi.json",
    lifespan=lifespan,
)

# Trust X-Forwarded-* headers ONLY from configured trusted proxy hosts.
try:
    trusted_hosts = _startup_settings.TRUSTED_PROXY_HOSTS or ["127.0.0.1", "::1"]
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted_hosts)
except Exception:
    pass

# Allowed origins for localhost and deployed environments (never wildcard '*')
default_origins = [
    o for o in (_startup_settings.CORS_ORIGINS or [])
    if isinstance(o, str) and o.strip() and o.strip() != "*"
]
env_cors = os.getenv("CORS_ORIGINS", "")
if env_cors:
    if env_cors.strip().startswith("["):
        try:
            for item in json.loads(env_cors):
                if isinstance(item, str) and item.strip() and item.strip() != "*" and item.strip() not in default_origins:
                    default_origins.append(item.strip())
        except Exception:
            pass
    else:
        for o in env_cors.split(","):
            cleaned = o.strip()
            if cleaned and cleaned != "*" and cleaned not in default_origins:
                default_origins.append(cleaned)

_cors_kwargs = dict(
    allow_origins=default_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Twilio-Signature", "X-Call-Webhook-Signature", "Calendly-Webhook-Signature"],
)
if not _is_strict_env:
    _cors_kwargs["allow_origin_regex"] = r"^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"

app.add_middleware(CORSMiddleware, **_cors_kwargs)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(BodySizeLimitMiddleware)

# Mount CRM and Database API router from backend.zip
try:
    from app.api.api import api_router
    app.include_router(api_router)
except Exception as e:
    print(f"[Warning] Failed to mount app.api.api_router: {e}")

# Request/Response Models
class CallStartRequest(BaseModel):
    leadId: str
    companyName: str
    contactName: str
    contactRole: Optional[str] = "Decision Maker"
    contactPhone: Optional[str] = None
    contactEmail: Optional[str] = None
    language: str = "en"
    companyInfo: Optional[str] = None
    services: Optional[str] = None
    goal: Optional[str] = None
    agentName: Optional[str] = "Alex"
    agentGender: Optional[str] = "female"
    customPitch: Optional[str] = None
    timezone: Optional[str] = None
    bypassTimezoneCheck: Optional[bool] = False

class CallStartResponse(BaseModel):
    sessionId: str
    status: str
    message: str
    instruction: str
    openingPitch: Optional[str] = None

class GeneratePitchRequest(BaseModel):
    companyName: str
    contactName: Optional[str] = "Decision Maker"
    contactRole: Optional[str] = "Executive"
    language: str = "en"
    companyInfo: Optional[str] = None
    requirement: Optional[str] = None
    services: Optional[str] = None
    buyingSignals: Optional[str] = None
    agentName: Optional[str] = "Alex"

class GeneratePitchResponse(BaseModel):
    pitch: str
    language: str

class SendPitchEmailRequest(BaseModel):
    recipientEmail: Optional[str] = "meghrana2007@gmail.com"
    recipientName: Optional[str] = "Decision Maker"
    companyName: str
    subject: str
    body: str
    pitchSnippet: Optional[str] = None
    language: Optional[str] = "en"
    leadId: Optional[str] = None

class SendPitchEmailResponse(BaseModel):
    success: bool
    message: str
    deliveryId: str
    recipientEmail: str
    timestamp: float
    mode: str
    error: Optional[str] = None

# ─── Health Check ──────────────────────────────────────────────────
@app.get("/")
async def root():
    return {
        "service": "AI Sales Voice Agent API - MVP",
        "version": "1.0.0",
        "status": "running",
        "mode": "voice_interactive"
    }

@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": time.time()}

class DiscoverLeadsRequest(BaseModel):
    query: Optional[str] = ""
    sources: Optional[List[str]] = []
    industry: Optional[str] = None
    limit: Optional[int] = 6

# ─── Website Lead Discovery ────────────────────────────────────────
@app.post("/api/leads/discover")
@app.post("/api/discover-leads")
async def discover_leads_endpoint(
    req: DiscoverLeadsRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Autonomous lead discovery from websites, domains, and requirement queries.
    """
    try:
        from ai.services.website_discovery import discovery_service
        leads = discovery_service.discover_leads(query=req.query or "", limit=min(25, max(1, req.limit or 6)))
        return {"leads": leads, "count": len(leads), "query": req.query}
    except Exception as e:
        logger.error(f"Failed to discover leads: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to discover leads")

@app.get("/api/leads/discover")
@app.get("/api/discover-leads")
async def discover_leads_get_endpoint(
    query: Optional[str] = "",
    limit: Optional[int] = 6,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    GET variant for lead discovery.
    """
    try:
        from ai.services.website_discovery import discovery_service
        leads = discovery_service.discover_leads(query=query or "", limit=min(25, max(1, limit or 6)))
        return {"leads": leads, "count": len(leads), "query": query}
    except Exception as e:
        logger.error(f"Failed to discover leads: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to discover leads")

# ─── Real Voice Call Management ───────────────────────────────────
@app.post("/api/call/generate-pitch", response_model=GeneratePitchResponse)
async def generate_pitch_endpoint(
    req: GeneratePitchRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Dynamically generate a personalized opening sales pitch with LLM
    tailored to the target company, requirement, and selected conversation language.
    """
    try:
        from ai.brain import AIBrain
        brain = AIBrain(
            company_info=req.companyInfo or f"{req.companyName} business prospect",
            products_services=req.services or "AI sales intelligence and autonomous voice systems",
            campaign_goal=req.requirement or "Discover sales requirements and evaluate voice automation",
            agent_name=req.agentName or "Alex",
            company_name=req.companyName,
            default_language=req.language,
        )
        pitch = brain.generate_dynamic_opening_pitch(
            prospect_name=req.contactName or "",
            company_name=req.companyName,
            company_info=req.companyInfo or "",
            products_services=req.services or "",
            language=req.language,
            requirement=req.requirement or "",
            buying_signals=req.buyingSignals or "",
        )
        return GeneratePitchResponse(pitch=pitch, language=req.language)
    except Exception as e:
        logger.error(f"Failed to generate dynamic pitch: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to generate dynamic pitch")

@app.post("/api/call/send-pitch-email", response_model=SendPitchEmailResponse)
@app.post("/api/call/pitch-email", response_model=SendPitchEmailResponse)
async def send_pitch_email_endpoint(
    req: SendPitchEmailRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Send the dynamic AI-generated sales pitch email to the customer.
    """
    try:
        from app.services.email_service import email_service
        target_email = (req.recipientEmail or os.getenv("DEFAULT_DESTINATION_EMAIL") or "").strip()
        if not target_email:
            raise HTTPException(status_code=400, detail="recipientEmail is required")
        res = email_service.send_pitch_email(
            recipient_email=target_email,
            company_name=req.companyName,
            subject=req.subject,
            body=req.body,
            recipient_name=req.recipientName,
            pitch_snippet=req.pitchSnippet,
            language=req.language or "en",
            lead_id=req.leadId,
        )

        if not res.success and res.mode == "failed":
            raise HTTPException(status_code=400, detail=res.error or res.message)

        return SendPitchEmailResponse(
            success=res.success,
            message=res.message,
            deliveryId=res.delivery_id,
            recipientEmail=res.recipient_email,
            timestamp=res.timestamp,
            mode=res.mode,
            error=res.error,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to dispatch email: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to dispatch email")

@app.get("/api/call/email-status")
@app.get("/api/email/status")
async def email_status_endpoint(
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Diagnostic endpoint to check SMTP server connection and email configuration status.
    """
    from app.services.email_service import email_service
    res = email_service.test_smtp_connection()
    if not is_admin(current_user) and isinstance(res, dict):
        res = {
            "configured": res.get("configured", False),
            "status": res.get("status", "unknown"),
            "message": res.get("message", ""),
        }
    return res

@app.post("/api/call/start", response_model=CallStartResponse)
async def start_call(
    request: CallStartRequest,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Start a REAL voice call - launches the AI agent with your microphone.
    """
    session_id = str(uuid.uuid4())

    try:
        # Resolve business & lead context for Caller Safety & AI Output Guardrails
        safety_business_id = None
        safety_lead_id = None
        resolved_phone = request.contactPhone or os.getenv("DEFAULT_DESTINATION_PHONE")
        try:
            from app.db.database import SessionLocal
            from app.db.models.business import Business
            from app.db.models.lead import Lead
            from app.services.safety.telephony_hook import CallerBlockedError, ensure_outbound_allowed
            from sqlalchemy import select
            import uuid as _uuid

            db_safety = SessionLocal()
            try:
                lead_obj = None
                try:
                    lead_uuid = _uuid.UUID(str(request.leadId))
                    lead_obj = get_owned_lead(db_safety, lead_uuid, current_user, allow_admin=True)
                except HTTPException:
                    raise
                except Exception:
                    lead_obj = None

                if lead_obj:
                    safety_lead_id = lead_obj.id
                    safety_business_id = lead_obj.business_id
                    if not request.contactPhone and lead_obj.contact_phone:
                        resolved_phone = lead_obj.contact_phone
                else:
                    biz = db_safety.scalars(select(Business).where(Business.owner_id == current_user.id)).first()
                    if biz:
                        safety_business_id = biz.id

                if safety_business_id and resolved_phone:
                    ensure_outbound_allowed(
                        db=db_safety,
                        business_id=safety_business_id,
                        caller_phone=resolved_phone,
                        context_label="browser_voice_call_start",
                    )
            finally:
                db_safety.close()
        except HTTPException:
            raise
        except CallerBlockedError as blocked_err:
            raise HTTPException(status_code=403, detail=str(blocked_err))
        except Exception as safety_init_err:
            logger.warning(f"[Caller Safety Start Notice] {type(safety_init_err).__name__}")

        # Prepare company context
        company_info = request.companyInfo or f"{request.companyName} — a business prospect interested in our solutions"
        services = request.services or "AI-powered sales automation, voice agents, and CRM integration"
        goal = request.goal or f"Understand {request.contactName}'s requirements and schedule a product demo"
        
        # Create the actual voice pipeline
        pipeline = PipelineOrchestrator(
            company_info=company_info,
            products_services=services,
            campaign_goal=goal,
            agent_name=request.agentName or "Alex",
            company_name=request.companyName,
            default_language=request.language,
        )
        pipeline.safety_business_id = safety_business_id
        pipeline.safety_lead_id = safety_lead_id
        pipeline.safety_caller_phone = resolved_phone
        pipeline.safety_session_ref = session_id
        
        # Set voice gender
        pipeline.tts.set_gender(request.agentGender or "female")
        
        # Load all models (STT, TTS, LLM)
        print(f"\n[Session {session_id}] Loading AI models for {request.companyName}...")
        pipeline.load_all()
        
        # Dynamically generate or use custom initial opening pitch via Ollama
        opening_pitch = request.customPitch
        if not opening_pitch:
            opening_pitch = pipeline.ai.generate_dynamic_opening_pitch(
                prospect_name=request.contactName,
                company_name=request.companyName,
                company_info=company_info,
                products_services=services,
                language=request.language,
                requirement=request.companyInfo or request.services or "",
                buying_signals=request.services or "",
            )
        
        # Filter opening pitch through AI Output Guardrail before TTS
        if opening_pitch:
            opening_pitch = pipeline._filter_ai_output(opening_pitch, request.language)

        # Create message queue for real-time updates
        message_queue = queue.Queue()
        
        # Store session with explicit tenant owner binding
        session_payload = {
            "ownerId": str(current_user.id),
            "leadId": request.leadId,
            "companyName": request.companyName,
            "contactName": request.contactName,
            "contactRole": request.contactRole,
            "contactPhone": resolved_phone or "",
            "contactEmail": request.contactEmail or os.getenv("DEFAULT_DESTINATION_EMAIL") or "",
            "language": request.language,
            "timezone": request.timezone,
            "bypassTimezoneCheck": request.bypassTimezoneCheck,
            "pipeline": pipeline,
            "opening_pitch": opening_pitch,
            "status": "ready",  # ready -> connecting -> live -> completed
            "created_at": time.time(),
            "transcript": [],
            "duration": 0,
            "message_queue": message_queue,
            "call_thread": None,
        }
        active_sessions.set(session_id, session_payload)
        session_coordinator.set_session_state(
            session_id,
            {"ownerId": str(current_user.id), "status": "ready", "leadId": str(request.leadId)},
        )

        # Pre-seed the pipeline's conversation memory with the opening pitch
        # so subsequent turns know the agent already introduced itself and delivered its pitch!
        if not any(turn.role == "agent" for turn in pipeline.ai.memory.turns):
            pipeline.ai.memory.add_turn("agent", opening_pitch, request.language)
        pipeline.ai._prev_language = request.language
        pipeline.language = request.language

        # Attach human transfer intent callback for in-call Calendly link dispatch
        def handle_in_call_transfer(lang: str):
            session_ref = active_sessions.get(session_id)
            if session_ref:
                session_ref["outcome"] = "human_transfer_requested"
                lead_id_val = session_ref.get("leadId")
                phone_val = session_ref.get("contactPhone") or os.getenv("DEFAULT_DESTINATION_PHONE") or ""
                email_val = session_ref.get("contactEmail") or os.getenv("DEFAULT_DESTINATION_EMAIL") or ""
                name_val = session_ref.get("contactName") or "Valued Partner"
                try:
                    from app.db.database import SessionLocal
                    from app.services.calendly_service import CalendlyService
                    db_transfer = SessionLocal()
                    try:
                        CalendlyService.dispatch_calendly_sms_and_track(
                            db=db_transfer,
                            lead_id=lead_id_val,
                            call_id=None,
                            language=lang,
                            followup_hours=24.0,
                            contact_phone=phone_val,
                            contact_email=email_val,
                            contact_name=name_val,
                        )
                    finally:
                        db_transfer.close()
                except Exception as err:
                    print(f"[In-Call Calendly Dispatch Error] {err}")

        pipeline.on_human_transfer = handle_in_call_transfer

        # Attach safety WebSocket broadcast callback
        def handle_safety_ws_event(event_payload: dict):
            if session_id in active_connections:
                for ws in list(active_connections[session_id]):
                    try:
                        if main_loop and main_loop.is_running():
                            asyncio.run_coroutine_threadsafe(
                                ws.send_json({
                                    "type": "safety_event",
                                    "sessionId": session_id,
                                    "event": event_payload,
                                }),
                                main_loop,
                            )
                    except Exception:
                        pass

        pipeline.on_safety_event = handle_safety_ws_event
        
        return CallStartResponse(
            sessionId=session_id,
            status="ready",
            message=f"Voice agent ready for {request.companyName}",
            instruction="Click 'Connect' to start talking to the AI agent. Make sure your microphone is working!",
            openingPitch=opening_pitch,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Failed to initialize call: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to initialize call: {str(e)}")

@app.post("/api/call/{session_id}/launch")
async def launch_voice_call(
    session_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    LAUNCH THE ACTUAL VOICE CALL
    This starts the interactive voice conversation where you talk through your mic
    """
    session = active_sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    _assert_session_owner(session, current_user)
    
    if session["status"] != "ready":
        raise HTTPException(status_code=400, detail=f"Call already {session['status']}")

    # Re-verify blocklist immediately before launching in case block occurred after session creation
    pipeline_ref = session.get("pipeline")
    if pipeline_ref and getattr(pipeline_ref, "safety_business_id", None) and getattr(pipeline_ref, "safety_caller_phone", None):
        from app.db.database import SessionLocal
        from app.services.safety.telephony_hook import CallerBlockedError, ensure_outbound_allowed
        db_launch = SessionLocal()
        try:
            try:
                ensure_outbound_allowed(
                    db=db_launch,
                    business_id=pipeline_ref.safety_business_id,
                    caller_phone=pipeline_ref.safety_caller_phone,
                    context_label="browser_voice_call_launch",
                )
            except CallerBlockedError as blocked_err:
                session["status"] = "cancelled"
                session["skip_reason"] = str(blocked_err)
                raise HTTPException(status_code=403, detail=str(blocked_err))
        finally:
            db_launch.close()
    
    try:
        session["status"] = "connecting"
        
        # Function to run the voice pipeline in background thread
        def run_voice_interaction():
            try:
                pipeline = session["pipeline"]
                contact_name = session["contactName"]
                
                print(f"\n{'='*60}")
                print(f"  🎙️  LIVE CALL: {session['companyName']}")
                print(f"  Customer: {contact_name}")
                print(f"  Session: {session_id}")
                print(f"{'='*60}\n")
                
                session["status"] = "live"
                session["start_time"] = time.time()
                
                # Define transcript callback for real-time live STT & LLM speech updates
                def handle_live_transcript(speaker: str, text: str, lang: str):
                    turn_item = {
                        "speaker": speaker,
                        "text": text,
                        "timestamp": time.time(),
                        "language": lang
                    }
                    session["transcript"].append(turn_item)
                    print(f"\n[LIVE TRANSCRIPT UPDATE] 👤 {speaker.upper()}: {text[:80]}...")
                    
                    # Broadcast immediately to connected WebSocket clients
                    if session_id in active_connections:
                        for ws in list(active_connections[session_id]):
                            try:
                                if main_loop and main_loop.is_running():
                                    asyncio.run_coroutine_threadsafe(
                                        ws.send_json({
                                            "type": "transcript",
                                            "item": turn_item,
                                            "speaker": speaker,
                                            "text": text,
                                            "language": lang,
                                            "timestamp": turn_item["timestamp"],
                                            "sessionId": session_id,
                                            "duration": int(time.time() - session.get("start_time", time.time()))
                                        }),
                                        main_loop
                                    )
                            except Exception:
                                pass

                pipeline.on_transcript = handle_live_transcript

                # Define call termination callback to notify WebSocket clients instantly
                def handle_call_ended(reason: str = "cut_call"):
                    if session.get("status") == "completed":
                        return
                    session["status"] = "completed"
                    session["end_time"] = time.time()
                    session["duration"] = int(session["end_time"] - session.get("start_time", time.time()))
                    print(f"\n[CALL ENDED NOTIFICATION] Session {session_id} marked COMPLETED (reason: {reason}).")
                    if session_id in active_connections:
                        for ws in list(active_connections[session_id]):
                            try:
                                if main_loop and main_loop.is_running():
                                    asyncio.run_coroutine_threadsafe(
                                        ws.send_json({
                                            "type": "call_ended",
                                            "action": "cut_call",
                                            "status": "completed",
                                            "sessionId": session_id,
                                            "duration": session["duration"],
                                            "reason": reason,
                                        }),
                                        main_loop
                                    )
                            except Exception:
                                pass

                pipeline.on_call_ended = handle_call_ended

                # Get opening message in the selected session language (dynamically generated)
                session_lang = session.get("language", "en")
                opening = session.get("opening_pitch") or pipeline.ai.get_opening(prospect_name=contact_name, language=session_lang)
                print(f"🤖 Agent [{session_lang}]: {opening}\n")

                # Ensure AI memory has the opening pitch recorded so it never re-introduces itself on turn 1
                if not any(turn.role == "agent" for turn in pipeline.ai.memory.turns):
                    pipeline.ai.memory.add_turn("agent", opening, session_lang)
                pipeline.ai._prev_language = session_lang
                pipeline.language = session_lang
                
                # Add opening to transcript
                opening_item = {
                    "speaker": "agent",
                    "text": opening,
                    "timestamp": time.time(),
                    "language": session["language"]
                }
                session["transcript"].append(opening_item)
                
                # Broadcast opening
                if session_id in active_connections:
                    for ws in list(active_connections[session_id]):
                        try:
                            if main_loop and main_loop.is_running():
                                asyncio.run_coroutine_threadsafe(
                                    ws.send_json({
                                        "type": "transcript",
                                        "item": opening_item,
                                        "speaker": "agent",
                                        "text": opening,
                                        "language": session["language"],
                                        "timestamp": opening_item["timestamp"],
                                        "sessionId": session_id,
                                        "duration": 0
                                    }),
                                    main_loop
                                )
                        except Exception:
                            pass
                
                # Speak opening
                pipeline._speak_text(opening, session["language"])
                
                # Start the interactive voice loop
                # This will use your microphone and speakers
                pipeline._running = True
                pipeline.audio.start_recording()
                pipeline.vad.reset()
                
                print("🎤 Listening for your voice... (You are now the customer)")
                print("   Speak into your microphone")
                print("   Press Ctrl+C in terminal to end call\n")
                
                # Main conversation loop
                while pipeline._running and session["status"] == "live":
                    try:
                        pipeline._conversation_loop()
                        
                        # Check if we hit turn limit
                        if pipeline._turn_count >= config.MAX_CONVERSATION_TURNS:
                            wrap_up = pipeline._get_wrap_up(session["language"])
                            print(f"\n🤖 Agent: {wrap_up}")
                            pipeline._speak_text(wrap_up, session["language"])
                            break
                            
                    except KeyboardInterrupt:
                        break
                    except Exception as e:
                        print(f"[ERROR in conversation loop] {e}")
                        break
                
                # Call ended
                pipeline.audio.stop_recording()
                handle_call_ended("loop_concluded")
                
                # Get summary
                summary = pipeline.ai.get_summary()
                session["summary"] = summary
                
                print(f"\n{'='*60}")
                print(f"  📊 Call Completed")
                print(f"  Duration: {session['duration']}s")
                print(f"  Turns: {summary['total_turns']}")
                print(f"  Interest: {summary['lead_info']['interest_level']}")
                print(f"{'='*60}\n")
                
            except Exception as e:
                print(f"[ERROR in voice thread] {e}")
                session["status"] = "failed"
                session["error"] = str(e)
        
        # Start voice interaction in background thread
        call_thread = threading.Thread(target=run_voice_interaction, daemon=True)
        call_thread.start()
        session["call_thread"] = call_thread
        
        # Wait a moment for it to actually start
        await asyncio.sleep(2)
        
        return {
            "sessionId": session_id,
            "status": "live",
            "message": "Voice call is now LIVE! You can talk through your microphone.",
            "instruction": "Speak into your microphone as the customer. The AI agent will respond through your speakers."
        }
        
    except Exception as e:
        session["status"] = "failed"
        print(f"[ERROR] Failed to launch call: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to launch call: {str(e)}")

@app.get("/api/call/{session_id}/status")
async def get_call_status(
    session_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Get current status of the voice call (supports both mic sessions and PSTN carrier calls)"""
    session = active_sessions.get(session_id)
    if session is not None:
        _assert_session_owner(session, current_user)
        if session["status"] == "live" and "start_time" in session:
            duration = int(time.time() - session["start_time"])
        else:
            duration = session.get("duration", 0)
        
        return {
            "sessionId": session_id,
            "status": session["status"],
            "duration": duration,
            "transcript": session["transcript"],
            "turns": len([t for t in session["transcript"] if t["speaker"] == "prospect"]),
            "companyName": session["companyName"],
            "contactName": session["contactName"]
        }

    # Fallback to database for Twilio PSTN carrier calls (strictly tenant-scoped)
    try:
        from app.db.database import SessionLocal
        from app.db.models.business import Business
        from app.db.models.call import Call
        from app.db.models.lead import Lead
        from sqlalchemy import select
        import uuid as _uuid

        db = SessionLocal()
        try:
            target_call = None
            try:
                c_uuid = _uuid.UUID(str(session_id))
                target_call = get_owned_call(db, c_uuid, current_user, allow_admin=True)
            except HTTPException:
                raise
            except Exception:
                pass
            if not target_call:
                stmt = (
                    select(Call)
                    .join(Lead, Call.lead_id == Lead.id)
                    .join(Business, Lead.business_id == Business.id)
                    .where(Call.provider_call_id == str(session_id))
                )
                if not is_admin(current_user):
                    stmt = stmt.where(Business.owner_id == current_user.id)
                target_call = db.scalars(stmt).first()

            if target_call:
                t_lines = (target_call.transcript or "").split("\n")
                formatted_transcript = []
                for line in t_lines:
                    if not line.strip():
                        continue
                    if line.startswith("[Agent]:"):
                        formatted_transcript.append({"speaker": "agent", "text": line.replace("[Agent]:", "").strip(), "timestamp": time.time(), "language": "en"})
                    elif line.startswith("[Prospect]:"):
                        formatted_transcript.append({"speaker": "prospect", "text": line.replace("[Prospect]:", "").strip(), "timestamp": time.time(), "language": "en"})
                    else:
                        formatted_transcript.append({"speaker": "agent", "text": line, "timestamp": time.time(), "language": "en"})

                return {
                    "sessionId": str(target_call.id),
                    "status": "live" if target_call.status == "in_progress" else (target_call.status or "completed"),
                    "duration": target_call.duration or 0,
                    "transcript": formatted_transcript,
                    "turns": max(1, len([t for t in formatted_transcript if t["speaker"] == "prospect"])),
                    "companyName": target_call.lead.company_name if target_call.lead else "Prospect",
                    "contactName": target_call.lead.contact_name if target_call.lead else "Customer",
                }
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"[Warn] Error checking DB for call status: {type(e).__name__}")

    raise HTTPException(status_code=404, detail="Session not found")

@app.post("/api/call/{session_id}/end")
async def end_call(
    session_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """End the voice call and get summary"""
    session = active_sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    _assert_session_owner(session, current_user)
    
    try:
        # Stop the pipeline if it's running
        if session["status"] == "live":
            pipeline = session["pipeline"]
            pipeline._running = False
            pipeline.audio.stop_recording()
            
            # Wait a moment for thread to finish
            await asyncio.sleep(1)
        
        # Get summary if available
        summary = session.get("summary")
        if not summary and session["status"] == "live":
            summary = session["pipeline"].ai.get_summary()
            session["summary"] = summary
        
        session["status"] = "completed"

        # Persist completed call to database so CRM and Analytics reflect live DB state
        try:
            from app.db.database import SessionLocal
            from app.db.models.business import Business
            from app.db.models.lead import Lead
            from app.db.models.call import Call
            from app.db.models.campaign_lead import CampaignLead
            from sqlalchemy import select
            import uuid as _uuid

            raw_lead_id = session.get("leadId")
            db = SessionLocal()
            try:
                target_lead = None
                try:
                    parsed_uuid = _uuid.UUID(str(raw_lead_id))
                    target_lead = db.scalars(
                        select(Lead)
                        .join(Business, Lead.business_id == Business.id)
                        .where(Lead.id == parsed_uuid, Business.owner_id == current_user.id)
                    ).first()
                except Exception:
                    pass

                if not target_lead and session.get("companyName"):
                    target_lead = db.scalars(
                        select(Lead)
                        .join(Business, Lead.business_id == Business.id)
                        .where(Lead.company_name == session.get("companyName"), Business.owner_id == current_user.id)
                    ).first()

                if target_lead:
                    interest_level = (summary or {}).get("lead_info", {}).get("interest_level", "Medium")
                    outcome_val = "meeting_booked" if interest_level == "High" else "interested" if interest_level == "Medium" else "contacted"
                    
                    if outcome_val == "meeting_booked":
                        target_lead.status = "converted"
                    elif outcome_val == "interested":
                        target_lead.status = "qualified"
                    elif target_lead.status == "new":
                        target_lead.status = "contacted"

                    call_rec = Call(
                        lead_id=target_lead.id,
                        status="completed",
                        language=session.get("language", "en"),
                        duration=session.get("duration", 0),
                        transcript=json.dumps(session.get("transcript", [])),
                        outcome=outcome_val,
                        provider="browser_voice",
                        provider_call_id=session_id,
                    )
                    db.add(call_rec)

                    cleads = db.scalars(select(CampaignLead).where(CampaignLead.lead_id == target_lead.id)).all()
                    for cl in cleads:
                        cl.status = "CONVERTED" if outcome_val == "meeting_booked" else "QUALIFIED" if outcome_val == "interested" else "CONTACTED"

                    db.commit()
            finally:
                db.close()
        except Exception as db_err:
            print(f"[Warning] Failed to persist call session to DB: {db_err}")

        return {
            "sessionId": session_id,
            "status": "completed",
            "summary": summary,
            "duration": session.get("duration", 0),
            "transcript": session["transcript"]
        }
        
    except Exception as e:
        print(f"[ERROR] Failed to end call: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to end call: {str(e)}")


class CallLanguageRequest(BaseModel):
    language: str


@app.post("/api/call/{session_id}/language")
async def update_call_session_language(
    session_id: str,
    req: CallLanguageRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Dynamically update the active response language of an ongoing voice call session.
    """
    lang = req.language.strip().lower()
    updated = False

    session = active_sessions.get(session_id)
    if session is not None:
        _assert_session_owner(session, current_user)
        session["language"] = lang
        pipeline = session.get("pipeline")
        if pipeline:
            pipeline.language = lang
            if hasattr(pipeline, "set_language"):
                pipeline.set_language(lang)
            if hasattr(pipeline, "ai") and pipeline.ai:
                pipeline.ai._prev_language = lang
        updated = True

    try:
        from app.db.database import SessionLocal
        from app.db.models.business import Business
        from app.db.models.call import Call
        from app.db.models.lead import Lead
        from sqlalchemy import select
        import uuid as _uuid

        db = SessionLocal()
        try:
            target_call = None
            try:
                c_uuid = _uuid.UUID(str(session_id))
                target_call = get_owned_call(db, c_uuid, current_user, allow_admin=True)
            except HTTPException:
                raise
            except Exception:
                pass
            if not target_call:
                stmt = (
                    select(Call)
                    .join(Lead, Call.lead_id == Lead.id)
                    .join(Business, Lead.business_id == Business.id)
                    .where(Call.provider_call_id == str(session_id))
                )
                if not is_admin(current_user):
                    stmt = stmt.where(Business.owner_id == current_user.id)
                target_call = db.scalars(stmt).first()

            if target_call:
                target_call.language = lang
                db.commit()
                updated = True
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as db_err:
        logger.warning(f"[Warn] Error updating DB for call language: {type(db_err).__name__}")

    if session_id in active_connections:
        for ws in list(active_connections[session_id]):
            try:
                if main_loop and main_loop.is_running():
                    asyncio.run_coroutine_threadsafe(
                        ws.send_json({
                            "type": "language_changed",
                            "sessionId": session_id,
                            "language": lang
                        }),
                        main_loop
                    )
            except Exception:
                pass

    return {"status": "success", "language": lang, "sessionId": session_id, "updated": updated}


@app.delete("/api/call/{session_id}")
async def delete_session(
    session_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Delete a call session and cleanup"""
    session = active_sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    _assert_session_owner(session, current_user)

    active_sessions.delete(session_id)
    session_coordinator.delete_session_state(session_id)
    return {"message": "Session deleted", "sessionId": session_id}

# ─── Session Management ────────────────────────────────────────────
@app.get("/api/sessions")
async def list_sessions(
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """List active sessions owned by current user (or all for admin)"""
    sessions = []
    admin_flag = is_admin(current_user)
    for session_id, session in active_sessions.items():
        if not admin_flag and session.get("ownerId") != str(current_user.id):
            continue
        sessions.append({
            "sessionId": session_id,
            "leadId": session["leadId"],
            "companyName": session["companyName"],
            "contactName": session["contactName"],
            "status": session["status"],
            "duration": session.get("duration", 0),
            "transcriptLength": len(session["transcript"])
        })
    return {"sessions": sessions, "count": len(sessions)}

@app.get("/api/config")
async def get_config(
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Get current configuration"""
    llm_provider = getattr(config, "LLM_PROVIDER", "groq")
    stt_provider = getattr(config, "STT_PROVIDER", "groq")
    ai_provider = getattr(config, "AI_PROVIDER", "groq")
    ai_model = getattr(config, "AI_MODEL", getattr(config, "GROQ_MODEL", "openai/gpt-oss-120b"))
    return {
        "supportedLanguages": config.SUPPORTED_LANGUAGES,
        "maxConversationTurns": config.MAX_CONVERSATION_TURNS,
        "streamingEnabled": config.STREAMING_PIPELINE,
        "sttProvider": stt_provider,
        "llmProvider": llm_provider,
        "ttsProvider": getattr(config, "TTS_PROVIDER", "sarvam"),
        "aiProvider": ai_provider,
        "aiModel": ai_model,
        "groqModel": getattr(config, "GROQ_MODEL", "openai/gpt-oss-120b"),
        "groqSttModel": getattr(config, "GROQ_STT_MODEL", "whisper-large-v3-turbo"),
        "groqKeyConfigured": getattr(config, "HAS_GROQ_KEY", False),
        "groqKeyCount": len(getattr(config, "GROQ_API_KEYS", []) or []),
        "claudeModel": getattr(config, "CLAUDE_MODEL", "claude-sonnet-4-20250514"),
        "claudeKeyConfigured": getattr(config, "HAS_CLAUDE_KEY", False),
        "claudeKeyCount": len(getattr(config, "CLAUDE_API_KEYS", []) or []),
        "sarvamKeyConfigured": getattr(config, "HAS_SARVAM_KEY", False),
        "mode": "voice_interactive",
        "instruction": (
            f"Real-time voice agent powered by {ai_provider.upper()} ({ai_model}) "
            f"with {stt_provider.upper()} STT and {getattr(config, 'TTS_PROVIDER', 'sarvam').upper()} TTS."
        ),
    }

@app.websocket("/ws/call/{session_id}")
async def websocket_call_endpoint(websocket: WebSocket, session_id: str):
    """
    Authenticated WebSocket endpoint for live real-time transcript streaming.
    Requires Bearer JWT (header or `?token=`) and verifies ownership of the session or Call.
    """
    token = websocket.query_params.get("token")
    if not token:
        auth_header = websocket.headers.get("authorization") or ""
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()

    try:
        from app.db.database import SessionLocal
        db_ws = SessionLocal()
        try:
            current_user = await authenticate_bearer_token(token, db_ws)
        finally:
            db_ws.close()
    except HTTPException:
        await websocket.close(code=1008, reason="Unauthorized WebSocket")
        return

    sess = active_sessions.get(session_id)
    if sess is not None:
        if sess.get("ownerId") != str(current_user.id) and not is_admin(current_user):
            await websocket.close(code=1008, reason="Forbidden call session")
            return
    else:
        # Check DB call ownership for PSTN calls
        from app.db.database import SessionLocal
        db_ws_call = SessionLocal()
        try:
            authorized_call = False
            try:
                c_uuid = uuid.UUID(str(session_id))
                get_owned_call(db_ws_call, c_uuid, current_user, allow_admin=True)
                authorized_call = True
            except Exception:
                pass
            if not authorized_call:
                await websocket.close(code=1008, reason="Session not found or unauthorized")
                return
        finally:
            db_ws_call.close()

    await websocket.accept()
    if session_id not in active_connections:
        active_connections[session_id] = []
    active_connections[session_id].append(websocket)

    try:
        if sess is not None:
            await websocket.send_json({
                "type": "init",
                "sessionId": session_id,
                "status": sess.get("status", "ready"),
                "duration": sess.get("duration", 0),
                "transcript": sess.get("transcript", [])
            })

        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_text(), timeout=_WS_IDLE_TIMEOUT_S)
            except asyncio.TimeoutError:
                await websocket.close(code=1000, reason="WebSocket idle timeout")
                break

            if not data:
                continue
            if len(data.encode("utf-8")) > _WS_MAX_MSG_BYTES:
                await websocket.close(code=1009, reason="WebSocket message too large")
                break

            try:
                msg = json.loads(data)
                if isinstance(msg, dict):
                    action = msg.get("action")
                    if action == "set_language":
                        new_lang = (msg.get("language") or "").strip().lower()
                        if new_lang:
                            live_sess = active_sessions.get(session_id)
                            if live_sess is not None:
                                live_sess["language"] = new_lang
                                pipe = live_sess.get("pipeline")
                                if pipe:
                                    pipe.language = new_lang
                                    if hasattr(pipe, "set_language"):
                                        pipe.set_language(new_lang)
                                    if hasattr(pipe, "ai") and pipe.ai:
                                        pipe.ai._prev_language = new_lang
                            await websocket.send_json({
                                "type": "language_changed",
                                "sessionId": session_id,
                                "language": new_lang
                            })
                    elif action in ("hangup", "cut_call"):
                        live_sess = active_sessions.get(session_id)
                        if live_sess is not None:
                            live_sess["status"] = "completed"
                            if "pipeline" in live_sess and live_sess["pipeline"]:
                                live_sess["pipeline"]._running = False
                                if hasattr(live_sess["pipeline"], "audio"):
                                    live_sess["pipeline"].audio.stop_recording()
            except Exception:
                pass
    except WebSocketDisconnect:
        pass
    finally:
        conns = active_connections.get(session_id)
        if conns and websocket in conns:
            conns.remove(websocket)
        if conns is not None and not conns:
            active_connections.pop(session_id, None)


class IntelligenceAnalyzeRequest(BaseModel):
    companyName: str
    industry: Optional[str] = "Technology"
    prospectName: Optional[str] = "Decision Maker"
    requirement: Optional[str] = None
    transcriptText: Optional[str] = None


@app.post("/api/intelligence/analyze")
async def analyze_lead_intelligence(
    req: IntelligenceAnalyzeRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """
    Execute AI Intelligence Services (Why Now, Buying Signals, Next Best Action, Lead Scoring)
    using the configured AI provider (Groq Cloud by default) with deterministic fallback.
    """
    try:
        from ai.core.factory import get_ai_provider
        from ai.core.structured_output import StructuredOutputValidator
        from pydantic import BaseModel as PydanticBaseModel, Field as PydanticField
        from typing import List as TypingList

        class _SignalItem(PydanticBaseModel):
            type: str
            strength: str
            description: str

        class _RecommendedAction(PydanticBaseModel):
            label: str
            actionType: str
            urgency: str
            channel: str

        class _LiveIntelOutput(PydanticBaseModel):
            signals: TypingList[_SignalItem] = PydanticField(default_factory=list)
            whyNow: str = ""
            intentScore: int = 75
            recommendedAction: _RecommendedAction

        provider = get_ai_provider()
        prompt = (
            f"Analyze this B2B sales lead and return JSON with signals, whyNow, intentScore (0-100), and recommendedAction.\n"
            f"- Company: {req.companyName}\n"
            f"- Industry: {req.industry or 'Technology'}\n"
            f"- Prospect: {req.prospectName or 'Decision Maker'}\n"
            f"- Requirement: {req.requirement or 'Not specified'}\n"
            f"- Transcript Snippet: {req.transcriptText or 'None provided'}\n"
        )
        try:
            ai_res = await provider.generate_structured_async(
                prompt=prompt,
                schema=_LiveIntelOutput,
                system_prompt="You are a B2B revenue intelligence analyst. Return grounded, concise JSON only.",
            )
            return {
                "status": "success",
                "provider": provider.provider_name,
                "model": provider.model,
                "companyName": req.companyName,
                "signals": [s.model_dump() for s in ai_res.signals],
                "whyNow": ai_res.whyNow,
                "intentScore": max(0, min(100, int(ai_res.intentScore))),
                "recommendedAction": ai_res.recommendedAction.model_dump(),
            }
        except Exception as ai_err:
            print(f"[Intelligence] AI provider fallback notice ({ai_err}), returning baseline intelligence.")

        # Deterministic fallback if API key is missing or provider unreachable
        signals = [
            {
                "type": "Market Expansion",
                "strength": "High",
                "description": f"{req.companyName} is actively scaling operations and seeking automation capabilities."
            },
            {
                "type": "Budget Allocation",
                "strength": "Medium",
                "description": "Commercial budget prioritized for autonomous customer acquisition solutions."
            }
        ]
        why_now = f"Recent commercial and technology initiatives at {req.companyName} create an optimal engagement window."
        intent_score = 88
        next_action = {
            "label": "Schedule Technical Architecture Walkthrough Demo",
            "actionType": "call",
            "urgency": "High",
            "channel": "Autonomous Voice Agent"
        }

        return {
            "status": "success",
            "provider": "fallback",
            "companyName": req.companyName,
            "signals": signals,
            "whyNow": why_now,
            "intentScore": intent_score,
            "recommendedAction": next_action
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


class FineTuningTrainRequest(BaseModel):
    examples: list[dict]
    datasetVersion: str = "v1.0.0"
    epochs: int = 3
    loraRank: int = 16
    baseModel: Optional[str] = None
    mockMode: bool = False
    uploadToGroq: bool = False


class ModelEvaluationRequest(BaseModel):
    adapterId: Optional[str] = None
    adapterPath: Optional[str] = None
    caseIds: Optional[list[str]] = None
    maxCases: Optional[int] = None
    autoPromote: bool = False
    useMockProvider: bool = False


@app.get("/api/fine-tuning/adapters")
async def list_fine_tuned_adapters(
    current_user: AuthenticatedUser = Depends(require_role("admin")),
):
    """List registered Groq LoRA adapters and canonical base model info."""
    from ai.fine_tuning.adapters import AdapterManager
    from ai.fine_tuning.schemas import get_canonical_base_model

    manager = AdapterManager()
    return {
        "status": "success",
        "canonicalBaseModel": get_canonical_base_model(),
        "adapters": [a.model_dump() for a in manager.list_adapters()],
    }


@app.post("/api/fine-tuning/train")
async def train_groq_lora_adapter(
    req: FineTuningTrainRequest,
    current_user: AuthenticatedUser = Depends(require_role("admin")),
):
    """Run LoRA fine-tuning, domain distillation, and BYOA ZIP packaging via Groq API."""
    from ai.fine_tuning.config import get_default_training_config
    from ai.fine_tuning.schemas import TrainingExample
    from ai.fine_tuning.splitting import DatasetSplitter
    from ai.fine_tuning.trainer import FineTuningTrainer
    from ai.fine_tuning.versioning import compute_dataset_fingerprint

    parsed_examples = [TrainingExample(**item) for item in req.examples]
    if not parsed_examples:
        raise HTTPException(status_code=400, detail="At least 1 training example is required.")

    splitter = DatasetSplitter(train_ratio=0.8, val_ratio=0.1, test_ratio=0.1, seed=42)
    split = splitter.split(parsed_examples)
    fingerprint = compute_dataset_fingerprint(parsed_examples, dataset_name="api_dataset")

    train_cfg = get_default_training_config(
        dataset_version=req.datasetVersion,
        mock_mode=req.mockMode,
        base_model=req.baseModel,
        use_groq_api=not req.mockMode,
        upload_to_groq=req.uploadToGroq,
    )
    train_cfg.epochs = req.epochs
    train_cfg.lora.r = req.loraRank

    trainer = FineTuningTrainer(config=train_cfg)
    adapter_meta = await asyncio.to_thread(trainer.train, split, fingerprint)
    return {"status": "success", "adapter": adapter_meta.model_dump()}


@app.post("/api/evaluation/run")
async def run_groq_model_evaluation(
    req: ModelEvaluationRequest,
    current_user: AuthenticatedUser = Depends(require_role("admin")),
):
    """Evaluate Groq canonical model (and optional LoRA adapter) against AI-12 golden benchmark."""
    from ai.fine_tuning.adapters import AdapterManager
    from evaluation.config import EvaluationConfig
    from evaluation.datasets import compute_eval_dataset_fingerprint, get_golden_benchmark
    from evaluation.reporting import evaluate_production_readiness, save_reports
    from evaluation.runners import EvaluationRunner

    cases = get_golden_benchmark()
    if req.caseIds:
        allowed = set(req.caseIds)
        cases = [c for c in cases if c.case_id in allowed]
    if req.maxCases is not None and req.maxCases > 0:
        cases = cases[: req.maxCases]

    eval_cfg = EvaluationConfig()
    base_runner = EvaluationRunner(use_groq=not req.useMockProvider)
    base_results = await base_runner.run_all(cases)

    resolved_adapter_path = None
    if req.adapterPath:
        resolved_adapter_path = str(validate_safe_adapter_path(req.adapterPath))
    elif req.adapterId:
        meta = AdapterManager().get_adapter(req.adapterId)
        if not meta:
            raise HTTPException(status_code=404, detail=f"Adapter '{req.adapterId}' not found.")
        resolved_adapter_path = str(validate_safe_adapter_path(meta.adapter_path))

    adapter_results = None
    if resolved_adapter_path:
        adapter_runner = EvaluationRunner(
            adapter_path=resolved_adapter_path,
            use_groq=not req.useMockProvider,
        )
        adapter_results = await adapter_runner.run_all(cases)

    run_id = f"eval_api_{int(time.time())}"
    report = evaluate_production_readiness(
        results=base_results,
        config=eval_cfg,
        run_id=run_id,
        model_name=eval_cfg.model_name,
        dataset_fingerprint=compute_eval_dataset_fingerprint(cases),
        adapter_results=adapter_results,
    )
    json_path, md_path = save_reports(report, output_dir=eval_cfg.output_dir)
    return {
        "status": "success",
        "report": report.model_dump(),
        "reportFiles": {"json": str(json_path), "markdown": str(md_path)},
    }


if __name__ == "__main__":
    import uvicorn
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    
    print("\n" + "=" * 70)
    print("  [AI] AI Sales Voice Agent API Server - MVP MODE")
    print("=" * 70)
    print("\n  This server launches REAL voice calls where you can talk to the AI.")
    print("  You become the customer and speak through your microphone!")
    print(f"\n  API:               http://localhost:8000")
    print(f"  API Documentation: http://localhost:8000/docs")
    print(f"  Health Check:      http://localhost:8000/health")
    print("\n  Steps:")
    print("  1. Frontend clicks 'Start Call' → Loads AI models")
    print("  2. Frontend clicks 'Launch' → Starts voice interaction")  
    print("  3. You speak into mic → AI responds through speakers")
    print("  4. Conversation continues until you end it")
    print("\n" + "=" * 70 + "\n")
    
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(
        "api_server:app",
        host="0.0.0.0",
        port=port,
        reload=False,  # Don't reload in voice mode
        log_level="info"
    )
