# Vidur AI Sales Operating System — Project Overview, Implementation & Key Q&A

> **Audience:** Judges, Evaluators, Founders, Sales Leaders, Clients, and Non-Technical Stakeholders  
> **Purpose:** Combines the complete non-technical guide to **Vidur AI** with clear, presentation-ready answers to core evaluation questions: *What problem does it solve?*, *What is the creativity?*, and *What is the innovation?*

---

# Part 1: Core Evaluation Questions & Answers

## 1. What Is the Problem Solved?

Modern B2B sales teams—especially across diverse markets like India—lose massive time, leads, and revenue due to five disconnected gaps:

1. **Cold-Calling Burnout & Wasted Rep Hours:** Sales reps spend over 70% of their day dialing unanswered numbers, hitting voicemails, and repeating the same opening pitch instead of closing interested buyers.
2. **Regional Language & Accent Barriers:** Most AI voice bots only work well in Western English. Regional business owners and decision makers often switch naturally between **English, Hindi, Gujarati, and Marathi**—and drop the call when a bot refuses or fails to understand them.
3. **Generic, Unresearched Spam Calls:** Traditional dialers blast identical scripts to everyone without knowing *why* a company might actually need the product right now (such as hiring SDRs, scaling outbound teams, or posting public RFPs).
4. **Dropped Handoffs & Forgotten Follow-Ups:** When a prospect says *"Connect me to a human"* or *"Send me a meeting link,"* busy sales reps often delay sending the invite—causing warm prospects to go cold.
5. **High Cloud AI Cost & Vendor Lock-In:** Commercial enterprise voice AI tools charge steep per-minute fees and send sensitive business documents and call transcripts exclusively to closed third-party clouds.

**How Vidur AI Solves This:** Vidur automates the entire early-stage sales loop in one unified platform—discovering high-intent leads, crafting tailored pitches, placing real voice calls in **4 Indian languages with live mid-call switching**, handing off warm prospects via instant **SMS + Email Calendly invites**, and automatically re-calling unbooked leads after 24 hours.

---

## 2. What Is the Creativity?

Vidur AI goes beyond building "just another chatbot" or "just another auto-dialer" by creatively weaving human sales psychology and regional Indian business reality into software design:

- **Live Code-Switching Like a Bilingual Sales Rep:** Instead of forcing a caller to *"Press 1 for English, Press 2 for Hindi,"* Vidur listens naturally and mirrors the customer. A call can start in Hindi, switch to Gujarati when the prospect asks a pricing question, pivot to Marathi, and finish in English—without losing conversation memory or repeating introductions.
- **Zero-Drop "Human Transfer" Bridge:** Instead of leaving the prospect hanging on hold when they ask for a real person, Vidur turns a potential hang-up into an instant scheduled meeting—immediately texting and emailing a pre-filled **Calendly booking link** while still on the call, then tracking clicks and bookings automatically.
- **Signal-Driven Personalization ("Why Now?"):** Rather than reading a generic cold script, the AI checks live buying signals (like team expansion or technology triggers) and your uploaded business profile so the first 10 seconds of the call sound like a well-prepared human SDR who did their homework.
- **Zero-Cost Sandbox Mode for Training & Demos:** Teams can test calls, objections, and regional languages directly through their computer's microphone and speakers without burning paid telecom minutes, then flip to live Twilio phone calls when ready for real campaigns.
- **60/40 Revenue Command Workbench:** Instead of overwhelming reps with cluttered spreadsheets, the UI pairs a prioritized daily action feed with a live Sales Copilot that surfaces objection counters and "why ask this" coaching tips in real time.

---

## 3. What Is the Innovation?

The technical and product innovation of Vidur AI lies in **how it achieves sub-second multilingual voice intelligence at practical cost**, rather than relying on a single expensive monolith:

