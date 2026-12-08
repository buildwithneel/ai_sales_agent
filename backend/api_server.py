#!/usr/bin/env python3
"""
FastAPI Server for AI Sales Voice Agent - MVP with Real Voice Interaction
When user clicks "Start Call", this actually runs the voice agent so they can talk to it
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, BackgroundTasks, Header
from fastapi.middleware.cors import CORSMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict
import asyncio
import json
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

from contextlib import asynccontextmanager

# Active call sessions with their pipelines and threads
active_sessions: Dict[str, Dict] = {}
active_connections: Dict[str, List[WebSocket]] = {}
main_loop: Optional[asyncio.AbstractEventLoop] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global main_loop
    main_loop = asyncio.get_running_loop()
    try:
        from app.db.database import init_db
        import app.db.database as db_mod
        init_db()
        engine_type = "SQLite" if db_mod.is_sqlite else "PostgreSQL"
        print(f"Database initialized successfully ({engine_type}).")
        try:
            from seed_users import SEED_USERS
            from app.db.database import SessionLocal
            from app.services.auth_service import register_user
            db = SessionLocal()
            for user in SEED_USERS:
                try:
                    register_user(
                        db=db,
                        email=user["email"],
                        password=user["password"],
                        full_name=user["full_name"],
                        role=user["role"],
                    )
                except Exception:
                    pass
            db.close()
        except Exception as seed_u_err:
            print(f"User seed notice: {seed_u_err}")
        try:
            from seed_discovery_leads import parse_and_seed_discovery_leads
            parse_and_seed_discovery_leads()
        except Exception as seed_err:
            print(f"Discovery lead seed notice: {seed_err}")
    except Exception as e:
        print(f"Database initialization warning: {e}")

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
                print(f"[Calendly Worker Notice] {worker_err}")

    worker_task = asyncio.create_task(_calendly_recall_background_worker())

    yield

    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="AI Sales Voice Agent API", version="1.0.0", lifespan=lifespan)

# Trust X-Forwarded-* headers from cloudflared / localhost.run / nginx proxies.
# This makes request.base_url and request.url reflect the real public HTTPS URL
# that Twilio uses, so TwiML webhook URLs are always publicly reachable.
try:
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")
except Exception:
    pass  # uvicorn not installed or older version — webhook URL helper handles this directly

# Allowed origins for localhost and deployed environments
default_origins = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
    "http://[::1]:3000",
    "http://[::1]:5173",
]
env_cors = os.getenv("CORS_ORIGINS", "")
if env_cors:
    if env_cors.strip().startswith("["):
        try:
            default_origins.extend(json.loads(env_cors))
        except Exception:
            pass
    else:
        for o in env_cors.split(","):
            cleaned = o.strip()
            if cleaned and cleaned not in default_origins:
                default_origins.append(cleaned)

# CORS middleware for frontend (supports local dev ports, private network access, & Vercel)
app.add_middleware(
    CORSMiddleware,
    allow_origins=default_origins,
    allow_origin_regex=r"^https?:\/\/(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$|^https:\/\/.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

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
async def discover_leads_endpoint(req: DiscoverLeadsRequest):
    """
    Autonomous lead discovery from websites, domains, and requirement queries.
    """
    try:
        from ai.services.website_discovery import discovery_service
        leads = discovery_service.discover_leads(query=req.query or "", limit=req.limit or 6)
        return {"leads": leads, "count": len(leads), "query": req.query}
    except Exception as e:
        print(f"[ERROR] Failed to discover leads: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to discover leads: {str(e)}")

@app.get("/api/leads/discover")
@app.get("/api/discover-leads")
async def discover_leads_get_endpoint(query: Optional[str] = "", limit: Optional[int] = 6):
    """
    GET variant for lead discovery.
    """
    try:
        from ai.services.website_discovery import discovery_service
        leads = discovery_service.discover_leads(query=query or "", limit=limit or 6)
        return {"leads": leads, "count": len(leads), "query": query}
    except Exception as e:
        print(f"[ERROR] Failed to discover leads: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to discover leads: {str(e)}")

# ─── Real Voice Call Management ───────────────────────────────────
@app.post("/api/call/generate-pitch", response_model=GeneratePitchResponse)
async def generate_pitch_endpoint(req: GeneratePitchRequest):
    """
    Dynamically generate a personalized opening sales pitch with Ollama LLM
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
        print(f"[ERROR] Failed to generate dynamic pitch: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate dynamic pitch: {str(e)}")

@app.post("/api/call/send-pitch-email", response_model=SendPitchEmailResponse)
@app.post("/api/call/pitch-email", response_model=SendPitchEmailResponse)
async def send_pitch_email_endpoint(req: SendPitchEmailRequest):
    """
    Send the dynamic AI-generated sales pitch email to the customer.
    Supports live SMTP dispatch (SSL/STARTTLS), executive HTML rendering,
    database activity audit logging, and fallback simulation.
    """
    try:
        from app.services.email_service import email_service
        target_email = req.recipientEmail or os.getenv("DEFAULT_DESTINATION_EMAIL", "meghrana2007@gmail.com")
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
        
        # If explicitly marked failed (e.g. invalid email format or strict live requirement)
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
        print(f"[ERROR] Failed to dispatch email: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to dispatch email: {str(e)}")

