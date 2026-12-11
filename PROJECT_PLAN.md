# Project `10` — GDG OAU Builders Jam Hackathon (2026)

> **Event:** GDG OAU Builders Jam Hackathon (`build.gdgoau.com`)  
> **Hackathon Window:** Mon, Dec 7 – Tue, Dec 15, 2026  
> **Submission Deadline:** **Tue, Dec 15, 2026 at 11:59 PM WAT**  
> **Prizes:** ₦225,000 total (1st: ₦100,000 · 2nd: ₦75,000 · 3rd: ₦50,000)  
> **Visibility:** Private during development → switch to **Public** before final submission  
> **Status:** Kickoff & Ideation (Repo codename `10` — rename once product name is locked)

---

## 1. Official Rules & Judging Rubric (Non-Negotiables)

### Mandatory Rules
1. **Team of exactly 3 builders**, and the **team lead must be an OAU student**.
2. **Working Novac Payment API integration is mandatory** — projects without working Novac payments are **disqualified / not judged**.
3. **Working software only** — not slides, mockups, or bare ideas.
4. **Original work only.**
5. **Registration Gate (CRITICAL):** Every single member (all 3) MUST sign up for a Novac account using the official GDG OAU referral link and upload a PNG/JPG screenshot showing their Novac account email on `build.gdgoau.com/register`. If any teammate's screenshot is missing or rejected, the **Final submission** button stays disabled.
   - Official tracked Novac signup link:  
     `https://www.app.novacpayment.com/register?utm_source=gdgife-builder-jam&utm_medium=community&utm_campaign=devrel`

### Judging Criteria (100%)
| Weight | Criterion | What Wins Points |
|---:|---|---|
| **40%** | **Technical Implementation** | Clean code, reliability, real end-to-end **Novac Payment API** integration (checkout + server-side verification + webhooks/payouts/splits) |
| **20%** | **Creativity & Innovation** | Original approach, thoughtful UX, smart use of Novac features beyond a bare checkout button |
| **20%** | **Campus Impact** | Solves an everyday, tangible OAU student pain point |
| **20%** | **Presentation & Demo** | Clear, confident live walkthrough + crisp demo video |

### Required `/submit` Deliverables (Tue, Dec 15 @ 11:59 PM WAT)
- [ ] **Project Name** (2–80 chars)
- [ ] **About your project** (10–1,000 chars)
- [ ] **Why this project?** — OAU campus impact (10–1,000 chars)
- [ ] **How you used Novac** — exact endpoints & payment flows (10–1,000 chars)
- [ ] **Live Project Link (`https://`)** — **REQUIRED** by the submit form
- [ ] **Demo Video / Slides Link (`https://`)** — **REQUIRED** (YouTube/Loom/Drive)
- [ ] **Product Screenshot (PNG/JPG, < 1 MB)** — **REQUIRED**
- [ ] **GitHub Repository Link (`https://`)** — switch repo `10` to Public before submitting

---

## 2. Team, Ownership & Locked Tech Stack

| Member | GitHub | Assigned Part | Primary Folder(s) | Locked Stack |
|---|---|---|---|---|
| **Peace (Oluwanifemi Ojewusi)** | `@Peaceyy28` | **Part 1 — Frontend & UI** | `frontend/` | **React (Vite) + JavaScript + HTML/CSS** (Tailwind CSS optional; Vercel/Netlify deploy) |
| **Taiwo Durotoluwa** | `@taiwodurotoluwa-svg` | **Part 2 — Backend & Database** | `backend/` | **Python (FastAPI + SQLAlchemy/SQLModel)** + SQLite (local) / PostgreSQL (Supabase or Neon prod) |
| **Goodness (Goodness Adewole)** | `@Goodyness-dev` | **Part 3 — Novac Payments, Integration & Demo** | `payments/` + `docs/` | **Python (`httpx` + Pydantic + FastAPI APIRouter)** mounted into `backend/`, `pytest` for payment tests, `ngrok`/`cloudflared` for local webhooks |

