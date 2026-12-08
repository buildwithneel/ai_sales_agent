# Initial Security Findings Register — Vidur AI Sales OS

All findings below were verified directly against source files on branch `security/vidur-hardening` (commit `a428f3b`).

---

## Critical Findings

### F-01: Unauthenticated Voice Session, Discovery, Email, Intelligence & Fine-Tuning Endpoints
- **File Path:** `backend/api_server.py`
- **Relevant Functions/Endpoints:** `discover_leads_endpoint` (`:230`), `discover_leads_get_endpoint` (`:244`), `generate_pitch_endpoint` (`:259`), `send_pitch_email_endpoint` (`:289`), `email_status_endpoint` (`:330`), `start_call` (`:339`), `launch_voice_call` (`:540`), `get_call_status` (`:767`), `end_call` (`:834`), `update_call_session_language` (`:932`), `delete_session` (`:1004`), `list_sessions` (`:1030`), `get_config` (`:1046`), `websocket_call_endpoint` (`:1077`), `analyze_lead_intelligence` (`:1150`), `list_fine_tuned_adapters` (`:1261`), `train_groq_lora_adapter` (`:1275`), `run_groq_model_evaluation` (`:1307`).
- **Exact Source-Code Evidence:**
  ```python
  # backend/api_server.py:339-343, 1030, 1077
  @app.post("/api/call/start", response_model=CallStartResponse)
  async def start_call(
      request: CallStartRequest,
      background_tasks: BackgroundTasks,
      authorization: Optional[str] = Header(None),
  ):
  ...
  @app.get("/api/sessions")
  async def list_sessions():
  ...
  @app.websocket("/ws/call/{session_id}")
  async def websocket_call_endpoint(websocket: WebSocket, session_id: str):
  ```
- **Attack Scenario:** An unauthenticated remote attacker calls `GET /api/sessions` to enumerate active call IDs, connects to `WS /ws/call/{session_id}` to steal live transcripts or send `{"action": "hangup"}`, sends spam via `/api/call/send-pitch-email`, or triggers paid Groq API usage via `/api/fine-tuning/train` and `/api/evaluation/run` (supplying arbitrary `adapterPath`).
- **Security Impact:** Total unauthenticated control over voice sessions, transcript disclosure, email abuse, paid AI quota exhaustion, and arbitrary local path loading.
- **Severity:** **Critical**
- **Reproduction Method:** Send `GET /api/sessions` and `POST /api/call/start` without an `Authorization` header (with `ENVIRONMENT=production`); observe HTTP `200` and live session creation.
- **Proposed Fix:** Enforce `Depends(get_current_user)` on all session, discovery, email, pitch, and intelligence routes; enforce `Depends(require_role("admin"))` on `/api/fine-tuning/*`, `/api/evaluation/run`, and `/api/config` diagnostics; enforce workspace ownership on `session_id`; authenticate `/ws/call/{session_id}` via short-lived signed token or Bearer header + owner verification.
- **Regression Test:** `tests/test_security_api_auth.py` verifying HTTP `401`/`403` and WebSocket rejection (`4401`/`1008`) for unauthenticated and cross-tenant/non-admin callers.

### F-02: Password Verification Bypass in `POST /api/auth/change-password`
- **File Path:** `backend/app/api/routes/auth.py`
- **Relevant Function/Class:** `ChangePasswordRequest` (`:72-74`), `change_password` (`:209-239`)
- **Exact Source-Code Evidence:**
  ```python
  class ChangePasswordRequest(BaseModel):
      old_password: Optional[str] = None
      new_password: str
  ...
  if not getattr(profile, "must_change_password", False) and body.old_password:
      if not verify_password(body.old_password, profile.hashed_password or ""):
          raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password incorrect.")
  ```
- **Attack Scenario:** Any holder of an unattended or stolen session token sends `POST /api/auth/change-password` with `{"new_password": "AttackerPassword1"}` omitting `old_password` (or passing `""`), silently taking over the account without knowing the current password.
- **Security Impact:** Account takeover without current-password verification.
- **Severity:** **Critical**
- **Reproduction Method:** Authenticate as a user with `must_change_password=False` and `POST /api/auth/change-password` with `{"new_password": "newpassword123"}`; observe HTTP `200` and login with new password.
- **Proposed Fix:** Require `body.old_password` and `verify_password(...)` whenever `must_change_password` is `False`; enforce `min_length=8, max_length=128`; increment `token_version` / set `password_changed_at` to invalidate prior sessions.
- **Regression Test:** `tests/test_security_auth_jwt.py::test_change_password_requires_old_password_and_revokes_sessions`.

### F-03: Hardcoded Predictable Admin Credentials in `seed_users.py` Executed on Startup Without Environment Guard
- **File Path:** `backend/seed_users.py`, `backend/api_server.py`
- **Relevant Code:** `SEED_USERS` (`seed_users.py:11-57`), `lifespan` (`api_server.py:45-63`)
- **Exact Source-Code Evidence:**
  ```python
  # backend/seed_users.py:11-29, 44-53
  SEED_USERS = [
      {"email": "admin@vidur.in", "password": "admin@2026", "full_name": "Vidur Administrator", "role": "admin"},
      {"email": "neel@vidur.in", "password": "neelit002", "full_name": "Neel Agrawal", "role": "admin"},
      {"email": "megh@vidur.in", "password": "meghce099", "full_name": "Megh Rana", "role": "admin"},
  ...
  ```
