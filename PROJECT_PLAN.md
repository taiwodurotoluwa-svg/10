# Project `10` — OAU Bulk Buy Platform (GDG OAU Builders Jam 2026)

> **Event:** GDG OAU Builders Jam Hackathon (`build.gdgoau.com`)  
> **Hackathon Window:** Mon, Dec 7 – Tue, Dec 15, 2026  
> **Submission Deadline:** **Tue, Dec 15, 2026 at 11:59 PM WAT**  
> **Prizes:** ₦225,000 total (1st: ₦100,000 · 2nd: ₦75,000 · 3rd: ₦50,000)  
> **Visibility:** Private during development (`taiwodurotoluwa-svg/10`) → switch to **Public** before final submission  
> **Status:** Product Architecture Draft (Finalizing details before generating per-person playbooks & API contract)

---

## 1. Official Rules & Judging Rubric (Non-Negotiables)

### Mandatory Rules
1. **Team of exactly 3 builders**, and the **team lead must be an OAU student**.
2. **Working Novac Payment API integration is mandatory** — projects without working Novac payments are **disqualified / not judged**.
3. **Working software only** — not slides, mockups, or bare ideas.
4. **AI & extra tools are 100% allowed** (*"Use any other tools you like, but projects without working Novac payments are not judged"*).
5. **Registration Gate (CRITICAL):** All 3 teammates MUST sign up on Novac using the official GDG OAU referral link and upload their Novac email screenshot on `build.gdgoau.com/register`:
   `https://www.app.novacpayment.com/register?utm_source=gdgife-builder-jam&utm_medium=community&utm_campaign=devrel`

### Judging Criteria (100%)
| Weight | Criterion | How Our Bulk Buy App Wins It |
|---:|---|---|
| **40%** | **Technical Implementation** | Clean 3-part architecture + **4 real Novac APIs** (Checkout, Server Verify & Webhooks, Payouts/Transfers, Refunds + Bank Account Verification) + AI auto-sorting with deterministic fallback |
| **20%** | **Creativity & Innovation** | Blue-ocean **demand-first OAU group buying** with instant AI sorting/clustering + pickup-QR escrow release (zero overlap with ClassFundz!) |
| **20%** | **Campus Impact** | Saves OAU students **20–35%** on everyday inflation (bulk rice, garri, noodles, eggs, lab coats, textbooks, cooking gas, exam-break buses) |
| **20%** | **Presentation & Demo** | Peace-led UI/UX & crisp 2-minute live `https://` demo showing post → AI auto-sort → Novac checkout → pickup confirm → Novac payout/refund |

### Required `/submit` Deliverables (Tue, Dec 15 @ 11:59 PM WAT)
- [ ] **Project Name** (2–80 chars) — *TBD (e.g., BulkOAU / PoolBuy OAU / IfeBulk)*
- [ ] **About / Why / How you used Novac** (each 10–1,000 chars)
- [ ] **Live Project Link (`https://`)** — **REQUIRED** by `/submit`
- [ ] **Demo Video / Slides Link (`https://`)** — **REQUIRED** (YouTube/Loom)
- [ ] **Product Screenshot (PNG/JPG, < 1 MB)** — **REQUIRED**
- [ ] **GitHub Repository Link (`https://`)** — switch `taiwodurotoluwa-svg/10` to Public before submitting

---

## 2. Team Roles, Boundaries & Locked Stack

> **Doc Pattern (from `OPEN BUILD AI`):** Once this plan is finalized, we will generate strict folder boundaries, `docs/shared/02-api-contracts.md`, local mock `fixtures/`, `docs/requests.md`, a Peace-owned `DESIGN.md` (giving Peace **full creative authority** over visual identity, layout, typography, and colors), and individual playbooks in `docs/peace/`, `docs/duro/`, and `docs/goodness/`.

