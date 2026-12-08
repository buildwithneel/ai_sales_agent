# Initial Architecture & Security Baseline — Vidur AI Sales OS

**Repository:** `https://github.com/buildwithneel/ai_sales_agent`  
**Active Branch:** `security/vidur-hardening`  
**Base Commit:** `a428f3b` (`chore(deploy): prepare production deployment config and remove gemma3:4b dependencies`)  
**Audit Date:** 2026-12-08

---

## 1. High-Level System Architecture

Vidur AI Sales OS is a full-stack B2B AI sales automation and voice-calling platform split into three runtime tiers:

1. **Frontend SPA (`src/`)**:
   - **Stack:** React 18, TypeScript, Vite 5 (`package.json`, `vite.config.ts`, `vercel.json`).
   - **Auth & State:** `AuthProvider` (`src/context/AuthContext.tsx`) manages JWTs in `sessionStorage` (`vidur_auth_token`, `vidur_auth_user`) and pushes an in-memory copy to `dataBackboneService.ts` (`setServiceToken`). Route guards (`ProtectedRoute` in `src/components/auth/ProtectedRoute.tsx` and `AdminRoute` in `src/App.tsx`) check client-side `isAuthenticated` / `isAdmin`.
   - **Services:** `callService.ts`, `dataBackboneService.ts`, `businessService.ts`, `callerSafetyService.ts`, `leadService.ts` communicate over REST (`/api/*`) and WebSocket (`/ws/call/{session_id}`).

2. **Backend API & Real-Time Voice Server (`backend/`)**:
   - **Dual Entrypoints:**
     - Primary runtime server: `backend/api_server.py` (mounts `app.api.api.api_router` under `/api`, plus real-time voice session HTTP endpoints, `/ws/call/{session_id}`, `/api/leads/discover`, `/api/intelligence/analyze`, `/api/fine-tuning/*`, `/api/evaluation/*`, and runs background Calendly recall worker).
     - Alternate FastAPI factory: `backend/app/main.py` (`create_app()`).
   - **Authentication & RBAC:** `backend/app/core/security.py` (PyJWT HS256/RS256/ES256 decode, `require_role`, `is_dev_mock_user_allowed`), `backend/app/api/routes/auth.py`, `backend/app/services/auth_service.py` (bcrypt password hashing + in-memory lockout map).
   - **Business Domain Routers (`backend/app/api/routes/`):**
     - `auth.py`, `admin.py`, `activity.py`, `notifications.py`, `businesses.py`, `leads.py`, `intelligence.py`, `calls.py`, `campaigns.py`, `analytics.py`, `discovery.py`, `segments.py`, `crm.py`, `telephony.py`, `calendly.py`, `caller_safety.py`, `health.py`.
   - **Telephony & Audio Pipeline:**
     - Twilio PSTN integration (`backend/app/services/twilio_service.py`, `telephony_service.py`, `telephony_audio.py`, `call_lifecycle.py`).
     - In-memory call brains (`_CALL_BRAINS` in `telephony.py`) and browser voice sessions (`active_sessions`, `active_connections` in `api_server.py`), plus `PipelineOrchestrator` (`backend/pipeline/orchestrator.py`).
   - **Caller Safety & AI Guardrails:**
     - `backend/ai/safety/` (`lexicon.py`, `profanity_detector.py`, `context_classifier.py`, `speaker_attribution.py`)
     - `backend/app/services/safety/` (`policy_service.py`, `blocklist_service.py`, `ai_guardrail_service.py`, `telephony_hook.py`)
     - `backend/app/api/routes/caller_safety.py`
   - **AI & Fine-Tuning Engine (`backend/ai/`):**
     - `brain.py` (`AIBrain`, `ParamEngine`), `prompts.py`, `memory.py`, `core/factory.py`, `core/providers/{groq,claude,sarvam,ollama,local,mock}.py`, `ai/services/*`, `ai/fine_tuning/*`, `evaluation/*`.

3. **Data & Persistence Layer (`backend/app/db/`)**:
   - **Database Engine:** PostgreSQL 15+ in production (`psycopg2-binary`), with automatic fallback to local SQLite (`backend/sales_platform.db`) in `backend/app/db/database.py` when Postgres is unreachable.
   - **ORM Models (`backend/app/db/models/`):** `Profile`, `Business`, `Lead`, `LeadIntelligence`, `Call`, `CallWebhookEvent`, `Campaign`, `CampaignLead`, `CRMIntegration`, `ActivityLog`, `Notification`, `ComplianceReview`, `CalendlyTracking`, `Segment`, `CallerSafetySetting`, `CallerViolation`, `CallerSafetyStrike`, `CallerBlocklist`, `CallerSafetyEvent`.
   - **Migrations:** Alembic (`backend/alembic/versions/20261208_0001_caller_safety_tables.py`), `init_db()` (`Base.metadata.create_all` + additive `ALTER TABLE`), and `backend/run_migrations.py`.

4. **CI/CD & Container Infrastructure:**
   - `.github/workflows/ci-cd.yml` (frontend lint/build, backend pytest + Postgres Alembic migration check, env-file hygiene check, Render/Vercel deploy hooks).
   - `Dockerfile.frontend` (multi-stage Node 20 -> Nginx 1.27), `backend/Dockerfile` (`python:3.10-slim`), `docker-compose.yml`, `render.yaml`, `vercel.json`.

---

## 2. Observed Security Controls Already Present

- Passwords are hashed using native `bcrypt` (`backend/app/services/auth_service.py:25-40`).
- `CorrelationIdMiddleware` sanitizes `X-Request-ID` with `SAFE_ID_REGEX` (`backend/app/core/middleware.py:12-26`), preventing header-based log injection.
- Core workspace resources (`businesses`, `leads`, `calls`, `campaigns`, `segments`, `analytics`, `caller_safety`) enforce `Business.owner_id == current_user.id` in most service queries.
- `CallerSafetyPolicyService` and `CallerBlocklistService` enforce E.164 normalization, admin-only permanent blocking/revocation, quote/negation/reported-speech false-positive safeguards, and PostgreSQL `SELECT ... FOR UPDATE` on `CallerSafetySetting` (`policy_service.py:486-491`).
- `ContextClassifierService` includes PII redaction (`redact_pii`) and `<untrusted_transcript>` prompt isolation when optional LLM classification is enabled (`context_classifier.py:84-90, 595-609`).
- `WebsiteDiscoveryService._is_safe_target_url` performs pre-request IPv4/IPv6 private/loopback/link-local filtering (`website_discovery.py:105-124`).
- Frontend codebase has zero instances of `dangerouslySetInnerHTML`, `innerHTML`, or `eval(`.
