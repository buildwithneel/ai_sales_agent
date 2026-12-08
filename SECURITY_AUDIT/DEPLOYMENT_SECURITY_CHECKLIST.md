# Deployment Security Checklist — Vidur AI Sales OS

Use this checklist before promoting any build to **staging** or **production**.

## 1. Environment & Secrets (Fail-Closed Startup Checks)
- [ ] Set `ENVIRONMENT=production` (or `staging`).
- [ ] Set `SECRET_KEY` to a cryptographically random value of at least **32 bytes / 64 hex chars** (`python -c "import secrets; print(secrets.token_hex(32))"`).
- [ ] Keep `DISABLE_DEV_MOCK_USER=true` (never disable in strict environments; mock auth is also blocked in code for `production`/`staging`).
- [ ] Configure `PREVIOUS_SECRET_KEY` only during planned key rotation windows, then remove once prior tokens expire.
- [ ] Configure `CORS_ORIGINS` strictly to your exact frontend HTTPS origin(s); verify `*` is absent.
- [ ] Configure `TRUSTED_PROXY_HOSTS` to the exact reverse proxy CIDR/IPs (never `*` in internet-facing deployments).
- [ ] Ensure `.env`, `*.pem`, `*.key`, and SQLite dev databases are excluded from version control and container images.

## 2. Database & Migrations
- [ ] Point `DATABASE_URL` and `ALEMBIC_DATABASE_URL` to managed PostgreSQL with TLS (`sslmode=require`) and row-level transactional locking support.
- [ ] Run `cd backend && python -m alembic upgrade head` and verify head is `20261208_0002` (or newer).
- [ ] Ensure PostgreSQL database role used by the API has schema DML permissions without superuser privileges.

## 3. Telephony & Webhooks
- [ ] Set `TWILIO_AUTH_TOKEN` and `REQUIRE_TWILIO_SIGNATURE=true` (enforced automatically in `production`/`staging`).
- [ ] Set `TWILIO_WEBHOOK_BASE_URL` to the canonical HTTPS backend domain (e.g. `https://api.example.com`) so signature verification uses canonical URLs cleanly behind reverse proxies.
- [ ] Set `CALENDLY_WEBHOOK_SECRET` and `CALL_WEBHOOK_SECRET` to random HMAC secrets.
- [ ] Verify `/docs`, `/redoc`, and `/openapi.json` return `404` when `ENVIRONMENT=production`.

## 4. AI, Telephony Media & SSRF Controls
- [ ] Keep `ALLOW_REMOTE_MODEL_CODE=false` unless loading a specific audited Hugging Face revision via `PARAM_MODEL_REVISION`.
- [ ] Configure `REDIS_URL` when running multiple API workers so session coordination (`RedisSessionCoordinator`) is shared across instances.
- [ ] Restrict outbound egress where practical via cloud firewall rules, in addition to application-level `backend/app/core/ssrf.py` protection.

## 5. Frontend & CI/CD
- [ ] Set `VITE_API_URL` (and `VITE_WS_URL` if split) to `https://` / `wss://` production backend endpoints.
- [ ] Deploy behind HTTPS HSTS termination (`Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`).
- [ ] Monitor CI security jobs (`bandit`, `pip-audit`, `npm audit`) and schedule dependency updates for upstream frontend packages (`xlsx`, `react-router-dom`, `dompurify`).