| Member | GitHub | Assigned Ownership | Primary Folders | Locked Stack |
|---|---|---|---|---|
| **Peace (Oluwanifemi Ojewusi)** | `@Peaceyy28` | **Part 1 — Frontend, UI/UX & Demo** *(Full creative authority over `DESIGN.md`, visual style, layout, demo script/video)* | `frontend/`, `DESIGN.md`, `docs/peace/` | **HTML, CSS, JavaScript + React (Vite)** *(or Vanilla HTML/CSS/JS — Peace's choice!)* · Vercel/Netlify deploy |
| **Taiwo / DuroT (Taiwo Durotoluwa)** | `@taiwodurotoluwa-svg` | **Part 2 — Backend, Database, OAU Auth & AI Auto-Sorter** | `backend/`, `fixtures/`, `docs/duro/` | **Python (FastAPI + SQLAlchemy/SQLModel)** + SQLite (local) / Postgres (prod) + Gemini AI sorter w/ deterministic fallback |
| **Goodness (Goodness Adewole)** | `@Goodyness-dev` | **Part 3 — Novac Payments & API Integration** | `payments/`, `docs/goodness/` | **Python (`httpx` + Pydantic + FastAPI `APIRouter` + `pytest`)** mounted into `backend/` via `app.include_router(...)` |

---

## 3. Product Design — How OAU Bulk Buy Works End-to-End

### 3.1 Why Bulk Buy (and NOT Dues/ClassFundz)
- **ClassFundz** already handles OAU student-Gmail matric verification, departmental/class dues, QR tickets, and visible rep withdrawals.
- **Bulk Buy** is completely blue-ocean on OAU campus: instead of collecting mandatory dues, it **pools student buying power** to cut everyday campus costs by **20–35%** with **zero trust risk**.

### 3.2 OAU Student-Only Access Gate (Clean & Judge-Safe)
- **OAU Student Verification:** Students sign in using their official **`@student.oauife.edu.ng`** email (via Google OAuth restricted to `hd=student.oauife.edu.ng` **or** 6-digit Email OTP — backend hard-rejects non-OAU domains like `@gmail.com`) + valid **OAU Matric Number** (`^[A-Z]{2,4}/\d{4}/\d{3,4}$`, e.g., `CSC/2023/045`, unique per account).
- **Verified Badge:** Every buyer/requester gets a **"✓ Verified OAU Student"** badge.
- **Judge Sandbox Switch (Crucial!):** Because a Novac/GDG judge on Dec 16–17 may not have an `@student.oauife.edu.ng` email, the login screen enforces the real `@student.oauife.edu.ng` rejection for normal signups **AND** offers a clearly labeled **"Judge Demo Access (Pre-verified Sandbox Student / Supplier)"** 1-click button so judges never get locked out of testing live Novac payments.

### 3.3 Instant AI Auto-Sorting (Zero Location Field Required!)
- Students do **not** have to enter delivery addresses, pickup logistics, or vendor details when listing an item. They simply type what they want (e.g., *"10kg Mama Gold rice, max ₦13k"*, *"Need a medium lab coat"*, *"2 cartons Indomie super pack"*).
- The moment they upload an item, the backend **AI Auto-Sorter** (Gemini structured JSON + automatic Python keyword/fuzzy fallback if API quota hits):
  1. Classifies it into a clean **Category** (`Foodstuffs & Groceries`, `Academics & Lab Gear`, `Hostel & Utilities`, `Exam-Break Transport`, `Essentials`).
  2. Extracts a **Normalized Item Key** (so `"mama gold rice"`, `"bag of rice"`, and `"10kg rice"` all automatically cluster under `rice-50kg-bag`).
  3. **Instant Pool Match:** Either immediately suggests an open bulk pool for that item (*"🔥 6 students already pooling 50kg Rice — join at ₦12,500/slot"*) **or** groups matching student requests into a live **Demand Pool** so suppliers can see real campus demand!

### 3.4 How It Works for Suppliers (Realistic Campus Fulfillment — No Fake Speed Promises!)
We do **not** promise fast doorstep delivery. Instead, fulfillment runs on **honest campus pickup hubs** (just like real OAU bulk buying):
- **Who supplies the products?**
  - **Verified Campus / Ile-Ife Bulk Suppliers** (wholesalers at New Buka, Campus Gate, Mayfair, Sabo, Lagere, campus bookshops, gas depots, or verified student bulk coordinators).
  - Suppliers onboard with Business Name, Phone/WhatsApp, and a **bank account verified live via Novac's Bank Account Verification API**.
- **Two clean ways a pool goes live:**
  1. **Demand-First (Students Request → Supplier Claims):** Students upload items → AI auto-sorts & aggregates demand (e.g., *"10 OAU students want 50kg Rice"*) → a verified supplier views open demand pools and clicks **"Quote & Supply Pool"**, entering:
     - **Bulk Unit Price** (and solo retail comparison price so students see exact savings!)
     - **Target Minimum Slots** (e.g., 10 slots) & **Pool Funding Deadline**
     - **Honest Pickup Point & Window** (e.g., *"SUB Car Park / Campus Gate · Ready 24–48 hrs after pool fills"* — transparent upfront before anyone pays!).
  2. **Supplier Bulk Drop (Direct):** A verified supplier directly posts a pre-priced bulk pool (e.g., *"Saturday 50kg Rice Split — 10 slots @ ₦12,500 each · Pickup: SUB Car Park"*), which AI still auto-sorts into the right category automatically.

### 3.5 Four-Layer Money Safety Guarantee (How We Protect Students' Money)
Judges WILL ask *"how do you stop scammers or suppliers from running away with students' money?"* Here is the exact **Novac-backed answer**:

1. **Escrow Hold — Never Pay Strangers Directly:**
   - Students pay into the **platform's Novac account** via `POST /api/v1/initiate` (`CARD`, `PWBT` Bank Transfer, `USSD`), verified server-side via `GET /api/v1/checkout/{ref}/verify` + `POST /api/webhooks/novac`.
   - Money **never** goes straight to an unverified person's personal account.
2. **All-or-Nothing Auto-Refund (`POST /api/v1/refund`):**
   - Every pool has a target slot count and deadline.
   - If the pool **doesn't fill** by the deadline (or the supplier fails to fulfill / cancels), every paid buyer is refunded automatically via **Novac Refunds API**. Zero stranded funds!
3. **Confirm-on-Pickup Payout Release (`Pickup QR / 4-Digit Release Code` → `POST /api/v1/transfers`):**
   - When a pool hits 100% funded, funds stay **ESCROWED** until handover.
   - Every paid buyer automatically receives a unique **Pickup QR Pass + 4-Digit Release Code** (e.g., `7492`).
   - At the scheduled campus pickup point, the student **inspects their item first**, then hands over their QR / 4-digit code → supplier enters/scans it → marks that buyer's slot **`CONFIRMED_RECEIVED`**.
   - Once buyer confirmations hit the release threshold (e.g., ≥ 70% confirmed — or on full confirmation in the demo!), the backend automatically fires **`POST /api/v1/transfers` (Novac Payouts)** to settle the supplier's verified bank account!
4. **Transparent Pool Escrow Ledger:**
   - Every pool displays a live, tamper-evident money state badge:
     `OPEN_DEMAND` → `FUNDING` → `ESCROWED_LOCKED` → `READY_FOR_PICKUP` → `RELEASED_TO_SUPPLIER` *(or `REFUNDED`)* — with every verified Novac transaction reference visible for full accountability.

---

## 4. Exact Novac API Endpoints (Part 3 — Goodness)

| Novac API | Endpoint | Role in Bulk Buy |
|---|---|---|
| **Checkout Initiate** | `POST /api/v1/initiate` | Buyer pays for 1+ slots (`CARD,PWBT,USSD`, custom checkout title, `redirectUrl`) |
| **Verify Transaction** | `GET /api/v1/checkout/{transactionRef}/verify` | Mandatory server-side verification after checkout redirect |
| **Webhooks** | `POST /api/webhooks/novac` *(our endpoint)* | Background payment confirmation (IP whitelist `18.233.137.110`, idempotent, `200 OK`) |
| **Bank Verification** | `GET/POST` Payout Banks & Verify Account | Verifies supplier's bank account name during onboarding before payouts |
| **Payouts / Transfer** | `POST /api/v1/transfers` | Releases escrowed pool funds to supplier once buyers confirm pickup via QR/code |
| **Refunds** | `POST /api/v1/refund` | Auto-refunds buyers if a pool expires unfilled or is cancelled |

---

## 5. High-Level 3-Part Breakdown (Playbooks Generated Once Plan Is Finalized)

### Part 1 — Frontend, UI/UX & Demo (`frontend/`, `DESIGN.md`, `docs/peace/`) — **Peace (`@Peaceyy28`)**
- **Creative Authority:** Full freedom over visual direction, colors, typography, layout, and component styling in `DESIGN.md` (mock-first against `fixtures/` so zero waiting on backend).
- **Core Views:**
  1. OAU Access Gate (School Email + Matric No + 1-click Judge Sandbox button)
  2. Live Bulk Pools Feed + Category Tabs (AI-sorted) + "Request an Item" Quick Modal (item + budget only, instant AI sort + match preview!)
  3. Pool Detail Page (slots progress bar, savings badge, pickup window, transparent escrow state, "Join & Pay with Novac", "Share to WhatsApp")
  4. My Orders & Pickup QR Pass (payment callback verify state + 4-digit release code / QR pass)
  5. Supplier Portal (view AI-grouped Demand Pools → Quote/Launch Pool → Enter Buyer 4-digit Pickup Code → Trigger Novac Payout)
- **Demo Ownership:** Live deployment (`https://` Vercel/Netlify), product screenshot (< 1 MB), and crisp 2-minute demo walkthrough video.

### Part 2 — Backend, Database, OAU Auth & AI Sorter (`backend/`, `fixtures/`, `docs/duro/`) — **Taiwo (`@taiwodurotoluwa-svg`)**
- **Schema & API Contract:** Author `docs/shared/02-api-contracts.md` + mock JSON `fixtures/` (for Peace) + SQLAlchemy models (`User`, `Supplier`, `ItemRequest`, `BulkPool`, `PoolSlotPayment`, `EscrowLedgerEvent`).
- **OAU Auth:** `@student.oauife.edu.ng` domain validation (Google OAuth / OTP) + Matric No regex/uniqueness + Judge Sandbox account + Supplier onboarding.
- **AI Auto-Sorter:** `POST /api/requests` runs Gemini JSON classifier + normalizer + instant pool matcher (with deterministic keyword/fuzzy fallback).
- **Escrow State Machine & Pickup Confirmation:** Generate 4-digit pickup codes / QR tokens, validate pickup handoffs, and expose idempotent hooks (`mark_slot_paid`, `trigger_pool_payout`, `trigger_pool_refunds`) for Goodness's `payments/` module.
- **Live Hosting:** Mount Goodness's router in `backend/main.py` and deploy FastAPI + Postgres behind `https://` (Render/Railway + Supabase/Neon).

### Part 3 — Novac Payments & API Integration (`payments/`, `docs/goodness/`) — **Goodness (`@Goodyness-dev`)**
- **Novac Async Client (`payments/novac_client.py`):** Clean `httpx.AsyncClient` wrapper for Initiate Checkout, Verify Transaction, Bank List + Account Verify, Initiate Transfer (Payout), and Initiate Refund.
- **Payments Router (`payments/router.py` & `payments/webhooks.py`):**
  - `POST /api/payments/initiate` (creates pending slot + returns Novac `paymentRedirectUrl`)
  - `GET /api/payments/verify/{reference}` (verifies with Novac + updates slot idempotently)
  - `POST /api/webhooks/novac` (IP check `18.233.137.110`, idempotent update, `200 OK`)
  - `POST /api/payments/pools/{pool_id}/release` (fires Novac Transfer to supplier once pickup threshold confirmed)
  - `POST /api/payments/pools/{pool_id}/refund-all` (fires Novac Refunds if pool expires/cancels)
- **Novac Dashboard & QA:** Own Test keys, configure webhook URL, test end-to-end with Novac test cards (`5555555555554444` success / `1234567898765432` decline / OTP `123456`) + `pytest` suite.

---

## 6. Open Decisions to Finalize Before Generating Playbooks
- [ ] **Product Name:** e.g., **BulkOAU**, **IfeBulk**, **PoolBuy OAU**, **OAUShare** (or another name!)
- [ ] **OAU Student Email Verification Method:** Google Sign-In (`hd=student.oauife.edu.ng`) vs. Email OTP (`@student.oauife.edu.ng`)?
- [ ] **Payout Release Threshold:** Release supplier payout at e.g. **70%+ buyer pickup confirmations** (or **100%** / instant when the single demo slot confirms)?
- [ ] **Peace's Frontend Stack Confirmation:** React (Vite) vs. Vanilla HTML/CSS/JS (like `OPEN BUILD AI`) — her call!

---

## 7. Sprint Schedule (Sat Dec 12 – Tue Dec 15 @ 11:59 PM WAT)
| Day | Milestone |
|---|---|
| **Sat, Dec 12 (Today)** | Finalize plan → generate `docs/shared/02-api-contracts.md`, `DESIGN.md`, `fixtures/`, and Peace/Duro/Goodness playbooks → scaffold all 3 folders & start building in parallel. |
| **Sun, Dec 13** | Wire Peace ↔ Taiwo ↔ Goodness end-to-end; attend **5:00 PM WAT Live AMA & Troubleshooting** if any Novac sandbox/payout/refund question comes up. |
| **Mon, Dec 14** | Deploy live `https://` FE + BE; run full end-to-end test cycle (AI sort → Novac Checkout → Webhook → Pickup QR confirm → Novac Payout & Refund). |
| **Tue, Dec 15** | Switch repo `10` to Public, Peace records 2-min demo video + captures screenshot (< 1 MB), verify all 3 Novac registration screenshots approved, lock `/submit` before **11:59 PM WAT**. |