1. **Hybrid Split-Brain AI Architecture (Speed Where It Matters, Zero Cost Everywhere Else):**
   - **Time-Critical Live Voice Calls (`< 0.6s` response target):** Uses **Groq Cloud** (`openai/gpt-oss-120b` + `whisper-large-v3-turbo`) for ultra-fast speech recognition and conversational turn streaming, paired with **Spoken Voice Calibration** so cloud responses sound crisp, brief, and natural like a phone conversation—not essay-like AI text.
   - **Background Intelligence & Analysis (`$0` inference cost):** Uses **local Ollama (`gemma3:4b`)** for lead intelligence, buying signals, post-call summaries, and next-best-action analysis—keeping heavy analytical workloads private and free.
2. **Resilient Multi-Provider Voice Chain with Pitch-Preserving Speed Control:**
   - Supports **Sarvam Bulbul v4** neural Indian personas (`bulbul:v4-flash`), **Groq Orpheus TTS** (English), **free multilingual `gTTS`** (covering English, Hindi, Gujarati, and Marathi with zero API credit dependency), and offline `pyttsx3` fallback.
   - Includes **FFmpeg/PyAV `atempo` DSP acceleration (`1.25x`)** and silence trimming so synthesized speech sounds brisk and natural without distorting voice pitch, plus automatic quota-exhaustion guards so calls never stall on dead endpoints.
