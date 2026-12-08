# Attack Surface Inventory — Vidur AI Sales OS

## 1. HTTP REST Endpoints (Authentication & Exposure Matrix)

### 1.1 Public / Unauthenticated Endpoints (`backend/api_server.py` & `backend/app/api/routes/`)
| Surface | Method & Path | Handler (`File:Line`) | Current Auth / Verification | Exposure Risk |
|---|---|---|---|---|
| Health | `GET /`, `GET /health` | `api_server.py:210, 219` | None | Intended public healthcheck |
| Runtime Config | `GET /api/config` | `api_server.py:1046` | **None** | Exposes active provider/model config & key presence |
| Auth | `POST /api/auth/register`, `POST /api/auth/login` | `auth.py:81, 125` | Public + in-memory email lockout | Account enumeration, brute-force across workers |
| Discovery (API) | `POST /api/discovery/scan`, `GET /api/discovery/leads` | `discovery.py:11, 26` | **None** | Cross-tenant lead dump; mutates first tenant DB / creates synthetic admin |
| Discovery (Web) | `POST/GET /api/leads/discover`, `/api/discover-leads` | `api_server.py:230-256` | **None** | Triggers outbound scraping/search (SSRF & cost abuse) |
| Voice Session Control | `POST /api/call/generate-pitch`, `POST /api/call/send-pitch-email`, `GET /api/call/email-status`, `POST /api/call/start`, `POST /api/call/{id}/launch`, `GET /api/call/{id}/status`, `POST /api/call/{id}/end`, `POST /api/call/{id}/language`, `DELETE /api/call/{id}`, `GET /api/sessions` | `api_server.py:259-1044` | **None** (best-effort header only on `/start`) | Unauthenticated call launch, email spam, session termination, PII/transcript disclosure |
| Intelligence / ML | `POST /api/intelligence/analyze`, `GET /api/fine-tuning/adapters`, `POST /api/fine-tuning/train`, `POST /api/evaluation/run` | `api_server.py:1150-1356` | **None** | Paid Groq API abuse, arbitrary local `adapterPath` loading |
| CRM OAuth URL | `GET /api/crm/oauth/authorize` | `crm.py:36` | **None** | Open `redirect_uri` + missing CSRF `state` |
| Call Webhook | `POST /api/calls/{call_id}/webhook` | `calls.py:214` | **None** | Arbitrary call lifecycle & transcript manipulation |
| Telephony Audio | `GET/HEAD /api/telephony/audio/{audio_id}.wav` | `telephony.py:160` | **None** | Unauthenticated TTS audio enumeration/access |
| Telephony Language | `POST /api/telephony/calls/{call_id}/language` | `telephony.py:224` | **None** | Unauthenticated mutation of active DB `Call` language |
| Twilio Voice & Gather | `POST/GET /api/telephony/twilio/voice`, `/gather` | `telephony.py:327, 482` | Conditional `X-Twilio-Signature` (skipped if unconfigured, even in prod) | Fail-open signature bypass + `Host` header poisoning of `logs/tunnel_url.txt` |
| Twilio Status & AMD | `POST /api/telephony/twilio/status-callback`, `/amd-callback`, `/amd-detect` | `telephony.py:886, 954, 998` | **None** | Forged call completion/AMD/retry/post-call analysis |
| Calendly Redirect & Webhook | `GET /api/calendly/b/{tracking_id}`, `POST /api/calendly/webhook` | `calendly.py:42, 61` | **None** | Unauthenticated booking state spoofing (`invitee.created`) |
| OpenAPI Docs | `GET /docs`, `GET /redoc`, `GET /openapi.json` | `main.py:30`, FastAPI default in `api_server.py` | **None** | Enabled unconditionally in production |

