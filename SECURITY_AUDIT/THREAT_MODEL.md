# Threat Model — Vidur AI Sales OS

## 1. System Scope & Assets
| Asset Category | Examples | Confidentiality | Integrity | Availability |
|---|---|---|---|---|
| **Authentication & Credentials** | `SECRET_KEY`, `PREVIOUS_SECRET_KEY`, bcrypt hashes, `RefreshSession`, `RevokedToken`, Twilio/Groq/Anthropic/Sarvam/SMTP/Calendly keys | Critical | Critical | High |
| **Multi-Tenant CRM Data** | `Business`, `Lead`, `LeadIntelligence`, `Call` transcripts, `Campaign`, `CalendlyTracking`, CSV imports/exports | High | High | High |
| **PSTN & Media Channels** | Twilio Voice/Gather/Status/AMD webhooks, `/twilio/stream/{call_id}`, `/ws/call/{session_id}` | High | Critical | High |
| **Caller Safety Enforcement** | `CallerViolation`, `CallerSafetyStrike`, `CallerBlocklist`, `ActivityLog` (WORM audit trail) | High | Critical | High |
| **AI & ML Infrastructure** | `AIBrain` system prompts, `ParamEngine`, `EvaluationRunner`, LoRA adapters on disk | High | High | Medium |

## 2. Trust Boundaries
1. **Browser SPA <-> FastAPI Backend:** Untrusted client input; crosses TLS + CORS + `BodySizeLimitMiddleware` + JWT Bearer validation + server-side `Profile` role & workspace ownership checks.
2. **Twilio Carrier <-> Telephony Webhooks & Media Streams:** External HTTP form webhooks and WebSocket streams; crosses `X-Twilio-Signature` HMAC validation (and canonical `TWILIO_WEBHOOK_BASE_URL` when proxied), `CallWebhookEvent` replay deduplication, call lifecycle state machine, and HMAC-signed WS stream tokens.
3. **LLM / AI Engine <-> Internal Services:** Untrusted prospect transcripts & third-party company websites feed into prompts; crosses `<untrusted_business_context>` / `<untrusted_prospect_turn>` delimiter isolation, `authorize_tool_action` allowlists, and `AIOutputGuardrailService`.
4. **Crawler / Discovery <-> External Websites:** Outbound HTTP requests risk SSRF; crosses `backend/app/core/ssrf.py` (`validate_public_url` + `safe_http_get` with redirect-hop validation and streaming byte cap).
5. **Admins <-> Privileged Endpoints:** Protected by DB-verified `require_role("admin")`, password change session invalidation, `ActivityLog` persistence (`ondelete="SET NULL"`), and `validate_safe_adapter_path`.

## 3. STRIDE Analysis & Mitigations
- **Spoofing:** Prevented via HS256-restricted JWT verification (`iss`, `aud`, `exp`, `iat`, `typ`, `sub`, `ver`), revoked-token checking, constant-time login password hashing, `X-Twilio-Signature`, `X-Call-Webhook-Signature`, `Calendly-Webhook-Signature`, and WebSocket JWT/HMAC handshake auth.
- **Tampering:** Prevented via DB-authoritative role checks (ignoring tampered JWT role claims), `validate_call_transition` state machine, CSV/XLSX formula neutralization, HTML escaping in pitch emails, CRLF header stripping, and `ondelete="SET NULL"` audit preservation.
- **Repudiation:** Mitigated via persistent `ActivityLog`, `CallWebhookEvent`, `RefreshSession` reuse detection, and `CallerSafetyEvent`.
- **Information Disclosure:** Mitigated via strict `Business.owner_id == current_user.id` scoping across leads, calls, discovery, CRM sync, Calendly trackings, and in-memory voice sessions; disabling `/docs`/`/redoc` and dev mock users in strict environments; `sessionStorage`-only frontend tokens/transcripts; PII/phone redaction in telephony logs; removal of hardcoded developer phone/email literals.
- **Denial of Service:** Mitigated via DB-backed `LoginThrottle`, `BodySizeLimitMiddleware` (12 MB), 5 MB CSV chunk cap, WebSocket idle timeouts & 64 KB frame limits, `_ACTIVE_TWILIO_STREAMS` concurrency cap (64), `TTLScaledStore` TTL/capacity bounds for brains and active sessions, SSRF byte caps, and `Orchestrator` `TimeoutError` resilience.
- **Elevation of Privilege:** Mitigated via locking self-registration to `sales_rep`, locking `PUT /api/auth/subscription`, `/api/admin/*`, `/api/fine-tuning/*`, and `/api/evaluation/run` to server-verified `admin`, disallowing `role` escalation in admin inputs outside `{"sales_rep", "admin"}`, and disabling `trust_remote_code=True` unless `ALLOW_REMOTE_MODEL_CODE=true`.