### Why This Stack Split Is Optimal
- **Peace** stays 100% in familiar territory (**HTML, CSS, JavaScript, React via Vite**) — fast dev server, zero SSR headaches, 1-click HTTPS deploy on Vercel/Netlify.
- **Taiwo** builds cleanly in **Python (FastAPI)** with automatic interactive Swagger docs at `/docs`.
- **Goodness** builds `payments/` as an isolated **Python package + FastAPI router** (`novac_client.py`, `schemas.py`, `router.py`, `webhooks.py`). Taiwo plugs it into `backend/main.py` with a single `app.include_router(novac_router)` line. That means:
  - **Zero merge conflicts** (strict folder boundaries: `frontend/`, `backend/`, `payments/`).
  - **One single deployed HTTPS backend** instead of maintaining two servers and cross-service auth.
  - **Independent testing** via FastAPI `/docs` and `pytest`.

---

## 3. OAU Campus + Novac API Idea Shortlist (Pick 1 Tonight)

Every option below is scoped for **4 days**, solves a **real OAU campus pain point**, and uses **deep Novac API features** (to maximize the 40% Technical score):

1. **OAU Dues, Levies & Event Pass Hub (Checkout + Split Payments + Webhooks + QR Receipts)**
   - **Campus Pain:** Departmental, faculty, fellowship, and hostel dues on OAU rely on chaotic bank-transfer screenshots, fake receipts, and treasurers manually reconciling WhatsApp chats.
   - **Novac Superpower:** Students pay via **Novac Checkout / Virtual Account** → **Webhooks** auto-verify and issue verifiable QR pass/receipts → **Split Payments** automatically route funds (e.g., Faculty vs. Department vs. Association) with live treasurer reconciliation.
2. **Campus Food & Errand Escrow (New Buka / Sub / Gate Delivery) (Checkout + Payouts + Refunds)**
   - **Campus Pain:** Paying campus food vendors or student errand runners upfront carries flaking/dispute risk, while pay-on-delivery hurts vendors.
   - **Novac Superpower:** Buyer pays via **Novac Checkout** → order enters escrowed status → buyer shares a 4-digit release PIN on delivery → backend triggers **Novac Payouts** (or split between vendor & runner) and supports 1-click **Novac Refunds** if cancelled.
3. **Hostel & Lodge Group Bill Pool (Virtual Accounts + Webhooks + Novac Bills API)**
   - **Campus Pain:** Roommates (Awo, Faj, Angola, Mozambique, Moremi, Maintenance/Asherifa lodges) constantly chase contributions for light units, shared data/Wi-Fi, or group purchases.
   - **Novac Superpower:** Create a group pool with a shared **Payment Link / Dedicated Virtual Account** → track who paid live via **Webhooks** → automatically purchase **Electricity / Data / Airtime** directly through the **Novac Bills API** once the goal is reached.
4. **Verified OAU Student Marketplace (Textbooks, Lab Coats, Past Questions & Services) (Checkout + Split Payments)**
   - **Campus Pain:** Fragmented WhatsApp status/group selling with scam risk and no searchable catalog.
   - **Novac Superpower:** Verified student listings + **Novac Checkout** + **Split Payments** for automatic seller settlement + instant digital receipt/pickup code.

---

## 4. Task Division — Three Main Parts

Work runs in **3 parallel lanes** connected by a shared API contract (`docs/api-contract.md`). Nobody has to wait on anyone else to start.

### Part 1 — Frontend & UI (`frontend/`) — Owner: Peace (`@Peaceyy28`)
**Stack:** React (Vite) + HTML/CSS/JavaScript  
**Goal:** Build a crisp, mobile-first, judge-ready web app that feels like a real OAU campus product.