- **Attack Scenario:** In any production deployment started via `api_server.py`, importing `seed_users` creates 4 `admin` accounts with publicly known weak passwords (`admin@2026`, `neelit002`, `meghce099`, `Admin@Vidur2024!`) and `must_change_password=False`, giving any attacker immediate admin access.
- **Security Impact:** Full administrative compromise in production.
- **Severity:** **Critical**
- **Reproduction Method:** Boot `api_server.py` against a fresh database with `ENVIRONMENT=production`; log in as `admin@vidur.in` / `admin@2026` and call `GET /api/admin/users`.
- **Proposed Fix:** Wrap seeding in an explicit function that refuses to run unless `ENVIRONMENT=development` (or an explicit `ENABLE_DEV_SEED=true` flag in non-production), remove top-level side effects on import, and set `must_change_password=True` for seeded development accounts.
- **Regression Test:** `tests/test_security_auth_jwt.py::test_seed_users_blocked_in_production`.

### F-04: Predictable Fallback JWT Secret & Permissive Development Mock-User Default
- **File Path:** `backend/app/core/config.py`, `backend/app/core/security.py`
- **Relevant Functions/Classes:** `Settings` (`config.py:22-36`), `get_jwt_secret` (`security.py:43-45`), `is_dev_mock_user_allowed` (`security.py:93-100`)
- **Exact Source-Code Evidence:**
  ```python
  # backend/app/core/config.py:23, 34-35
  ENVIRONMENT: str = "development"
  SECRET_KEY: str = "dev-secret-key-change-in-production-min-32-chars-long"
  DISABLE_DEV_MOCK_USER: bool = False
  ```
- **Attack Scenario:** If `SECRET_KEY` is left unset in production, an attacker signs arbitrary JWTs (including `role="admin"`) using `"dev-secret-key-change-in-production-min-32-chars-long"`. If `ENVIRONMENT` is left unset, `get_current_user` authenticates unauthenticated requests as the mock user.
- **Security Impact:** Complete authentication bypass and admin token forgery.
- **Severity:** **Critical**
- **Reproduction Method:** Forge an HS256 JWT with `role="admin"` using `"dev-secret-key-change-in-production-min-32-chars-long"` and call `GET /api/admin/users`.
- **Proposed Fix:** Enforce startup validation failing fast if `ENVIRONMENT` is `production` or `staging` and `SECRET_KEY` is missing, < 32 chars, or matches known default/weak strings; default `DISABLE_DEV_MOCK_USER=True` unless explicitly enabled in `development`.
- **Regression Test:** `tests/test_security_auth_jwt.py::test_production_rejects_default_or_weak_secret` and `test_mock_user_disabled_in_production_and_default`.

### F-05: JWT Validation Flaws (Mixed Symmetric/Asymmetric Algorithms, Disabled `aud`, Missing `iss`/`type`, No DB Role/Revocation Check)
- **File Path:** `backend/app/core/security.py`
- **Relevant Functions:** `create_access_token` (`:48-70`), `get_current_user` (`:103-177`)
- **Exact Source-Code Evidence:**
  ```python
  payload = jwt.decode(
      token,
      secret,
      algorithms=["HS256", "RS256", "ES256"],
      options={"verify_aud": False},
  )
  ...
  return AuthenticatedUser(
      id=user_id,
      email=payload.get("email"),
      role=payload.get("role", "authenticated"),
  )
  ```
- **Attack Scenario:** (1) Mixing `HS256` with `RS256`/`ES256` creates algorithm-confusion exposure if an asymmetric public key is configured in `SUPABASE_JWT_SECRET`. (2) Tokens with wrong `aud`, wrong `iss`, or refresh/non-access `type` are accepted. (3) Demoted/deleted users or users who changed passwords continue operating with valid 24h JWTs because `Profile` is never checked in `get_current_user`.
- **Security Impact:** Privilege retention after revocation/demotion/deletion and potential JWT confusion.
- **Severity:** **Critical**
- **Reproduction Method:** Decode a token after changing password or demoting `Profile.role` from `admin` to `sales_rep`; observe `get_current_user` still grants `admin`. Also submit a token with wrong `aud` or `iss`.
- **Proposed Fix:** Restrict `algorithms=["HS256"]` for symmetric secrets (or explicit asymmetric key mode), validate `iss`, `aud`, `exp`, `iat`, `sub`, and `typ="access"`, look up `Profile` server-side to enforce `is_active`, authoritative `Profile.role`, and `token_version` (supporting revocation on password change, role change, logout, and deletion).
- **Regression Test:** `tests/test_security_auth_jwt.py` covering wrong `alg`, `none` alg, wrong `iss`, wrong `aud`, expired token, revoked token, password-change invalidation, and modified role claim.

