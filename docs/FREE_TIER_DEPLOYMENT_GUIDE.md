# Free-Tier Deployment Guide: Neon / Supabase + Render + Vercel

This guide deploys **Vidur AI Sales Agent** on 100% free tiers:
1. **Database:** **Neon** (recommended) or **Supabase** (Free PostgreSQL)
2. **Backend API + WebSockets:** **Render** (Free Web Service)
3. **Frontend:** **Vercel** (Free Hobby Plan)

---

## Architecture & Project Readiness Changes

The repository includes the following deployment fixes so all three platforms work together seamlessly:
- `render.yaml`: Switched from paid `starter` + paid Render Postgres to `plan: free` web service using external `DATABASE_URL` (Neon/Supabase), lean `requirements-render.txt`, and `init_db()` + `alembic upgrade head` startup.
- `backend/requirements-render.txt`: Excludes multi-GB local GPU/hardware packages (`torch`, `torchaudio`, `faster-whisper`, `ollama`, `sounddevice`) so Render Free Tier (`512 MB` RAM) installs cleanly using cloud AI APIs (`GROQ_API_KEY`, `SARVAM_API_KEY`, `TWILIO_*`).
- `backend/app/core/config.py` & `backend/app/db/database.py`:
  - Automatically strips accidental quotes/whitespace and appends `?sslmode=require` on hosted Neon/Supabase/Render Postgres URLs.
  - Adds a 15-second Postgres `connect_timeout` so Neon's auto-suspend cold-wake does not drop initial startup.
  - Supports `https://*.vercel.app` cleanly alongside exact domain entries in `CORS_ORIGINS` without requiring wildcard `*`.
- `src/utils/apiUrl.ts`: Normalizes `VITE_API_URL` trailing slashes cleanly across all services and pages.

---

## Step 1 — Set Up Free PostgreSQL (Choose Neon OR Supabase)

### Option A: Neon (Recommended — simplest IPv4 + Serverless Free Tier)
1. Go to https://neon.tech and create a free account & project (`vidur-sales`).
2. In **Dashboard → Connection Details**, copy the **Connection string** (Pooled or Direct; both work over IPv4):
   ```text
   postgresql://neondb_owner:YOUR_PASSWORD@ep-xxxx.us-east-2.aws.neon.tech/neondb?sslmode=require
   ```
3. Save this URL — this becomes `DATABASE_URL` in Render.

### Option B: Supabase (Free PostgreSQL)
1. Go to https://supabase.com and create a free project.
2. Go to **Project Settings → Database → Connect** (top bar) → select **Session pooler** (Port **`5432`**):
   ```text
   postgresql://postgres.YOUR_PROJECT_REF:YOUR_DB_PASSWORD@aws-0-REGION.pooler.supabase.com:5432/postgres?sslmode=require
   ```
   > **Important:** Render Free Tier uses IPv4 outbound networking, whereas Supabase *Direct connection* is IPv6-only unless you purchase the IPv4 add-on. Always use the **Session pooler (`pooler.supabase.com:5432`)** URI on Render.

---

## Step 2 — Deploy Backend API on Render (Free Web Service)

### Option 1: One-Click Blueprint (`render.yaml`)
1. Push your latest `frontend` branch to GitHub.
2. In https://dashboard.render.com → **New + → Blueprint**, connect `buildwithneel/ai_sales_agent` and select branch **`frontend`**.
3. Render automatically reads `render.yaml` (`plan: free`, `rootDir: backend`, `requirements-render.txt`). Fill in the prompted `sync: false` secrets (at minimum `DATABASE_URL` and `GROQ_API_KEY`).

### Option 2: Manual Web Service Setup
In Render Dashboard → **New + → Web Service** (select your GitHub repo & branch `frontend`):
- **Root Directory:** `backend`
- **Runtime:** `Python 3`
- **Build Command:**
  ```bash
  pip install --upgrade pip && pip install -r requirements-render.txt
  ```
- **Start Command:**
  ```bash
  python -c "from app.db.database import init_db; init_db()" && python -m alembic upgrade head && python api_server.py
  ```
- **Health Check Path:** `/health`
- **Instance Type:** `Free`

