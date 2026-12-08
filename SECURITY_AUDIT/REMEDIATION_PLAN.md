# Security Remediation Plan — Vidur AI Sales OS

This plan sequences remediation across Stages B through K without breaking existing product features, multilingual support (`en`, `hi`, `hinglish`, `gu`, `mr`), or caller safety guarantees.

---

## Stage B — Safe Local Vulnerability Reproduction
Before applying fixes, build deterministic local reproduction checks (using FastAPI `TestClient` and isolated test DBs, never touching production) to confirm:
- F-01: Unauthenticated calls to `/api/sessions`, `/api/call/start`, `/ws/call/{id}`, `/api/fine-tuning/train`.
- F-02: `POST /api/auth/change-password` succeeding without `old_password`.
- F-03: `seed_users` creating default admin accounts in `ENVIRONMENT=production`.
- F-04/F-05: Predictable default secret / mock-user fallback / missing `iss`/`aud` / `token_version` non-revocation.
- F-06/F-13/F-14: Unsigned Twilio status/AMD callbacks, fail-open signature bypass, unauthenticated `/twilio/stream/{call_id}`, and terminal-call reopening.
- F-07/F-08/F-09: Cross-tenant IDOR on `/api/discovery/leads`, `/api/crm/sync/*`, `/api/calendly/*`.
- F-11: SSRF via `WebsiteDiscoveryService` redirect and `CompanyWebsiteCrawlerAdapter.crawl_url`.
- F-15/F-16: `verify_speaker_attribution` returning `0.95` on `None` confidence and `_CALL_BRAINS["default"]` cross-call leakage.

---

## Stage C & D — Critical Security Fixes (Phases 1 & 2)
1. **Phase 1 (JWT, Auth & Sessions):**
   - Harden `backend/app/core/config.py`: enforce production startup secret validation (reject weak/default `SECRET_KEY`), default `DISABLE_DEV_MOCK_USER=True`, remove `"*"` from default `CORS_ORIGINS`.
   - Harden `backend/app/db/models/profile.py` & Alembic migration: add `token_version` (integer, default `1`), `is_active` (boolean, default `True`), `password_changed_at`, and a `login_attempts` / `revoked_tokens` DB model (so lockout and token revocation survive multi-worker setups and restarts).
   - Harden `backend/app/core/security.py`: restrict JWT decode algorithms cleanly (`HS256` with `SECRET_KEY`, or asymmetric key only if explicitly configured with public key), validate `iss`, `aud`, `exp`, `sub`, `typ="access"`, look up `Profile` in DB to enforce authoritative `role`, `is_active`, and `token_version`, and add `create_refresh_token` / revocation helpers without breaking existing `create_access_token` / `TokenResponse` API compatibility.
   - Harden `backend/app/api/routes/auth.py` & `auth_service.py`: require `old_password` verification on `/change-password` (when not forced), increment `token_version` on password change, add `/api/auth/logout` and `/api/auth/refresh`, protect `/api/auth/subscription` against unauthorized self-upgrade, replace in-memory lockout with DB-backed per-IP + per-email throttling + constant-time auth check, and guard `backend/seed_users.py` against running in production.
2. **Phase 2 (Twilio, WebSockets & Callbacks):**
   - Lock down `backend/app/services/twilio_service.py`: fail closed (`False`) when Twilio auth token/signature is missing in `production`/`staging`, use canonical `TWILIO_WEBHOOK_BASE_URL` or trusted proxy URL, stop writing raw `Host` headers to `logs/tunnel_url.txt`.
   - Enforce `X-Twilio-Signature` on **all** Twilio callbacks (`/twilio/voice`, `/twilio/gather`, `/twilio/status-callback`, `/twilio/amd-callback`, `/twilio/stream/{call_id}`).
   - Enforce `CallWebhookEvent` idempotency and `validate_call_transition` across `telephony.py` and `telephony_service.py` with DB row locking (`with_for_update` on Postgres) and `IntegrityError` handling in `call_service.py`.
   - Lock down `/api/calls/{call_id}/webhook` and `/api/calendly/webhook` with signature verification (fail closed in production).
   - Authenticate `WS /ws/call/{session_id}` (JWT/signed token + owner check) and `WS /api/telephony/twilio/stream/{call_id}` (Twilio signature / signed stream token + DB call binding + single active stream lock + payload/idle limits + `finally` cleanup).

---

## Stage E — Authorization, IDOR, Multi-Tenancy, SSRF & API Hardening (Phases 3 & 9)
1. **Centralized Ownership & RBAC Helpers (`backend/app/core/authorization.py`):**
   - `verify_business_ownership`, `verify_lead_ownership`, `verify_call_ownership`, `verify_tracking_ownership`.