### F-06: Unauthenticated Twilio Callbacks & Fail-Open Signature Verification
- **File Path:** `backend/app/api/routes/telephony.py`, `backend/app/services/twilio_service.py`
- **Relevant Functions:** `twilio_status_callback` (`telephony.py:886`), `twilio_amd_callback` (`telephony.py:954`), `twilio_media_stream_websocket` (`telephony.py:845`), `twilio_voice_webhook` (`telephony.py:348`), `twilio_gather_webhook` (`telephony.py:502`), `TwilioService.validate_webhook_signature` (`twilio_service.py:163-192`)
- **Exact Source-Code Evidence:**
  ```python
  # backend/app/services/twilio_service.py:169-170
  if not cls.is_live_configured():
      return True
  ```
  `twilio_status_callback` and `twilio_amd_callback` never invoke `validate_webhook_signature` at all.
- **Attack Scenario:** Any attacker posts forged `CallStatus=completed` or `AnsweredBy=machine_start` to `/api/telephony/twilio/status-callback` or `/amd-callback`, or sends forged requests to `/twilio/voice` and `/twilio/gather` when Twilio credentials are incomplete in production, terminating calls, triggering fake retries/analysis, or poisoning `logs/tunnel_url.txt` via the `Host` header (`telephony.py:357-366`).
- **Security Impact:** Unauthenticated call state hijacking, toll/retry fraud, transcript corruption, and webhook URL poisoning.
- **Severity:** **Critical**
- **Reproduction Method:** `POST /api/telephony/twilio/status-callback` with `CallSid=<valid_sid>&CallStatus=completed` and no `X-Twilio-Signature`; observe HTTP `200` and DB state mutation.
- **Proposed Fix:** Verify `X-Twilio-Signature` using official `RequestValidator` on `/twilio/voice`, `/twilio/gather`, `/twilio/status-callback`, `/twilio/amd-callback`, and `/twilio/stream/{call_id}`; reject missing/invalid signatures unconditionally in production/staging (never fail open); use canonical `TWILIO_WEBHOOK_BASE_URL` or trusted proxy URL without trusting raw `Host` header to mutate `logs/tunnel_url.txt`.
- **Regression Test:** `tests/test_security_telephony.py` testing missing/forged signatures on every callback and production fail-closed behavior.

### F-07: Unauthenticated Discovery Endpoints Leak & Mutate Cross-Tenant Data and Auto-Create Admin Profile
- **File Path:** `backend/app/api/routes/discovery.py`, `backend/app/services/discovery_service.py`
- **Relevant Functions:** `scan_public_sources`, `get_discovered_leads` (`discovery.py:11, 26`; `discovery_service.py:152-362`)
- **Exact Source-Code Evidence:**
  ```python
  # discovery.py:26-43
  @router.get("/leads", response_model=List[DiscoveredLeadEnrichment])
  def get_discovered_leads(..., db: Session = Depends(get_db)):
      return DiscoveryService.get_discovered_leads(db=db, ...)
  ```
  `discovery_service.py:182` selects `db.scalars(select(Business)).first()`, and `:187-195` creates `Profile(..., role="admin")`.
- **Attack Scenario:** Unauthenticated caller invokes `GET /api/discovery/leads` to dump every tenant's leads (`contact_email`, `contact_phone`, `requirement`), or calls `POST /api/discovery/scan` to inject leads into the first tenant's workspace.
- **Security Impact:** Unauthenticated cross-tenant PII disclosure and data pollution.
- **Severity:** **Critical**
- **Reproduction Method:** Send `GET /api/discovery/leads` without auth across two seeded businesses; observe leads from all tenants returned.
- **Proposed Fix:** Require `Depends(get_current_user)` on both discovery endpoints, pass `owner_id=current_user.id`, scope lead lookup/dedup strictly to businesses owned by `current_user.id`, and remove synthetic `Profile(role="admin")` auto-creation.
- **Regression Test:** `tests/test_security_multitenancy.py::test_discovery_requires_auth_and_is_tenant_isolated`.

---

## High Findings

### F-08: Cross-Tenant IDOR in CRM Lead/Call Sync Endpoints
- **File Path:** `backend/app/services/crm_service.py`, `backend/app/api/routes/crm.py`
- **Relevant Functions:** `CRMService.sync_lead_to_crm` (`:328-340`), `CRMService.sync_call_outcome_to_crm` (`:396-436`)
- **Exact Source-Code Evidence:**
  ```python
  lead = db.scalars(select(Lead).where(Lead.id == lead_id)).first()
  ...
  call = db.scalars(select(Call).where(Call.id == call_id)).first()
  ...
  if lead and ("INTERESTED" in outcome_status or "QUALIFIED" in outcome_status):
      lead.status = "qualified"
  ```
- **Attack Scenario:** Authenticated Tenant B supplies Tenant A's `lead_id` or `call_id` to `/api/crm/sync/lead/{lead_id}` or `/api/crm/sync/call/{call_id}`, reading Tenant A's lead company name and mutating Tenant A's `lead.status`.
- **Security Impact:** Cross-tenant IDOR (unauthorized read + state modification).
- **Severity:** **High**
- **Reproduction Method:** Authenticate as User B and call `POST /api/crm/sync/lead/{user_a_lead_id}`; observe `200 OK` with User A's `company_name`.
- **Proposed Fix:** Join `Business` and filter `Business.owner_id == owner_id` in both methods; return `404` when unowned.
- **Regression Test:** `tests/test_security_multitenancy.py::test_crm_sync_cross_tenant_blocked`.