- [ ] **P1.1 Project & Design Setup:** Initialize Vite + React app in `frontend/`, set up clean CSS variables/design tokens, typography, and mobile-first layout shell.
- [ ] **P1.2 Core User Flows (Mock-First):** Build all primary screens (Landing/Hero, Auth/Onboarding, Main OAU Campus Workflow, Dashboard/History) using a mock API adapter (`src/api/client.js`) so UI progresses without waiting on backend.
- [ ] **P1.3 Payment UX States:** Build checkout button/form, redirect handoff to Novac checkout URL, callback verification page (`/payment/callback?reference=...`), loading/verifying spinner, verifiable receipt view (with QR/reference), and clean failed/retry state.
- [ ] **P1.4 Live API Hookup:** Point `VITE_API_BASE_URL` at Taiwo's FastAPI backend and verify every screen against real responses.
- [ ] **P1.5 Live HTTPS Deployment:** Deploy `frontend/` to Vercel or Netlify (`https://`) and verify mobile + desktop views.

---

### Part 2 — Backend & Database (`backend/`) — Owner: Taiwo (`@taiwodurotoluwa-svg`)
**Stack:** Python (FastAPI + SQLAlchemy/SQLModel + SQLite local / Postgres prod)  
**Goal:** Own the database schema, authentication, core campus business logic, transaction ledger, and stable REST API.