3. **Cross-Script & Lexicon-Aware 4-Language Switcher (`EN / HI / GU / MR`):**
   - Solves a notoriously hard Indian-NLP problem: **Hindi and Marathi share the same Devanagari script**, and speech-to-text often mixes English and Indic scripts (`"English में बोलो"`, `"Gujarati માં બોલો"`). Vidur combines mixed-script switch detection, Devanagari lexical disambiguation (Marathi vs. Hindi markers), and short-backchannel protection (so saying *"OK"* doesn't accidentally reset a Hindi/Gujarati/Marathi call to English).
4. **Closed-Loop 24-Hour Follow-Up State Machine:**
   - Connects live speech intent detection $\rightarrow$ dual-channel SMS + HTML Email dispatch $\rightarrow$ smart click tracking $\rightarrow$ Calendly webhook confirmation (`invitee.created`) $\rightarrow$ automated 24-hour PSTN re-call engine (up to 3 retries) that permanently halts the moment a slot is booked.

---

## 4. Quick Viva / Pitch Q&A Summary

| Question | Concise Answer |
| :--- | :--- |
| **Why not just use ChatGPT + a basic dialer?** | ChatGPT alone cannot detect when someone stops speaking on a phone line, switch dynamically across Hindi/Gujarati/Marathi voice personas, drop voicemails via AMD, or run a 24-hour Calendly follow-up re-call loop. Vidur unifies all of those into one workflow. |
| **How is data privacy & cost handled?** | Analytical tasks (lead scoring, buying signals, summaries) run locally on `gemma3:4b` via Ollama at zero token cost, and the database works on both local SQLite and production PostgreSQL. |
| **What happens if a cloud TTS/API fails mid-call?** | Built-in automatic fallbacks keep the call alive: Groq call LLM falls back to local `gemma3:4b`, and TTS automatically switches to `gTTS` / offline voice without crashing the session. |

---

# Part 2: Complete Project Overview & Non-Technical Guide

## 1. What Is Vidur AI?

**Vidur AI** is an autonomous, voice-first **AI Sales Operating System**. Instead of sales teams manually researching prospects, writing cold emails, dialing hundreds of phone numbers, and chasing follow-ups, Vidur automates the entire early-stage sales workflow:

1. **Finds** businesses actively showing buying signals (hiring, expansion, tenders/RFPs).
2. **Calls** prospects in natural, human-sounding Indian regional voices (**English, Hindi, Gujarati, and Marathi**).
3. **Qualifies** interest, answers objections, and switches languages mid-call if the customer prefers.
4. **Hands off to humans** seamlessly by sending a personalized **Calendly booking link** via SMS and Email—and automatically following up if the prospect forgets to book.
5. **Logs everything** into a unified dashboard with transcripts, call summaries, analytics, and CRM sync.

---

## 2. Who Uses Vidur AI?

- **Sales Representatives (SDRs / Account Executives):** Use the Daily Priority Feed, AI Calling Hub, Sales Copilot, and Follow-Ups board to book more meetings with less manual dialing.
- **Founders & SMB Sales Teams:** Onboard their company info once and let the AI qualify inbound/outbound leads 24/7.
- **Revenue & Operations Admins:** Monitor call usage, audit logs, fraud/compliance rules, team permissions, and campaign ROI from the Admin Portal.

---

## 3. Core Features & How They Are Implemented

### A. Smart Lead Discovery & Intent Scoring
- **What it does:** Continuously surfaces potential B2B buyers along with *why* they might buy right now (for example: job openings indicating team expansion, public RFPs, or industry triggers) and assigns an intent score.
- **How it's implemented:** Discovery adapters gather and normalize lead signals, deduplicate companies, store them in the database, and pass their context to the AI pitch generator so every call starts with a relevant reason for reaching out.

### B. Business Onboarding & Custom AI Knowledge
- **What it does:** Adapts the AI sales agent to represent *your* specific company, products, pricing boundaries, and compliance rules.
- **How it's implemented:** During onboarding, your company profile, offerings, target audience, and Calendly link are saved to the database and injected into the AI brain's system context before any call begins.

### C. Real-Time AI Voice Calling (Two Modes)
Vidur supports two ways to run AI voice calls:
1. **Live Phone Calls (Twilio PSTN Telephony):**
   - Places real outbound calls to customer mobile or landline numbers.
   - Detects whether a human or an answering machine picked up (AMD).
   - Streams audio in real time between the phone network and Vidur's AI server.
2. **Interactive Test Calling (Local Mic & Speaker Mode):**
   - Allows your team to test pitches, objections, and language switching directly using a computer microphone and speakers—without spending phone carrier credits.

### D. How the AI "Hears, Thinks, and Speaks" in Real Time
Every spoken turn in a conversation goes through a fast 4-step loop:

```text
  Prospect Speaks
         │
         ▼
  1. Voice Detection (Silero VAD)
     Detects when the customer starts and finishes speaking so the AI doesn't interrupt.
         │
         ▼
  2. Speech-to-Text (Groq Whisper / Sarvam Saaras v3 / Local Whisper)
     Converts the customer's spoken audio into text and identifies the language.
         │
         ▼
  3. AI Sales Brain (Groq Cloud LLM for Calls / Local Ollama Gemma 3 4B for Analysis)
     Reads conversation memory + your business info + prospect details and writes a
     concise, natural reply sentence-by-sentence.
         │
         ▼
  4. Text-to-Speech (Groq Orpheus / Sarvam Bulbul v4 / Multilingual gTTS at 1.25x Speed)
     Turns each sentence into crisp, pitch-preserved speech immediately so there is
     no awkward long silence before the AI responds.
```

### E. Mid-Call Language Switching
- **What it does:** If a call starts in Hindi and the prospect replies in Gujarati, Marathi, or English (or asks to switch in any mixed phrasing like *"English में बोलो"* or *"Gujarati માં બોલો"*), the AI seamlessly continues the same conversation in that language without forgetting earlier context.
- **How it's implemented:** A unified language resolver analyzes explicit switch requests, native scripts, Hindi-vs-Marathi vocabulary markers, and STT outputs, then locks the AI brain and voice synthesizer onto the new language for that turn and onward.

### F. Human-Transfer Detection & Calendly Booking Engine
- **What it does:** When a prospect says things like *"Let me talk to a real person"*, *"Connect me to your team"*, or *"Send me a link to schedule"* (in English, Hindi, Gujarati, or Marathi), the AI politely wraps up and handles scheduling automatically.
- **How it's implemented:**
  1. **Instant Link Dispatch:** Generates a personalized Calendly URL pre-filled with the prospect's name, email, and a unique tracking ID.
  2. **Dual-Channel Delivery:** Sends the link via **SMS** (Twilio) and a formatted **HTML Email** (SMTP) with a "Pick a Time on Calendly" button.
  3. **Smart Click & Booking Tracking:** When hosted publicly, redirect links log when the prospect clicks; webhooks (`invitee.created`) mark the lead as **Meeting Booked** the moment they pick a slot.
  4. **24-Hour Automated Re-Call:** If the prospect still hasn't booked after 24 hours, a background scheduler automatically places a polite follow-up call (up to 3 total attempts) and permanently stops once booked.

### G. Sales Copilot, Call Results & CRM Sync
- **What it does:** After every call, reps see a clean summary, full transcript, detected buying signals, recommended next actions, and one-click follow-up email/modal tools—powered by local `gemma3:4b`.
- **How it's implemented:** Completed transcripts are analyzed into structured takeaways and synced with internal records and external CRM integrations (such as HubSpot).

### H. Admin Governance, Security & Analytics
- **What it does:** Provides role-based login (`admin` vs. `sales_rep`), activity audit logs, voice usage monitoring, fraud/compliance checks, and campaign performance charts.
- **How it's implemented:** Protected API routes validate JWT authentication tokens and record user and system actions into an audit trail.

---

## 4. End-to-End Customer Journey (Example)

1. **Discovery:** Vidur spots *Razorpay* is expanding its outbound SDR team and marks the lead with a high intent score.
2. **Prep:** The AI generates a tailored opening line mentioning the SDR expansion instead of a generic script.
3. **Call Launch:** Vidur dials the prospect (via Twilio phone call or local sandbox test).
4. **Live Conversation:** The AI greets *Priya*, answers questions about Vidur's outbound automation, and switches smoothly if Priya responds in Hindi, Gujarati, or Marathi.
5. **Human Handoff:** Priya says *"I'd like to talk to someone from your sales team."*
6. **Automated Scheduling:** Within seconds, Vidur ends the call politely, texts and emails Priya a pre-filled Calendly booking link, and starts a 24-hour booking timer.
7. **Conversion & Sync:** Priya picks a slot on Calendly $\rightarrow$ Vidur receives the booking confirmation $\rightarrow$ marks the deal `meeting_booked`, cancels future reminder calls, and notifies the sales rep on the Follow-Ups dashboard.

---

## 5. How the System Is Built (High-Level Architecture)

Think of the platform as four connected layers:

| Layer | Technology Used | Plain-English Role |
| :--- | :--- | :--- |
| **1. User Interface (Frontend)** | React, TypeScript, Tailwind CSS, Vite (PWA-ready) | The web dashboard where reps log in, view leads, launch calls, read live transcripts, and manage follow-ups. |
| **2. Application Server (Backend)** | Python & FastAPI + WebSockets | The central coordinator that manages authentication, call workflows, live transcript streaming, emails, and background follow-up timers. |
| **3. AI & Voice Engines** | Silero VAD, Groq Cloud (Calls & STT), Local Ollama `gemma3:4b` (Analysis), Sarvam Bulbul v4 / `gTTS` + PyAV `1.25x` TTS | The ears, brain, and voice of the sales agent—hybridized so live calls are ultra-fast while analytics run locally at zero cost. |
| **4. Data & Communications** | SQLite (dev) / PostgreSQL (prod), Twilio (Voice/SMS), SMTP (Email), Calendly, HubSpot | Stores all leads, calls, transcripts, and tracking records, and connects Vidur to real phones, inboxes, and calendars. |

---

## 6. Running Locally vs. Hosting in the Cloud (Vercel + Render)

| Mode | Best Used For | Key Notes |
| :--- | :--- | :--- |
| **Local Setup (Your Computer)** | Development, demos, and free testing | Supports **both** local mic/speaker voice testing (`sounddevice`) and local AI models (Ollama `gemma3:4b`), using zero local inference cost. |
| **Cloud Hosting (Vercel Frontend + Render Backend + PostgreSQL)** | Team access, live client demos, and real phone campaigns | Works great for the web dashboard, CRM, Twilio PSTN phone calls, Groq/Sarvam/gTTS cloud voice, Calendly click tracking, and Calendly webhooks. *(Note: Local server mic/speaker mode only works locally unless refactored for browser audio streaming; cloud deployment should use Groq APIs for all AI rather than local Ollama.)* |