### F-09: Cross-Tenant IDOR in Calendly Trackings, Simulate-Booking & Manual SMS Dispatch + Unauthenticated Webhook
- **File Path:** `backend/app/api/routes/calendly.py`, `backend/app/services/calendly_service.py`
- **Relevant Functions:** `calendly_webhook` (`:61`), `list_calendly_trackings` (`:145`), `simulate_booking` (`:200`), `manual_dispatch_calendly_sms` (`:267`)
- **Exact Source-Code Evidence:**
  `list_calendly_trackings` runs `select(CalendlyTracking)` without filtering by `current_user.id`; `simulate_booking` looks up `CalendlyTracking.id == tracking_id` with no ownership check; `manual_dispatch_calendly_sms` never passes `current_user.id` to `dispatch_calendly_sms_and_track`; `calendly_webhook` verifies no signature.
- **Attack Scenario:** Tenant B calls `GET /api/calendly/trackings` to read all tenants' prospect phones/emails/links, marks Tenant A's trackings booked, or triggers SMS to Tenant A's leads; unauthenticated attackers spoof `POST /api/calendly/webhook` to cancel follow-ups.
- **Security Impact:** Cross-tenant PII exposure, unauthorized SMS dispatch, and booking state tampering.
- **Severity:** **High**
- **Reproduction Method:** Authenticate as User B and call `GET /api/calendly/trackings` when User A owns a tracking; observe User A's tracking returned.
- **Proposed Fix:** Join `Lead -> Business` filtered by `Business.owner_id == current_user.id` on all Calendly user endpoints; verify Calendly webhook signing secret (`Calendly-Webhook-Signature`) when configured and reject unsigned webhooks in production.
- **Regression Test:** `tests/test_security_multitenancy.py::test_calendly_cross_tenant_isolation` and `tests/test_security_telephony.py::test_calendly_webhook_signature`.

### F-10: Unauthenticated Call Webhook Endpoint (`POST /api/calls/{call_id}/webhook`) & Replay/Concurrency Bugs
- **File Path:** `backend/app/api/routes/calls.py`, `backend/app/services/call_service.py`
- **Relevant Functions:** `call_webhook` (`calls.py:220`), `CallService.process_call_webhook` (`call_service.py:182-262`)
- **Exact Source-Code Evidence:**
  `call_webhook` has no signature/HMAC/bearer auth; `process_call_webhook` binds `call.provider_call_id` if unset and queries `CallWebhookEvent` without catching `IntegrityError` under concurrent requests.
- **Attack Scenario:** Attacker sends forged `call.completed` payload to `/api/calls/{call_id}/webhook` to alter call status, outcome, and transcripts; concurrent duplicates cause unhandled 500 `IntegrityError`.
- **Security Impact:** Unauthenticated call state/transcript manipulation and concurrency 500 errors.
- **Severity:** **High**
- **Reproduction Method:** `POST /api/calls/{call_id}/webhook` without auth or signature; observe `200 OK` status update.
- **Proposed Fix:** Enforce HMAC webhook secret verification (or require auth when webhook secret is unset in non-dev) and handle `IntegrityError` on `CallWebhookEvent` insert cleanly as idempotent duplicate.
- **Regression Test:** `tests/test_security_telephony.py::test_call_webhook_requires_valid_signature_and_is_idempotent`.

### F-11: SSRF in Website Discovery & Crawler Adapters (Redirect Bypass, DNS Rebinding, Unchecked URL Fetch)
- **File Path:** `backend/app/services/discovery_adapters/website_crawler_adapter.py`, `backend/ai/services/website_discovery.py`
- **Relevant Functions:** `CompanyWebsiteCrawlerAdapter.crawl_url` (`website_crawler_adapter.py:83-94`), `WebsiteDiscoveryService._is_safe_target_url` & `fetch_website_content` (`website_discovery.py:105-145`)
- **Exact Source-Code Evidence:**
  `crawl_url` calls `urllib.request.urlopen(req, timeout=3.0)` with zero URL/IP checks; `fetch_website_content` resolves DNS prior to `urlopen`, follows HTTP redirects automatically without re-validating redirect targets, and reads unbounded response bytes (`response.read()`).
- **Attack Scenario:** Attacker triggers discovery against a domain redirecting `302 -> http://169.254.169.254/latest/meta-data/` or uses DNS rebinding / `crawl_url` directly against internal services.
- **Security Impact:** Server-Side Request Forgery (cloud metadata credential theft, internal network probing).
- **Severity:** **High**
- **Reproduction Method:** Pass `http://127.0.0.1:8000/health` to `crawl_url` or a local redirect server pointing to `127.0.0.1` to `fetch_website_content`.
- **Proposed Fix:** Implement a centralized SSRF-safe HTTP fetcher (`backend/app/core/ssrf.py`) that enforces `http`/`https`, resolves and checks all IPs (blocking loopback, private, link-local, multicast, reserved, unspecified), disables automatic unsafe redirects (validating every hop `Location`), pins/re-validates resolved IPs, and caps response bytes (e.g., 1 MB).
- **Regression Test:** `tests/test_security_ssrf_and_uploads.py` covering private IPs, localhost, metadata IP, file:// scheme, and 302 redirect to `127.0.0.1`/`169.254.169.254`.