2. **Endpoint Remediation:**
   - Authenticate all `api_server.py` routes (`/api/call/*`, `/api/sessions`, `/api/leads/discover`, `/api/intelligence/analyze`) with workspace ownership checks, and gate `/api/fine-tuning/*`, `/api/evaluation/run`, and `/api/config` diagnostics to `admin`.
   - Fix `discovery.py` + `discovery_service.py` (require auth, strictly scope to `owner_id`, remove synthetic admin creation).
   - Fix `crm.py` + `crm_service.py` (enforce `owner_id` on `sync_lead_to_crm` and `sync_call_outcome_to_crm`, add OAuth `state` + `redirect_uri` allowlist, remove hardcoded OAuth secret default).
   - Fix `calendly.py` + `calendly_service.py` (scope `trackings`, `simulate-booking`, and `dispatch-sms` to `current_user.id`; validate `calendly_url` scheme/host before redirect).
   - Fix `admin.py` & `profile.py` (strict role enum validation, admin audit logging, session revocation on role/password/delete, preserve `ActivityLog` on user deletion, fix `simulate_fraud_spike`).
   - Fix `leads.py` + `lead_service.py` (stream-check upload size, fail closed on unowned `business_id` in import, CSV formula neutralization on export).
   - Fix `email_service.py` (HTML-escape templates + prevent email header CRLF injection).
3. **SSRF & API Middleware:**
   - Create `backend/app/core/ssrf.py` (scheme/host/IPv4/IPv6 checks, no unsafe redirects, DNS rebinding protection, bounded read) and wire into `website_discovery.py` and `website_crawler_adapter.py`.
   - Add `SecurityHeadersMiddleware`, request body size limit, rate limiting, PII log masking, and production `/docs` toggle.

---

## Stage F — Caller Safety Hardening (Phase 4)
1. Fix `speaker_attribution.py`: do not fabricate `0.95` / `0.92` on missing `speaker_confidence` / `stt_confidence`; require explicit deterministic channel flag or explicit confidence score; route ambiguous/unverified severe incidents to `admin_review` without auto-striking.
2. Strengthen `policy_service.py` & `blocklist_service.py`: atomic DB transaction locking / unique constraints for distributed strike consistency, preserve original + normalized transcripts, language + STT + speaker confidences, and audit trail.
3. Add adversarial multilingual evaluation tests (English, Hindi, Hinglish, Gujarati) covering sarcasm, quotes, educational discussion, background speech, code-switching, and ambiguous speaker attribution.

---

## Stage G — AI Security & Session/Memory Management (Phases 5 & 6)
1. Prompt injection & tool permission hardening (`brain.py`, `prompts.py`, `ai/core/tool_policy.py`):
   - Replace `.format()` with delimiter-isolated untrusted context blocks, add explicit tool permission & argument validation gate independent of LLM decisions, gate `trust_remote_code` behind explicit opt-in + pinned revision, add provider circuit breaker / bounded retries / output safety checks.
2. Session & memory lifecycle (`telephony.py`, `api_server.py`, `backend/app/core/session_store.py`):
   - Eliminate `_CALL_BRAINS["default"]`, replace unbounded dicts with TTL-bounded, lock-protected session manager (`CallSessionStore`, optional Redis backend when `REDIS_URL` is configured) with automatic cleanup on call end and periodic sweep.

---

## Stage H & I — Frontend, Database, DevSecOps & Performance (Phases 7, 8, 10, 11)
1. **Frontend (`src/`):** Validate `?redirect=` in `Login.tsx`, re-validate `/api/auth/me` on `AuthProvider` mount and on 401 responses, remove `localStorage.getItem('token')`, avoid storing sensitive call transcripts in `localStorage`, neutralize CSV/XLSX formula prefixes in `exportLeads.ts`.
2. **Database:** Add missing unique/FK/index constraints via Alembic migration (`0002_security_hardening.py`), preserve `ActivityLog` on user deletion, add `DATABASE_SECURITY.md` / backup & retention documentation.
3. **DevSecOps:** Harden `backend/Dockerfile` (non-root user, `HEALTHCHECK`), update `.github/workflows/ci-cd.yml` (least-privilege `permissions:`, pinned Actions, `pip-audit`, `bandit`, `npm audit`, secret/SAST checks).

---

## Stage J & K — Comprehensive Regression Suite & Final Reporting (Phases 12 & 13)
Run full backend + security + frontend + migration + Docker + scanner checks and author the complete `SECURITY_AUDIT/*` report suite (`FINAL_SECURITY_REPORT.md`, `VULNERABILITY_REGISTER.md`, `REMEDIATION_CHANGELOG.md`, `TEST_RESULTS.md`, `PRODUCTION_READINESS.md`, `DEPLOYMENT_SECURITY_CHECKLIST.md`, `THREAT_MODEL.md`, `KNOWN_LIMITATIONS.md`).
