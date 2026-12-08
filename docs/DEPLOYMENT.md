# Vidur AI Sales OS — Deployment Guide

This guide covers deploying **Vidur AI Sales OS** (Vite + React frontend, FastAPI + WebSocket backend, and PostgreSQL database) to production using the configurations already present in the repository.

---

## 1. Architecture Overview

| Component | Stack | Entry / Config | Default Port |
| :--- | :--- | :--- | :--- |
| **Frontend UI** | React 18, TypeScript, Vite | `package.json`, `vercel.json` | `3000` (dev) / Static `dist/` (prod) |
| **Backend API & Voice Engine** | Python 3.10, FastAPI, Uvicorn | `backend/api_server.py`, `render.yaml` | `8000` (or `$PORT`) |
| **Database** | PostgreSQL 15+ (SQLite fallback in local dev) | `backend/app/db/database.py`, `backend/alembic.ini` | `5432` |
| **CI/CD** | GitHub Actions | `.github/workflows/ci-cd.yml` | — |

---

## 2. Prerequisites

### Runtime & System Libraries
- **Node.js**: `20+` (`npm ci` and `npm run build`)
- **Python**: `3.10` (`backend/requirements-api.txt`)
- **PostgreSQL**: `15+` for production (SQLite `backend/sales_platform.db` is intended for local development only and will hit write-lock contention under concurrent calls)
- **System Audio/Media Packages** (Linux/Docker backend hosts):
  ```bash
  apt-get update && apt-get install -y --no-install-recommends portaudio19-dev ffmpeg libsndfile1
  ```

### External Service Credentials (Depending on Enabled Features)
- **AI / Voice (Cloud)**: `GROQ_API_KEY` (or `GROQ_API_KEYS`), optionally `CLAUDE_API_KEY`, `SARVAM_API_KEY`
- **Telephony (Optional)**: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `TWILIO_SMS_NUMBER`, `TWILIO_WEBHOOK_BASE_URL`
- **Email Dispatch (Optional)**: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` (leave `SMTP_HOST` empty for sandbox logging mode)
- **CRM OAuth (Optional)**: `HUBSPOT_CLIENT_ID`, `HUBSPOT_CLIENT_SECRET`, `HUBSPOT_REDIRECT_URI`

---

## 3. Environment Configuration

Use `.env.example` as the template. Never commit `.env` files to Git (`.github/workflows/ci-cd.yml` enforces a security check that fails if `.env`, `.pem`, or `.key` files are tracked).

### Backend Environment Variables
| Variable | Required in Prod | Description |
| :--- | :--- | :--- |
| `ENVIRONMENT` | Yes | Set to `production`. Disables the development mock-user auth fallback (`backend/app/core/security.py`). |
| `DATABASE_URL` | Yes | PostgreSQL connection string (`postgresql://user:pass@host:5432/dbname`). Legacy `postgres://` URLs are normalized automatically. |
| `SECRET_KEY` | Yes | Random secret (32+ characters) for JWT signing. |
| `CORS_ORIGINS` | Yes | Comma-separated origins or JSON array (e.g., `https://your-app.vercel.app`). Note: `api_server.py` also allows `https://*.vercel.app` via regex. |
| `PORT` | Platform-set | Port bound by `uvicorn` in `backend/api_server.py` (defaults to `8000`). |
| `LOG_LEVEL` | Recommended | `INFO` (or `WARNING` / `ERROR`). |
| `AI_PROVIDER`, `LLM_PROVIDER` | Recommended | Set to `groq` or `claude` in cloud deployments (use `ollama` only when an Ollama server is reachable). |
| `STT_PROVIDER`, `TTS_PROVIDER` | Recommended | `groq` / `sarvam` for cloud speech processing. |
| `GROQ_API_KEY` | If using Groq | Groq Cloud API key for LLM and Whisper STT. |
| `TWILIO_WEBHOOK_BASE_URL` | If using Twilio | Public `https://` URL of the backend so Twilio TwiML callbacks reach it. |
| `REQUIRE_LIVE_EMAIL` | Optional | Set `true` to fail hard when SMTP fails instead of falling back. |

### Frontend Environment Variables (Build-Time)
Vite embeds `VITE_*` variables into the static bundle during `npm run build`:

| Variable | Example | Description |
| :--- | :--- | :--- |
| `VITE_API_URL` | `https://your-backend.example.com` | Base HTTPS URL of the FastAPI backend. |
| `VITE_WS_URL` | `wss://your-backend.example.com` | Base WSS URL for real-time call WebSockets (`/ws/call/{session_id}`). |

> [!NOTE]
> `VITE_API_URL` and `VITE_WS_URL` are baked into the Vite bundle during `npm run build`. Configure both in your hosting provider's build environment before deploying the frontend.

---

## 4. Database Initialization & Migrations

On startup, `backend/api_server.py` calls `init_db()` (`Base.metadata.create_all(...)` plus backward-compatible `ALTER TABLE` column checks) and seeds default users (`backend/seed_users.py`) and discovery leads (`backend/seed_discovery_leads.py`).

For clean, explicit PostgreSQL schema management in production:

```bash
cd backend
# Ensure alembic.ini and alembic/ are in backend/
export DATABASE_URL="postgresql://vidur_user:password@host:5432/vidur_sales"
export ALEMBIC_DATABASE_URL="$DATABASE_URL"

# 1. If starting from an empty database, create base ORM tables first (excluding caller_* tables managed by Alembic)
python -c "from app.db.database import Base, engine; import app.db.models; Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if not t.name.startswith('caller_')])"

# 2. Apply Alembic migrations (creates caller_safety_* tables)
python -m alembic upgrade head

# 3. Optional: apply column-level idempotent improvements check
python run_migrations.py
```