### F-12: Self-Service Subscription Tier Escalation (`PUT /api/auth/subscription`)
- **File Path:** `backend/app/api/routes/auth.py`
- **Relevant Function:** `update_subscription` (`:256-300`)
- **Exact Source-Code Evidence:**
  ```python
  profile.subscription_tier = body.subscription_tier
  db.commit()
  ```
- **Attack Scenario:** Any `sales_rep` calls `PUT /api/auth/subscription` with `{"subscription_tier": "Enterprise"}` without payment or admin approval.
- **Security Impact:** Unauthorized privilege/entitlement escalation.
- **Severity:** **High**
- **Reproduction Method:** Authenticate as `sales_rep` and `PUT /api/auth/subscription` with `Enterprise`.
- **Proposed Fix:** Restrict tier updates to administrators (`require_role("admin")` or dedicated `/admin/users/{id}/subscription`), returning `403` for non-admin self-upgrades (while keeping `/admin` billing control intact).
- **Regression Test:** `tests/test_security_auth_jwt.py::test_non_admin_cannot_self_escalate_subscription`.

### F-13: Missing `X-Twilio-Signature` Verification & Session/SID Binding on WebSockets (`WS /api/telephony/twilio/stream/{call_id}`, `WS /ws/call/{session_id}`)
- **File Path:** `backend/app/api/routes/telephony.py`, `backend/api_server.py`
- **Relevant Functions:** `twilio_media_stream_websocket` (`telephony.py:845-880`), `websocket_call_endpoint` (`api_server.py:1077-1139`)
- **Exact Source-Code Evidence:**
  Both endpoints call `await websocket.accept()` unconditionally without token/signature verification, SID validation, duplicate-stream rejection, idle timeout, or payload size limits.
- **Attack Scenario:** Unauthenticated client connects to `/api/telephony/twilio/stream/{call_id}` or `/ws/call/{session_id}` to hijack stream SIDs, inject fake media events, read transcripts, or hang up calls.
- **Security Impact:** Unauthorized real-time call hijacking, eavesdropping, and DoS.
- **Severity:** **High**
- **Reproduction Method:** Open a WebSocket to `/ws/call/<session_id>` or `/api/telephony/twilio/stream/<call_id>` without credentials; observe immediate `accept()` and `init` transcript payload.
- **Proposed Fix:** Require JWT/signed stream token + ownership check on `/ws/call/{session_id}`; verify Twilio signature/signed stream token + DB `Call.id`/`provider_call_id` + single active stream lock on `/twilio/stream/{call_id}`; enforce max frame size (e.g. 64 KB), idle timeout, and `finally:` cleanup.
- **Regression Test:** `tests/test_security_telephony.py` for unauthorized WS, duplicate stream rejection, invalid call ID, and oversized payload handling.

### F-14: Twilio Replay, Duplicate Retry Creation, Post-Call Re-Execution & Call State Machine Bypass
- **File Path:** `backend/app/api/routes/telephony.py`, `backend/app/services/telephony_service.py`
- **Relevant Functions:** `twilio_voice_webhook` (`:394, 460`), `twilio_gather_webhook` (`:826`), `twilio_status_callback` (`:886-951`), `twilio_amd_callback` (`:986`), `TelephonyService.drop_voicemail` (`:638`)
- **Exact Source-Code Evidence:**
  - `twilio_status_callback` calls `generate_call_analysis` outside `if call.status != "completed":` and creates retries without locking.
  - `twilio_voice_webhook` sets `call.status = "in_progress"` unconditionally (`:460`), reopening terminal calls.
  - `CallWebhookEvent` is never consulted in `telephony.py`.
- **Attack Scenario:** Replayed or out-of-order Twilio callbacks reopen completed/failed calls, duplicate retry calls, and overwrite transcripts/analysis.
- **Security Impact:** Billing/dialing duplication and call state corruption.
- **Severity:** **High**
- **Reproduction Method:** Send `status-callback` with `CallStatus=completed` twice or `twilio/voice` on an already-`completed` call; observe `in_progress` transition and repeated analysis.
- **Proposed Fix:** Record `(provider, event_id)` in `CallWebhookEvent` for Twilio callbacks, use `validate_call_transition` consistently across `telephony.py` and `telephony_service.py`, and use DB row locking (`with_for_update`) / atomic status check before post-call analysis or retry creation.
- **Regression Test:** `tests/test_security_telephony.py::test_twilio_replay_and_invalid_state_transitions`.

### F-15: Caller Safety Missing Confidence Default (`0.95` / `0.92`) & Process-Local-Only Concurrency on SQLite/Multi-Worker
- **File Path:** `backend/ai/safety/speaker_attribution.py`, `backend/app/services/safety/policy_service.py`
- **Relevant Functions:** `verify_speaker_attribution` (`speaker_attribution.py:55-57`), `verify_transcript_quality` (`:165-169`), `CallerSafetyPolicyService` (`policy_service.py:93-99, 486-491`)
- **Exact Source-Code Evidence:**
  ```python
  conf = float(speaker_confidence) if speaker_confidence is not None else (
      0.95 if normalized_speaker in ("caller", "agent") else 0.0
  )
  ```