#### Required Render Environment Variables
| Variable | Value / Example | Notes |
|---|---|---|
| `ENVIRONMENT` | `production` | Enables strict security checks & hides `/docs` |
| `DISABLE_DEV_MOCK_USER` | `true` | Required in production |
| `PYTHON_VERSION` | `3.10.12` | Matches tested runtime |
| `DATABASE_URL` | Neon or Supabase Session Pooler URI | Must end cleanly (`?sslmode=require` auto-added if omitted) |
| `SECRET_KEY` | Random 64-char hex (`openssl rand -hex 32`) | Required `>= 32` chars (`Render Blueprint` auto-generates it) |
| `CORS_ORIGINS` | `https://your-app.vercel.app,https://*.vercel.app` | Update once Vercel URL is created (supports exact URL + Vercel previews) |
| `TRUSTED_PROXY_HOSTS` | `*` | Allows `X-Forwarded-Proto: https` behind Render proxy |
| `AI_PROVIDER` / `LLM_PROVIDER` | `groq` | Cloud LLM |
| `STT_PROVIDER` / `TTS_PROVIDER` | `groq` | Cloud Whisper STT / TTS (`SARVAM_API_KEY` optional for Indic TTS) |
| `GROQ_API_KEY` | `gsk_...` | Required for live AI chat/pitch/discovery intelligence |

*(Optional integrations on Render: `CLAUDE_API_KEY`, `SARVAM_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `SMTP_HOST`/`SMTP_PORT`/`SMTP_USER`/`SMTP_PASS`, `HUBSPOT_CLIENT_ID`/`HUBSPOT_CLIENT_SECRET`/`HUBSPOT_REDIRECT_URI`.)*

Once Render shows **Live**, copy your backend URL, e.g.:
`https://vidur-api.onrender.com`  
Verify `https://vidur-api.onrender.com/health` returns JSON `200 OK`.

---

## Step 3 — Deploy Frontend on Vercel (Free Hobby Plan)

1. Go to https://vercel.com/new and import `buildwithneel/ai_sales_agent` (branch **`frontend`**).
2. Keep defaults (auto-detected from `vercel.json`):
   - **Root Directory:** `.` (repo root)
   - **Framework Preset:** `Vite`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Open **Environment Variables** and add:
   - `VITE_API_URL` = `https://vidur-api.onrender.com` *(no trailing slash needed; normalized automatically)*
   - `VITE_WS_URL` = `wss://vidur-api.onrender.com`
4. Click **Deploy**.
   > Note: Because Vite bakes `VITE_*` variables at build time, anytime you edit `VITE_API_URL` or `VITE_WS_URL` in Vercel you must trigger a **Redeploy**.

---

## Step 4 — Connect Vercel & Render + First Account Setup

1. Copy your deployed Vercel domain (e.g. `https://vidur-sales-os.vercel.app`).
2. In Render → **Environment** → set `CORS_ORIGINS` to:
   ```text
   https://vidur-sales-os.vercel.app,https://*.vercel.app
   ```
   (Render will redeploy in ~30 seconds with the new CORS header.)
3. Open your Vercel URL:
   - Click **Register Your Business** or `/register` to create your first account (production sets `DISABLE_DEV_MOCK_USER=true`, so seeded dev credentials are disabled by design).
   - To promote a registered user to `admin`, run once against your Neon SQL Editor or Supabase SQL Editor:
     ```sql
     UPDATE profiles SET role = 'admin' WHERE email = 'your-email@company.com';
     ```

---

## Free-Tier Limitations & Tips
- **Render Cold Start:** Render's free web service spins down after **15 minutes** of zero HTTP traffic; the first request after sleep takes **30–50 seconds** to wake up (optional: ping `https://<your-render>.onrender.com/health` every 14 minutes with a free monitor like UptimeRobot if you want lower wake latency, though free Render gives 750 instance-hours/month).
- **Ephemeral Filesystem:** Render free instances have no persistent disk. Keep data in Neon/Supabase Postgres rather than local SQLite or files.
- **512 MB RAM Ceiling:** Keep `requirements-render.txt` free of `torch` / local Whisper models (`STT_PROVIDER=groq`, `LLM_PROVIDER=groq`).