---

## 5. Option A: Cloud Deployment (Render Backend + Vercel Frontend)

This is the primary deployment topology configured in `render.yaml`, `vercel.json`, and `.github/workflows/ci-cd.yml`.

### Step 1: Deploy Backend & PostgreSQL on Render
1. In the Render Dashboard, create a **Blueprint** from your repository using `render.yaml` (or manually create a Web Service + PostgreSQL database):
   - **Root Directory**: `backend`
   - **Runtime**: Python `3.10.12`
   - **Build Command**: `pip install --upgrade pip && pip install -r requirements-api.txt`
   - **Start Command**: `python -m alembic upgrade head && python api_server.py`
   - **Health Check Path**: `/health`
2. Attach the managed PostgreSQL database (`vidur-postgres`) so `DATABASE_URL` is injected automatically.
3. Add the secret environment variables in Render (`SECRET_KEY`, `GROQ_API_KEY`, `SARVAM_API_KEY`, `TWILIO_*`, `SMTP_*`, `HUBSPOT_*`, `CORS_ORIGINS`, `ENVIRONMENT=production`, `AI_PROVIDER=groq`, `LLM_PROVIDER=groq`, `STT_PROVIDER=groq`, `TTS_PROVIDER=groq`).
4. Note the live backend URL (e.g., `https://vidur-sales-api.onrender.com` or your custom domain) and verify `GET /health` returns HTTP `200`.

### Step 2: Deploy Frontend on Vercel
1. Import the repository into Vercel (uses `vercel.json` automatically):
   - **Framework Preset**: Vite
   - **Build Command**: `npm run build` (`tsc && vite build`)
   - **Output Directory**: `dist`
   - SPA routing (`/(.*) -> /index.html`) and immutable `/assets/*` caching are preconfigured in `vercel.json`.
2. In **Vercel Project Settings -> Environment Variables**, set:
   - `VITE_API_URL` = `https://<your-backend-domain>`
   - `VITE_WS_URL` = `wss://<your-backend-domain>`
3. Trigger a production deployment (`vercel --prod` or push to your configured branch).
4. Update `CORS_ORIGINS` (and `HUBSPOT_REDIRECT_URI` if using HubSpot) on the backend to include your exact Vercel production URL, then redeploy/restart the backend if needed.

---

## 6. Option B: Docker / Self-Hosted VPS Deployment

### Using Docker Compose (`docker-compose.yml`)
`docker-compose.yml` provisions a full production-style stack:
- **`postgres`**: PostgreSQL 15 (`postgres:15-alpine`) with persistent volume `postgres-data` and healthcheck.
- **`backend`**: Built from `backend/Dockerfile` (`python:3.10-slim` + `portaudio19-dev`, `ffmpeg`, `libsndfile1`). Automatically runs `python -m alembic upgrade head && python api_server.py` using Cloud AI (`AI_PROVIDER=groq` / `LLM_PROVIDER=groq`).
- **`frontend`**: Multi-stage build from `Dockerfile.frontend` (`node:20-alpine` -> `nginx:1.27-alpine`) serving the static `dist/` bundle on port `80` (mapped to `3000` by default) with SPA fallback and immutable `/assets/` caching.

Set your `.env` values (especially `SECRET_KEY`, `GROQ_API_KEY`, `VITE_API_URL`, `VITE_WS_URL`, and `CORS_ORIGINS`), then build and start:
```bash
docker compose up --build -d
```

### Reverse Proxy & TLS (VPS)
Terminate HTTPS/WSS in Nginx/Caddy/Cloudflare in front of the containers and proxy `/api/*`, `/ws/*`, and `/health` to the backend with WebSocket upgrade headers (`Upgrade` and `Connection: upgrade`).

---

## 7. Automated CI/CD (GitHub Actions)

`.github/workflows/ci-cd.yml` runs automatically on pushes and pull requests to `main` and `frontend`:
1. **`frontend-ci`**: Runs `npm ci`, `npm run lint` (`tsc --noEmit`), and `npm run build`.
2. **`backend-ci`**: Spins up `postgres:15-alpine`, tests Alembic `upgrade -> downgrade -> upgrade`, verifies FastAPI routes, and runs `pytest` suites.
3. **`security-hygiene`**: Fails if any `.env`, `.pem`, or `.key` file is tracked in Git.
4. **`deploy`** *(on push to `main` or `frontend`)*: Triggers Render and Vercel deployments when the following GitHub Repository Secrets are set:
   - `RENDER_DEPLOY_HOOK_URL`
   - `VERCEL_TOKEN`
   - `VERCEL_ORG_ID`
   - `VERCEL_PROJECT_ID`

---

## 8. Post-Deployment Verification & Security Checklist

1. **Health Check**: `curl -fsS https://<your-backend-domain>/health` returns healthy status.
2. **Database**: Confirm logs show `Database initialized successfully (PostgreSQL).` (not SQLite fallback).
3. **Auth Enforcement**: Verify `ENVIRONMENT=production` is active and unauthenticated API calls return `401 Unauthorized`.
4. **Change Seeded Passwords**: `backend/api_server.py` seeds default demo/admin accounts (`backend/seed_users.py`) on startup; rotate passwords or remove test accounts in production.
5. **CORS & WebSockets**: Open the deployed frontend, log in, verify `/api/*` requests succeed without CORS errors, and test a live call session to confirm `wss://.../ws/call/{session_id}` connects.
6. **Twilio Webhooks** *(if enabled)*: Confirm `TWILIO_WEBHOOK_BASE_URL` matches your public HTTPS backend URL.