- **Attack Scenario:** When an STT/telephony adapter omits `speaker_confidence` (passing `None`), `verify_speaker_attribution` fabricates `0.95` verified confidence and issues caller strikes/blocks without verified attribution.
- **Security Impact:** False-positive caller penalties/blocks when attribution confidence is missing.
- **Severity:** **High**
- **Reproduction Method:** Call `verify_speaker_attribution("caller", speaker_confidence=None)` and observe `verified_for_enforcement=True` with `confidence=0.95`.
- **Proposed Fix:** Never treat missing `speaker_confidence` as verified (`0.95`) unless an explicit deterministic channel leg verification flag (`deterministic_channel=True`, e.g., Twilio `<Gather>` on verified inbound caller leg) is passed; otherwise treat `speaker_confidence=None` as unverified (`confidence=0.0`, `verified_for_enforcement=False`) and route severe cases to `admin_review` without auto-striking. Also enforce DB-backed idempotency/locking across strike issuance.
- **Regression Test:** `tests/test_security_caller_safety.py::test_missing_speaker_confidence_never_auto_strikes`.

### F-16: Unbounded `_CALL_BRAINS` & `active_sessions` Memory Retention + Cross-Call `"default"` Brain Leak
- **File Path:** `backend/app/api/routes/telephony.py`, `backend/api_server.py`
- **Relevant Symbols:** `_CALL_BRAINS`, `get_or_create_brain` (`telephony.py:52, 61-95`), `active_sessions`, `active_connections` (`api_server.py:30-31`)
- **Exact Source-Code Evidence:**
  `telephony.py:63`: `call_id_str = str(call.id) if call else "default"`. Entries in `_CALL_BRAINS` and `active_sessions` are never expired by TTL or evicted when calls end.
- **Attack Scenario:** Unmatched calls share `_CALL_BRAINS["default"]`, leaking prior prospect conversation memory into a subsequent caller's AI context; long-running servers leak all transcripts and ML pipelines in RAM until OOM.
- **Security Impact:** Cross-caller conversation/PII leakage and memory exhaustion DoS.
- **Severity:** **High**
- **Reproduction Method:** Call `get_or_create_brain(call=None)` twice across two sessions; observe identical `ConversationMemory` object returned.
- **Proposed Fix:** Replace `"default"` with a unique per-session/per-`CallSid` key (never shared across calls), wrap `_CALL_BRAINS` and `active_sessions` in bounded TTL session stores with automatic cleanup on call termination and periodic background eviction + max session caps.
- **Regression Test:** `tests/test_security_session_cleanup.py`.

---

## Medium Findings

### F-17: Unconditional `ProxyHeadersMiddleware(trusted_hosts="*")` & Overly Permissive CORS
- **File Path:** `backend/api_server.py`, `backend/app/main.py`, `backend/app/core/config.py`
- **Exact Source-Code Evidence:** `ProxyHeadersMiddleware(trusted_hosts="*")` (`api_server.py:106`), `CORS_ORIGINS` default includes `"*"` (`config.py:36`) paired with `allow_credentials=True` and `^https:\/\/.*\.vercel\.app$` (`main.py:45`, `api_server.py:136`).
- **Attack Scenario:** Any third-party `*.vercel.app` site can issue credentialed cross-origin requests; remote clients can spoof `X-Forwarded-Host`/`X-Forwarded-Proto`.
- **Security Impact:** Cross-origin credentialed API exposure and proxy URL spoofing.
- **Severity:** **Medium**
- **Reproduction Method:** Send `Origin: https://attacker.vercel.app` to `/api/auth/me` and inspect `Access-Control-Allow-Origin` + `Access-Control-Allow-Credentials: true`.
- **Proposed Fix:** Remove `"*"` from `CORS_ORIGINS` when `allow_credentials=True`, restrict `TRUSTED_PROXY_HOSTS` via config (defaulting to loopback/configured proxies rather than `"*"`), and scope Vercel regex or require explicit `CORS_ORIGINS` in production.
- **Regression Test:** `tests/test_security_api_hardening.py::test_cors_rejects_untrusted_origins_in_prod`.

### F-18: Process-Local Email-Only Login Lockout & Auth Timing Side-Channel
- **File Path:** `backend/app/services/auth_service.py`
- **Relevant Functions:** `check_lockout`, `record_failed_attempt`, `authenticate_user` (`:47-138`)
- **Attack Scenario:** Attackers rotate IPs/workers or spray passwords across accounts without IP throttling, lock out arbitrary known emails via 5 failed attempts, or enumerate valid emails via bcrypt timing difference.
- **Security Impact:** Brute-force bypass across workers, targeted account-lockout DoS, and email enumeration.
- **Severity:** **Medium**
- **Reproduction Method:** Attempt login with nonexistent vs existent email and compare response path; test lockout across two DB-backed calls after resetting in-memory dict.
- **Proposed Fix:** Persist failed login throttling in database (keyed by `(email, client_ip)` and per-IP sliding window) and run dummy bcrypt verification when user does not exist for constant-time response.
- **Regression Test:** `tests/test_security_auth_jwt.py::test_db_backed_rate_limit_and_ip_throttling`.