- [ ] **P2.1 API Contract & Schema Freeze:** Author `docs/api-contract.md` (endpoints, request/response JSON, error shapes) and DB models (`User`, core campus entities, and `Transaction` ledger with `reference`, `amount_kobo`/`amount`, `currency`, `status`, `novac_raw`, `created_at`, `updated_at`).
- [ ] **P2.2 FastAPI App & Auth:** Scaffold `backend/main.py`, CORS middleware (allowing Peace's local + Vercel URLs), Pydantic settings (`config.py`), `/health`, and simple JWT/session auth.
- [ ] **P2.3 Core Domain CRUD Endpoints:** Build all create/read/update/list endpoints for the chosen OAU campus product, testable via `/docs`.
- [ ] **P2.4 Payment State Machine & Ledger Hooks:** Expose clean service functions (`mark_payment_pending`, `mark_payment_paid`, `mark_payment_failed`, `mark_payment_refunded`) with idempotency guards so Goodness's Novac webhook/verify layer can update DB state safely without double-crediting.
- [ ] **P2.5 Live HTTPS Deployment:** Deploy FastAPI + Postgres (Render / Railway + Supabase / Neon) behind `https://`, mount Goodness's `payments` router, and share the live API base URL with Peace & Goodness.

---

### Part 3 — Novac Payments, Integration & Demo (`payments/` + `docs/`) — Owner: Goodness (`@Goodyness-dev`)
**Stack:** Python (`httpx` + Pydantic + FastAPI `APIRouter` + `pytest`)  
**Goal:** Crush the mandatory **40% Technical / Novac Payment API** score, connect all 3 parts end-to-end, and package a winning submission.

- [ ] **P3.1 Novac Merchant & Sandbox Setup:** Configure Test API keys (`NOVAC_PUBLIC_KEY`, `NOVAC_SECRET_KEY`), callback URL, and webhook URL in the Novac Dashboard (`Settings → API Settings`).
- [ ] **P3.2 Novac Async Client (`payments/novac_client.py`):** Implement clean `httpx.AsyncClient` wrapper against `https://api.novacpayment.com/` covering:
  - Initiate Checkout / Payment Link with unique `transaction_reference`
  - Server-side **Verify Transaction** by reference (mandatory — never trust frontend redirect params alone!)
  - At least 1 differentiating Novac capability matching our chosen idea (**Split Payments**, **Dedicated Virtual Accounts**, **Payouts**, **Refunds**, or **Bills API**)
- [ ] **P3.3 Payment Router & Webhook Listener (`payments/router.py`, `payments/webhooks.py`):**
  - `POST /api/payments/initiate` → creates pending ledger row via Taiwo's hook and returns Novac checkout URL + reference
  - `GET /api/payments/verify/{reference}` → verifies directly with Novac API and updates ledger idempotently
  - `POST /api/webhooks/novac` → checks source IP (`18.233.137.110`), verifies event, updates ledger idempotently, always returns HTTP `200 OK`
- [ ] **P3.4 End-to-End Integration & QA:** Write `pytest` tests + run live checkout QA with Novac's official test cards (Success + Decline + 3DS OTP) on both local (`ngrok`/`cloudflared`) and deployed `https://` URLs.
- [ ] **P3.5 Demo, Submission & Final Polish:**
  - Verify all 3 teammates' Novac signup screenshots are approved on `build.gdgoau.com`.
  - Capture a clean working product screenshot (PNG/JPG < 1 MB) and record a crisp 2-minute demo video showing real Novac checkout + server verification live.
  - Draft and finalize all `/submit` fields before **Tue, Dec 15 @ 11:59 PM WAT** (and switch GitHub repo `10` to **Public**).

---

## 5. 4-Day Sprint Schedule (Dec 11 – Dec 15, 2026)

| Day | Focus | Key Milestone |
|---|---|---|
| **Fri, Dec 11 (Tonight)** | Registration + Ideation + Contract | All 3 sign up on Novac (referral link) & `build.gdgoau.com`; pick idea; Taiwo drafts `docs/api-contract.md`. |
| **Sat, Dec 12** | Parallel Core Build | Peace builds React UI w/ mocks; Taiwo builds FastAPI CRUD + DB; Goodness gets Novac Test Checkout + Verify + Webhook working in `payments/`. |
| **Sun, Dec 13** | Integration + **5:00 PM WAT Live AMA** | Wire Peace ↔ Taiwo ↔ Goodness end-to-end; bring any Novac sandbox/webhook issues to the **5:00 PM WAT Live AMA & Troubleshooting** session! |
| **Mon, Dec 14** | Deploy + Hardening | Deploy live `https://` FE + BE; run full end-to-end test payments (success, decline, webhook, receipt); fix edge cases. |
| **Tue, Dec 15** | Demo + Submission (**11:59 PM WAT**) | Switch repo `10` to Public, record demo video, take screenshot, save `/submit` draft by **6:00 PM WAT**, lock **Final Submission** well before midnight. |

---

## 6. Novac Payment API Quick Reference

- **Docs Portal / LLM Index:** `https://developer.novacpayment.com/llms.txt` (and `https://novacpayment.mintlify.site`)
- **Base URL (Test & Production):** `https://api.novacpayment.com/` *(environment is determined by Test vs. Live API keys)*
- **Auth Header:** `Authorization: Bearer <NOVAC_SECRET_KEY>` (server-side only — never expose Secret Key in React!)
- **Official Webhook Whitelist IP:** `18.233.137.110` (must always return `200 OK`; retries 3× every 5s on non-200)
- **Official Sandbox Test Credentials:**
  - **Success Card:** `5555555555554444` · Exp `12/30` · CVC `123` · PIN `1234`
  - **Failed/Declined Card:** `1234567898765432` · Exp `12/30` · CVC `455` · PIN `567`
  - **3DS / OTP:** Any 6 digits (e.g., `123456`)

---

## 7. Git & Repo Workflow

```text
10/
├── frontend/          # Part 1 — Peace (React + Vite + HTML/CSS/JS)
├── backend/           # Part 2 — Taiwo (Python + FastAPI + DB)
├── payments/          # Part 3 — Goodness (Python httpx + Novac API + webhooks + tests)
├── docs/              # Shared API contract, architecture notes & demo assets
├── PROJECT_PLAN.md    # This master plan
├── .env.example       # Template env vars (NEVER commit real .env)
└── README.md          # Repo overview & run instructions
```

- Dedicated branches so merges stay clean:
  - `part1/frontend` (Peace)
  - `part2/backend` (Taiwo)
  - `part3/novac-payments` (Goodness)
- Never commit `.env` or Novac secret keys. Keep `.env.example` updated when adding env vars.
- Pull `main` before opening a PR or merging at the end of each day.
