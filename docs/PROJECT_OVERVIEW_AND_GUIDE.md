# Vidur AI Sales Operating System — Project Overview & Non-Technical Guide

> **Audience:** Founders, Sales Leaders, Product Reviewers, Clients, and Non-Technical Stakeholders  
> **Purpose:** Explains what problem Vidur AI solves, how the platform works end-to-end, what features are built, and how everything fits together—without heavy engineering jargon.

---

## 1. What Is Vidur AI?

**Vidur AI** is an autonomous, voice-first **AI Sales Operating System**. Instead of sales teams manually researching prospects, writing cold emails, dialing hundreds of phone numbers, and chasing follow-ups, Vidur automates the entire early-stage sales workflow:

1. **Finds** businesses actively showing buying signals (hiring, expansion, tenders/RFPs).
2. **Calls** prospects in natural, human-sounding Indian regional voices (**English, Hindi, Gujarati, and Marathi**).
3. **Qualifies** interest, answers objections, and switches languages mid-call if the customer prefers.
4. **Hands off to humans** seamlessly by sending a personalized **Calendly booking link** via SMS and Email—and automatically following up if the prospect forgets to book.
5. **Logs everything** into a unified dashboard with transcripts, call summaries, analytics, and CRM sync.

---

## 2. The Problem This Project Solves

Modern B2B sales teams—especially in diverse markets like India—face five major bottlenecks:

| Problem | Traditional Reality | How Vidur AI Solves It |
| :--- | :--- | :--- |
| **Low-Efficiency Cold Calling** | Sales reps spend 70%+ of their day dialing unanswered numbers, leaving voicemails, and repeating the same pitch. | An autonomous AI voice agent handles initial outreach, qualification, and voicemail detection at scale so human reps only join warm, ready-to-buy conversations. |
| **Language & Accent Barriers** | English-only bots fail to build trust with regional business owners who prefer Hindi, Gujarati, or Marathi. | Speaks natively in **English (India), Hindi, Gujarati, and Marathi** using Sarvam Bulbul v4 neural voices, and **switches language mid-call** automatically if the prospect switches. |
| **Generic, Robotic Outreach** | Blast emails and scripted calls ignore what the prospect's company actually needs right now. | Analyzes live buying signals (like recent SDR hiring or product launches) and your uploaded business documents to craft a personalized pitch for every prospect. |
| **Dropped Follow-Ups After Calls** | When a prospect says *"Send me a calendar link"* or *"Connect me to a human,"* reps often delay or forget to follow up. | Detects the request live during the call, instantly sends a pre-filled **Calendly link via SMS + Email**, tracks whether it was booked, and **auto-recalls** after 24 hours (up to 3 attempts) if unbooked. |
| **Expensive AI Subscription Lock-In** | Traditional enterprise voice AI stacks charge high per-minute fees and lock user data into closed cloud vendors. | Modular design supports **zero-cost local AI** (Ollama Gemma 3 + SQLite) for privacy/testing **or fast cloud APIs** (Groq + Sarvam AI + PostgreSQL) for production scale. |

---

## 3. Who Uses Vidur AI?

- **Sales Representatives (SDRs / Account Executives):** Use the Daily Priority Feed, AI Calling Hub, Sales Copilot, and Follow-Ups board to book more meetings with less manual dialing.
- **Founders & SMB Sales Teams:** Onboard their company info once and let the AI qualify inbound/outbound leads 24/7.
- **Revenue & Operations Admins:** Monitor call usage, audit logs, fraud/compliance rules, team permissions, and campaign ROI from the Admin Portal.

---

## 4. Core Features & How They Are Implemented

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
  3. AI Sales Brain (Groq Cloud LLM / Local Ollama Gemma 3)
     Reads conversation memory + your business info + prospect details and writes a
     concise, natural reply sentence-by-sentence.
         │
         ▼
  4. Text-to-Speech (Sarvam Bulbul v4 + Fallback Voices)
     Turns each sentence into natural Indian-accented speech immediately so there is
     no awkward long silence before the AI responds.