### 1.2 Authenticated Endpoints with Broken Authorization / Multi-Tenancy Gaps
| Surface | Handler (`File:Line`) | Vulnerability |
|---|---|---|
| `POST /api/auth/change-password` | `auth.py:209` | Skips `verify_password` when `old_password` is omitted/empty |
| `PUT /api/auth/subscription` | `auth.py:256` | Any user can self-upgrade to `Enterprise` without payment/admin |
| `POST /api/crm/sync/lead`, `/sync/lead/{id}` | `crm.py:153, 173` -> `crm_service.py:339` | `select(Lead).where(Lead.id == lead_id)` ignores `owner_id` (cross-tenant IDOR) |
| `POST /api/crm/sync/call`, `/sync/call/{id}` | `crm.py:192, 212` -> `crm_service.py:406` | `select(Call).where(Call.id == call_id)` ignores `owner_id` & mutates `lead.status` |
| `GET /api/calendly/trackings` | `calendly.py:145` | Ignores `current_user`; dumps all tenants' Calendly trackings & PII |
| `POST /api/calendly/trackings/{id}/simulate-booking` | `calendly.py:200` | Ignores `current_user`; modifies any tenant's booking status |
| `POST /api/calendly/dispatch-sms` | `calendly.py:267` | Ignores `current_user`; sends SMS to any tenant's `lead_id` |
| `POST /api/leads/import` | `leads.py:43` -> `lead_service.py:268` | Reads entire upload into RAM; silently falls back to another owned business on bad `business_id` |
| `GET /api/leads/export/csv` | `leads.py:202` | CSV formula injection (`=`, `+`, `-`, `@`) in exported cells |
| `POST /api/admin/users`, `PUT /api/admin/users/{id}`, `DELETE /api/admin/users/{id}` | `admin.py:100, 136, 177` | No role allowlist, no session revocation, no audit logs; cascade delete wipes `ActivityLog` |

---

## 2. WebSocket Attack Surface

| Endpoint | Handler (`File:Line`) | Current Controls | Gaps |
|---|---|---|---|
| `WS /ws/call/{session_id}` | `api_server.py:1077` | None | No auth, no origin check, leaks transcript history on connect, allows unauthenticated `hangup`/`set_language`, no idle timeout/payload cap, connection leak |
| `WS /api/telephony/twilio/stream/{call_id}` | `telephony.py:845` | None | No `X-Twilio-Signature`/token auth, no `CallSid`/`StreamSid` validation against DB, allows duplicate streams, no payload/idle/concurrency caps |

---

## 3. Outbound Network & SSRF Surface
- `CompanyWebsiteCrawlerAdapter.crawl_url` (`backend/app/services/discovery_adapters/website_crawler_adapter.py:83-94`): raw `urllib.request.urlopen` with zero scheme/IP validation.
- `WebsiteDiscoveryService.fetch_website_content` (`backend/ai/services/website_discovery.py:105-145`): vulnerable to HTTP redirect SSRF, DNS rebinding, and unbounded response reads.

---

## 4. AI / LLM & Model Loading Surface
- `ParamEngine.load` (`backend/ai/brain.py:58-63`): `trust_remote_code=True` without pinned commit `revision`.
- `AIBrain._get_system_prompt` (`backend/ai/brain.py:187-203`): unescaped `.format(...)` interpolation of business/campaign/lead text into system prompts.
- `EmailService.generate_html_body` (`backend/app/services/email_service.py:221-299`): unescaped HTML interpolation of `subject`, `body_text`, `pitch_snippet`.

---

## 5. Browser / Frontend Attack Surface
- `Login.tsx:28, 38`: unvalidated `?redirect=` parameter passed to `navigate(redirectTarget)`.
- `exportLeads.ts:77-117`: unescaped CSV/XLSX formula export.
- `AICalling.tsx`, `dataBackboneService.ts`, `mockCallResults.ts`: PII/transcripts stored in `localStorage`; `callService.ts:15` checks `localStorage.getItem('token')`.
- `AuthContext.tsx`: does not re-verify `/api/auth/me` or token expiry on mount.