### F-19: CSV Import Memory/Fallback Issue & CSV Formula Injection on Export (Backend + Frontend)
- **File Path:** `backend/app/api/routes/leads.py`, `backend/app/services/lead_service.py`, `src/utils/exportLeads.ts`
- **Relevant Functions:** `import_leads_csv` (`leads.py:49`), `export_leads_csv` (`leads.py:206`), `LeadService.import_lead_records` (`lead_service.py:268-278`), `exportToCSV`/`exportToXLSX` (`exportLeads.ts:77-117`)
- **Attack Scenario:** (1) Lead fields starting with `=`, `+`, `-`, `@` execute formulas when opened in Excel. (2) Uploading huge files buffers entire payload in RAM before size check. (3) Passing another tenant's `business_id` to `import_lead_records` silently falls back to the caller's own business instead of rejecting with error.
- **Security Impact:** Client-side spreadsheet formula injection, memory DoS on upload, and silent wrong-workspace mutation.
- **Severity:** **Medium**
- **Reproduction Method:** Import a lead with `company_name="=CMD|'/C calc'!A0"` and export via `/api/leads/export/csv` or `exportToCSV`.
- **Proposed Fix:** Neutralize dangerous formula prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`) on CSV/XLSX export; stream-check upload size before reading full body; fail closed (`ValueError`) when explicit `business_id` is not owned by `owner_id`.
- **Regression Test:** `tests/test_security_ssrf_and_uploads.py::test_csv_formula_injection_neutralized_and_oversized_rejected`.

### F-20: Unpinned `trust_remote_code=True` in `ParamEngine.load()` & Unescaped `.format()` Prompt Injection Surface
- **File Path:** `backend/ai/brain.py`, `backend/ai/prompts.py`
- **Relevant Functions:** `ParamEngine.load` (`brain.py:58-63`), `AIBrain._get_system_prompt` (`brain.py:187-203`)
- **Exact Source-Code Evidence:**
  `AutoModelForCausalLM.from_pretrained(self.model_id, trust_remote_code=True, device_map="cuda")` with no pinned `revision` and no opt-in gate; `template.format(company_info=..., products_services=..., campaign_goal=...)`.
- **Attack Scenario:** Untrusted business/lead text containing `{campaign_goal}` or injection strings corrupts `.format()` or overrides system instructions; loading unpinned HuggingFace code executes arbitrary remote Python if `provider="param"` is invoked.
- **Security Impact:** Remote code execution risk on model load and prompt injection / crash via format strings.
- **Severity:** **Medium**
- **Reproduction Method:** Instantiate `AIBrain(company_info="{bad_placeholder}")` and call `_get_system_prompt()`.
- **Proposed Fix:** Disable `trust_remote_code` by default (require explicit `ALLOW_REMOTE_MODEL_CODE=true` + pinned `PARAM_MODEL_REVISION`), wrap untrusted fields in explicit `<untrusted_context>` delimiters with safe `.replace()` substitution instead of `.format()`, and enforce tool/output validation independently of LLM output.
- **Regression Test:** `tests/test_security_ai_safety.py`.

### F-21: HTML Injection in Outbound Pitch Emails (`EmailService.generate_html_body`)
- **File Path:** `backend/app/services/email_service.py`
- **Relevant Function:** `EmailService.generate_html_body` (`:221-299`)
- **Attack Scenario:** Unescaped `<script>` or HTML tags in `subject`, `body_text`, or `pitch_snippet` are embedded verbatim into HTML email templates.
- **Security Impact:** Phishing/HTML content spoofing inside branded Vidur emails.
- **Severity:** **Medium**
- **Reproduction Method:** Pass `<img src=x onerror=alert(1)>` in `body_text` to `EmailService.generate_html_body`.
- **Proposed Fix:** `html.escape()` `subject`, `body_text`, `pitch_snippet`, and `recipient_name` before linkification and HTML template assembly, and sanitize `\r`/`\n` in email headers.
- **Regression Test:** `tests/test_security_api_hardening.py::test_email_html_escaping_and_header_injection`.

### F-22: Admin Audit Gaps, Unvalidated Role Assignment, Missing Audit Trail & Cascade-Delete Destruction of `ActivityLog`
- **File Path:** `backend/app/api/routes/admin.py`, `backend/app/db/models/profile.py`, `backend/app/services/admin_service.py`
- **Relevant Code:** `AdminCreateUserRequest`, `AdminUpdateUserCredentialsRequest`, `delete_user_by_admin`, `simulate_fraud_spike` (`admin.py:42-55, 100-198, 340`), `Profile.activity_logs` (`profile.py:27-32`)
- **Attack Scenario:** Deleting a user wipes their `ActivityLog` entries (`cascade="all, delete-orphan"`), breaking WORM audit requirements; `update_user_by_admin` accepts arbitrary `role` strings and does not revoke tokens; `simulate_fraud_spike` lacks a `datetime` import and call-count upper bound.
- **Security Impact:** Audit trail loss, invalid role state, and runtime `NameError` / DoS in admin route.
- **Severity:** **Medium**
- **Reproduction Method:** Call `DELETE /api/admin/users/{id}` and check `ActivityLog`; call `POST /api/admin/fraud/simulate-spike`.
- **Proposed Fix:** Enforce `Literal["sales_rep", "admin"]` on admin user schemas, write `ActivityLog` on all admin user mutations, revoke target user sessions on role/password/delete actions, change `ActivityLog.user_id` FK / ORM relationship so audit logs are preserved (`SET NULL` or soft-delete `is_active=False`), and fix `simulate_fraud_spike`.
- **Regression Test:** `tests/test_security_auth_jwt.py::test_admin_user_mutation_audit_and_revocation`.

### F-23: Frontend Open Redirect on Login, Client-Only Token Freshness, and `localStorage` Transcript Persistence
- **File Path:** `src/pages/Login.tsx`, `src/context/AuthContext.tsx`, `src/services/callService.ts`, `src/pages/AICalling.tsx`, `src/services/dataBackboneService.ts`
- **Exact Source-Code Evidence:** `Login.tsx:28, 38` navigates directly to `searchParams.get('redirect')`; `AuthContext.tsx` never verifies `/api/auth/me` on load; `callService.ts:15` reads `localStorage.getItem('token')`; `AICalling.tsx:135-138` writes call results/transcripts to `localStorage`.
- **Attack Scenario:** `/login?redirect=//evil.com` or stale `sessionStorage` state; persisted call transcripts remain in `localStorage` across sessions on shared devices.
- **Security Impact:** Open redirect / stale session UI exposure / residual PII in browser storage.
- **Severity:** **Medium**
- **Reproduction Method:** Navigate to `/login?redirect=//example.com` and sign in.
- **Proposed Fix:** Validate `redirectTarget` to relative same-origin paths only (`/^\/(?!\/)[^\\]*$/`); verify `/api/auth/me` on `AuthProvider` mount and handle 401 expiry cleanly; remove `localStorage.getItem('token')` fallback and move transient call result cache from `localStorage` to `sessionStorage` cleared on `logout()`.
- **Regression Test:** Frontend `npm run lint` + `npm run build` + unit/static verification checks.