```

### E. Mid-Call Language Switching
- **What it does:** If a call starts in English and the prospect replies in Hindi, Gujarati, or Marathi (or asks to switch), the AI seamlessly continues the same conversation in that language without forgetting earlier context.
- **How it's implemented:** Both the speech recognizer and AI brain detect the incoming language/script per turn and dynamically update the active language and matching Bulbul v4 voice persona.

### F. Human-Transfer Detection & Calendly Booking Engine
- **What it does:** When a prospect says things like *"Let me talk to a real person"*, *"Connect me to your team"*, or *"Send me a link to schedule"* (in English, Hindi, Gujarati, or Marathi), the AI politely wraps up and handles scheduling automatically.
- **How it's implemented:**
  1. **Instant Link Dispatch:** Generates a personalized Calendly URL pre-filled with the prospect's name, email, and a unique tracking ID.
  2. **Dual-Channel Delivery:** Sends the link via **SMS** (Twilio) and a formatted **HTML Email** (SMTP) with a "Pick a Time on Calendly" button.
  3. **Smart Click & Booking Tracking:** When hosted publicly, redirect links log when the prospect clicks; webhooks (`invitee.created`) mark the lead as **Meeting Booked** the moment they pick a slot.
  4. **24-Hour Automated Re-Call:** If the prospect still hasn't booked after 24 hours, a background scheduler automatically places a polite follow-up call (up to 3 total attempts) and permanently stops once booked.

### G. Sales Copilot, Call Results & CRM Sync
- **What it does:** After every call, reps see a clean summary, full transcript, detected buying signals, recommended next actions, and one-click follow-up email/modal tools.
- **How it's implemented:** Completed transcripts are analyzed into structured takeaways and synced with internal records and external CRM integrations (such as HubSpot).

### H. Admin Governance, Security & Analytics
- **What it does:** Provides role-based login (`admin` vs. `sales_rep`), activity audit logs, voice usage monitoring, fraud/compliance checks, and campaign performance charts.
- **How it's implemented:** Protected API routes validate JWT authentication tokens and record user and system actions into an audit trail.

---

## 5. End-to-End Customer Journey (Example)

1. **Discovery:** Vidur spots *Razorpay* is expanding its outbound SDR team and marks the lead with a high intent score.
2. **Prep:** The AI generates a tailored opening line mentioning the SDR expansion instead of a generic script.
3. **Call Launch:** Vidur dials the prospect (via Twilio phone call or local sandbox test).
4. **Live Conversation:** The AI greets *Priya*, answers questions about Vidur's outbound automation, and switches smoothly if Priya responds in Hindi.
5. **Human Handoff:** Priya says *"I'd like to talk to someone from your sales team."*
6. **Automated Scheduling:** Within seconds, Vidur ends the call politely, texts and emails Priya a pre-filled Calendly booking link, and starts a 24-hour booking timer.
7. **Conversion & Sync:** Priya picks a slot on Calendly → Vidur receives the booking confirmation → marks the deal `meeting_booked`, cancels future reminder calls, and notifies the sales rep on the Follow-Ups dashboard.

---

## 6. How the System Is Built (High-Level Architecture)

Think of the platform as four connected layers:

| Layer | Technology Used | Plain-English Role |
| :--- | :--- | :--- |
| **1. User Interface (Frontend)** | React, TypeScript, Tailwind CSS, Vite (PWA-ready) | The web dashboard where reps log in, view leads, launch calls, read live transcripts, and manage follow-ups. |
| **2. Application Server (Backend)** | Python & FastAPI + WebSockets | The central coordinator that manages authentication, call workflows, live transcript streaming, emails, and background follow-up timers. |
| **3. AI & Voice Engines** | Silero VAD, Groq / Ollama LLMs, Whisper / Saaras STT, Sarvam Bulbul v4 TTS | The ears, brain, and voice of the sales agent. Configurable to run on fast cloud APIs or locally. |
| **4. Data & Communications** | SQLite (dev) / PostgreSQL (prod), Twilio (Voice/SMS), SMTP (Email), Calendly, HubSpot | Stores all leads, calls, transcripts, and tracking records, and connects Vidur to real phones, inboxes, and calendars. |

---

## 7. Running Locally vs. Hosting in the Cloud (Vercel + Render)

| Mode | Best Used For | Key Notes |
| :--- | :--- | :--- |
| **Local Setup (Your Computer)** | Development, demos, and free testing | Supports **both** local mic/speaker voice testing (`sounddevice`) and local AI models (Ollama), using zero cloud inference cost. |
| **Cloud Hosting (Vercel Frontend + Render Backend + PostgreSQL)** | Team access, live client demos, and real phone campaigns | Works great for the web dashboard, CRM, Twilio PSTN phone calls, Groq/Sarvam cloud AI, Calendly click tracking, and Calendly webhooks. *(Note: Local server mic/speaker mode only works locally unless refactored for browser audio streaming; cloud deployment should use Groq + Sarvam APIs rather than local Ollama/Whisper.)* |

---

## 8. Summary of Key Differentiators

- **Full-Cycle Autonomy:** Goes beyond simple chatbots—covers discovery, live calling, objection handling, scheduling, and 24-hour follow-up recovery in one system.
- **Built for Indian Enterprise & SMB Reality:** Native fluency across English, Hindi, Gujarati, and Marathi with automatic mid-call language switching.
- **Zero-Drop Handoffs:** Bridges AI outreach to human closers automatically through dual-channel (SMS + Email) Calendly scheduling and automated retries.
- **Flexible Cost Model:** Runs locally on open-source tools for prototyping, or switches to cloud APIs (Groq + Sarvam + PostgreSQL + Twilio) for scalable production calls.