@app.get("/api/call/email-status")
@app.get("/api/email/status")
async def email_status_endpoint():
    """
    Diagnostic endpoint to check SMTP server connection and email configuration status.
    """
    from app.services.email_service import email_service
    return email_service.test_smtp_connection()

@app.post("/api/call/start", response_model=CallStartResponse)
async def start_call(
    request: CallStartRequest,
    background_tasks: BackgroundTasks,
    authorization: Optional[str] = Header(None),
):
    """
    Start a REAL voice call - launches the AI agent with your microphone.
    YOU become the customer and can actually talk to the AI agent.
    """
    session_id = str(uuid.uuid4())
    
    try:
        # Resolve business & lead context for Caller Safety & AI Output Guardrails
        safety_business_id = None
        safety_lead_id = None
        resolved_phone = request.contactPhone or os.getenv("DEFAULT_DESTINATION_PHONE") or "+918320441189"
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
                    lead_obj = db_safety.scalars(select(Lead).where(Lead.id == lead_uuid)).first()
                except Exception:
                    lead_obj = None

                if lead_obj:
                    safety_lead_id = lead_obj.id
                    safety_business_id = lead_obj.business_id
                    if not request.contactPhone and lead_obj.contact_phone:
                        resolved_phone = lead_obj.contact_phone
                elif authorization:
                    from app.core.security import get_current_user
                    try:
                        auth_user = await get_current_user(authorization=authorization)
                        biz = db_safety.scalars(select(Business).where(Business.owner_id == auth_user.id)).first()
                        if biz:
                            safety_business_id = biz.id
                    except Exception:
                        pass

                if safety_business_id and resolved_phone:
                    ensure_outbound_allowed(
                        db=db_safety,
                        business_id=safety_business_id,
                        caller_phone=resolved_phone,
                        context_label="browser_voice_call_start",
                    )
            finally:
                db_safety.close()
        except CallerBlockedError as blocked_err:
            raise HTTPException(status_code=403, detail=str(blocked_err))
        except Exception as safety_init_err:
            print(f"[Caller Safety Start Notice] {safety_init_err}")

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
        
        # Store session
        active_sessions[session_id] = {
            "leadId": request.leadId,
            "companyName": request.companyName,
            "contactName": request.contactName,
            "contactRole": request.contactRole,
            "contactPhone": request.contactPhone or os.getenv("DEFAULT_DESTINATION_PHONE") or "+918320441189",
            "contactEmail": request.contactEmail or os.getenv("DEFAULT_DESTINATION_EMAIL") or os.getenv("SMTP_USER") or "meghrana2007@gmail.com",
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
                phone_val = session_ref.get("contactPhone") or os.getenv("DEFAULT_DESTINATION_PHONE") or "+918320441189"
                email_val = session_ref.get("contactEmail") or os.getenv("DEFAULT_DESTINATION_EMAIL") or os.getenv("SMTP_USER") or "meghrana2007@gmail.com"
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
async def launch_voice_call(session_id: str):
    """
    LAUNCH THE ACTUAL VOICE CALL
    This starts the interactive voice conversation where you talk through your mic
    """
    if session_id not in active_sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    
    session = active_sessions[session_id]
    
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
async def get_call_status(session_id: str):
    """Get current status of the voice call (supports both mic sessions and PSTN carrier calls)"""
    if session_id in active_sessions:
        session = active_sessions[session_id]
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

    # Fallback to database for Twilio PSTN carrier calls
    try:
        from app.db.database import SessionLocal
        from app.db.models.call import Call
        from sqlalchemy import select
        import uuid as _uuid

        db = SessionLocal()
        try:
            target_call = None
            try:
                c_uuid = _uuid.UUID(str(session_id))
                target_call = db.scalars(select(Call).where(Call.id == c_uuid)).first()
            except Exception:
                pass
            if not target_call:
                target_call = db.scalars(select(Call).where(Call.provider_call_id == str(session_id))).first()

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
    except Exception as e:
        print(f"[Warn] Error checking DB for call status: {e}")

    raise HTTPException(status_code=404, detail="Session not found")

@app.post("/api/call/{session_id}/end")
async def end_call(session_id: str):
    """End the voice call and get summary"""
    if session_id not in active_sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    
    session = active_sessions[session_id]
    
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
                    target_lead = db.scalars(select(Lead).where(Lead.id == parsed_uuid)).first()
                except Exception:
                    pass

                if not target_lead and session.get("companyName"):
                    target_lead = db.scalars(select(Lead).where(Lead.company_name == session.get("companyName"))).first()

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
@app.post("/api/telephony/calls/{session_id}/language")
async def update_call_session_language(session_id: str, req: CallLanguageRequest):
    """
    Dynamically update the active response language of an ongoing voice call session.
    Supports both local browser voice sessions and Twilio PSTN carrier calls.
    Updates the running pipeline, AI memory, DB record if present, and notifies WebSocket clients.
    """
    lang = req.language.strip().lower()
    updated = False

    # 1. Update active browser voice session
    if session_id in active_sessions:
        session = active_sessions[session_id]
        session["language"] = lang
        pipeline = session.get("pipeline")
        if pipeline:
            pipeline.language = lang
            if hasattr(pipeline, "set_language"):
                pipeline.set_language(lang)
            if hasattr(pipeline, "ai") and pipeline.ai:
                pipeline.ai._prev_language = lang
        updated = True
        print(f"[Language Switch] Live session {session_id} switched to language: {lang}")

    # 2. Update database Call record (for Twilio PSTN calls)
    try:
        from app.db.database import SessionLocal
        from app.db.models.call import Call
        from sqlalchemy import select
        import uuid as _uuid

        db = SessionLocal()
        try:
            target_call = None
            try:
                c_uuid = _uuid.UUID(str(session_id))
                target_call = db.scalars(select(Call).where(Call.id == c_uuid)).first()
            except Exception:
                pass
            if not target_call:
                target_call = db.scalars(select(Call).where(Call.provider_call_id == str(session_id))).first()

            if target_call:
                target_call.language = lang
                db.commit()
                updated = True
                print(f"[Language Switch] DB Call {target_call.id} updated language to: {lang}")
        finally:
            db.close()
    except Exception as db_err:
        print(f"[Warn] Error updating DB for call language: {db_err}")

    # 3. Broadcast language change to connected WebSocket clients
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
async def delete_session(session_id: str):
    """Delete a call session and cleanup"""
    if session_id not in active_sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    
    session = active_sessions[session_id]
    
    # Make sure call is stopped
    if session["status"] == "live":
        pipeline = session["pipeline"]
        pipeline._running = False
        pipeline.audio.stop_recording()
    
    # Unload models to free GPU memory
    if "pipeline" in session:
        try:
            session["pipeline"].unload_all()
        except:
            pass
    
    del active_sessions[session_id]
    
    return {"message": "Session deleted", "sessionId": session_id}

# ─── Session Management ────────────────────────────────────────────
@app.get("/api/sessions")
async def list_sessions():
    """List all active sessions"""
    sessions = []
    for session_id, session in active_sessions.items():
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
async def get_config():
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
    WebSocket endpoint for live real-time transcript streaming.
    Instantly pushes customer STT text and AI agent speech turns.
    """
    await websocket.accept()
    if session_id not in active_connections:
        active_connections[session_id] = []
    active_connections[session_id].append(websocket)

    # Immediately push current call state and full transcript history
    if session_id in active_sessions:
        sess = active_sessions[session_id]
        await websocket.send_json({
            "type": "init",
            "sessionId": session_id,
            "status": sess.get("status", "ready"),
            "duration": sess.get("duration", 0),
            "transcript": sess.get("transcript", [])
        })

    try:
        while True:
            # Keepalive / handle optional incoming client commands
            data = await websocket.receive_text()
            if not data:
                continue
            try:
                msg = json.loads(data)
                if isinstance(msg, dict):
                    action = msg.get("action")
                    if action == "set_language":
                        new_lang = (msg.get("language") or "").strip().lower()
                        if new_lang:
                            if session_id in active_sessions:
                                sess = active_sessions[session_id]
                                sess["language"] = new_lang
                                pipe = sess.get("pipeline")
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
                        if session_id in active_sessions:
                            sess = active_sessions[session_id]
                            sess["status"] = "completed"
                            if "pipeline" in sess and sess["pipeline"]:
                                sess["pipeline"]._running = False
                                if hasattr(sess["pipeline"], "audio"):
                                    sess["pipeline"].audio.stop_recording()
            except Exception:
                pass
    except WebSocketDisconnect:
        if session_id in active_connections and websocket in active_connections[session_id]:
            active_connections[session_id].remove(websocket)


class IntelligenceAnalyzeRequest(BaseModel):
    companyName: str
    industry: Optional[str] = "Technology"
    prospectName: Optional[str] = "Decision Maker"
    requirement: Optional[str] = None
    transcriptText: Optional[str] = None


@app.post("/api/intelligence/analyze")
async def analyze_lead_intelligence(req: IntelligenceAnalyzeRequest):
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
async def list_fine_tuned_adapters():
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
async def train_groq_lora_adapter(req: FineTuningTrainRequest):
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
async def run_groq_model_evaluation(req: ModelEvaluationRequest):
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

    resolved_adapter_path = req.adapterPath
    if req.adapterId and not resolved_adapter_path:
        meta = AdapterManager().get_adapter(req.adapterId)
        if not meta:
            raise HTTPException(status_code=404, detail=f"Adapter '{req.adapterId}' not found.")
        resolved_adapter_path = meta.adapter_path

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