### F-24: Missing API Security Headers, Request Size Limits, Rate Limiting, and Unconditional `/docs` in Production
- **File Path:** `backend/api_server.py`, `backend/app/main.py`
- **Attack Scenario:** Production exposes `/docs`, `/redoc`, `/openapi.json`, lacks `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` on auth/API responses, lacks global request-size limits, and lacks API rate limiting.
- **Security Impact:** Information disclosure, clickjacking/MIME sniffing, and unthrottled endpoint abuse.
- **Severity:** **Medium**
- **Proposed Fix:** Add `SecurityHeadersMiddleware`, request-body size middleware, sliding-window rate limiter for sensitive/auth/AI/discovery endpoints, and disable `/docs`/`/redoc`/`/openapi.json` when `ENVIRONMENT=production`.
- **Regression Test:** `tests/test_security_api_hardening.py`.

---

## Low Findings

### F-25: DevSecOps Hardening Gaps (Unpinned GitHub Actions, Root Docker Container User, Missing Security Scanners)
- **File Path:** `.github/workflows/ci-cd.yml`, `backend/Dockerfile`, `Dockerfile.frontend`
- **Exact Source-Code Evidence:** Actions use floating tags (`actions/checkout@v4`, `actions/setup-node@v4`, `actions/setup-python@v5`, `actions/upload-artifact@v4`, `actions/download-artifact@v4`); workflow has no top-level minimal `permissions:`; `backend/Dockerfile` runs as `root` with no `HEALTHCHECK`; CI lacks `pip-audit`, `bandit`, `npm audit`, and secret/SAST scanning (`gitleaks`/CodeQL).
- **Attack Scenario:** Compromised upstream action tag or container breakout runs as root; vulnerable dependencies ship undetected.
- **Security Impact:** Supply-chain and container privilege-escalation exposure.
- **Severity:** **Low** (Hardening)
- **Proposed Fix:** Add non-root user + `HEALTHCHECK` to `backend/Dockerfile`, add least-privilege `permissions:` and `bandit`/`pip-audit`/`npm audit`/secret-scanning jobs to `.github/workflows/ci-cd.yml` (and document/pin Action references cleanly).
- **Regression Test:** Validate YAML syntax, `docker build` / Dockerfile lint, and run `bandit` / `npm audit` locally.

### F-26: Hardcoded Personal Default Phone/Email/Calendly & Plaintext PII Logging
- **File Path:** `backend/api_server.py` (`:191, 299, 602, 658`), `backend/pipeline/orchestrator.py` (`:202, 227, 672`), `backend/app/services/twilio_service.py` (`:335, 392, 626`), `backend/app/api/routes/calendly.py` (`:57, 139`), `backend/app/db/models/business.py` (`:28`)
- **Attack Scenario:** Logs and default schemas leak developer personal contact details (`+918320441189`, `meghrana2007@gmail.com`) and full raw prospect transcripts/phone numbers to stdout logs.
- **Security Impact:** PII exposure in application logs and unintended fallback contact dispatch.
- **Severity:** **Low**
- **Proposed Fix:** Replace personal hardcoded defaults with empty/configurable placeholders (`os.getenv(...)` or `None`), redact/mask phone numbers, emails, and transcript content in logs, and document retention/encryption posture.
- **Regression Test:** `tests/test_security_api_hardening.py::test_logs_mask_sensitive_pii_and_tokens`.
