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
| **40%** | **Technical Implementation** | Clean 3-part architecture + **6 real Novac API flows** (Checkout, Server Verify, Webhooks, Bank List + Account Verify, Payouts/Transfers, Refunds) + AI auto-sorting with deterministic fallback |
| **20%** | **Creativity & Innovation** | Blue-ocean **two-sided OAU bulk marketplace** (**Supply Pools** + **Demand Pools**) with instant AI sorting/matching + pickup-QR escrow release (zero overlap with ClassFundz!) |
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

### 3.3 Two-Sided Bulk Marketplace: **Supply Pools** + **Demand Pools**
Instead of only letting students demand items, the platform connects **both sides** through one AI Auto-Sorter and one Novac Escrow engine:

1. **Supply Pools (Supplier Showcase — Ready to Fund Now):**
   - Verified suppliers showcase bulk products they can supply (Product Photo, Title, Bulk Slot Price vs. Solo Retail Price showing `"Save ₦X (Y%)"`, Minimum Slots, Funding Deadline, and Honest **Campus Pickup Point & Window**, e.g. *"SUB Car Park · 24–48 hrs after pool closes"* — no fake instant-delivery promises!).
   - Every uploaded supply listing is **automatically AI-sorted** into clean categories (`Foodstuffs & Groceries`, `Academics & Lab Gear`, `Hostel & Utilities`, `Exam-Break Transport`, `Essentials`).
   - Students browse by category and immediately join & pay their slot via **Novac Checkout**.

2. **Demand Pools (Student Requests — Zero Location Field Needed!):**
   - Students simply list what they want (e.g., *"10kg Mama Gold rice, max ₦13k"*, *"medium lab coat"*, *"2 cartons Indomie"*) — **no location, delivery address, or vendor fields required**.
   - The moment they upload an item, the backend **AI Auto-Sorter** (Gemini structured JSON + automatic Python keyword/fuzzy fallback if API quota hits):
     - Auto-sorts it into a clean **Category** and **Normalized Item Key** (so `"mama gold rice"`, `"bag of rice"`, and `"10kg rice"` all map together).
     - **Instant Cross-Match to Supply Pools:** Immediately checks if a verified supplier already has a matching **Supply Pool** live (*"🔥 Already available! Supplier X has 50kg Rice open at ₦12,500/slot — join now!"*).
     - **Auto-Cluster into Demand Pools:** If no Supply Pool exists yet, it stacks matching student requests into a live **Demand Pool** (*"12 OAU students want Lab Coats — pooled budget ₦48,000"*) that verified suppliers can **Claim & Convert into a Supply Pool** by attaching their bulk price, photo, and pickup window!

### 3.4 How We Verify Suppliers (3-Step Automated + Campus Trust)
Random unverified accounts cannot claim Demand Pools or publish Supply Pools. Every supplier passes **3 verification layers**:
1. **Live Bank Account Identity Verification via Novac (`GET /api/v1/banks/NG` + `POST /api/v1/banks/account/verify`):**
   - Supplier picks their Nigerian bank and enters their 10-digit account number.
   - Backend calls Novac's **Verify Bank Account API** live to resolve their **real legal bank account name** from NIBSS/Novac.
   - All future escrow payouts are **permanently locked** to that verified bank account (cannot swap to a burner account).
2. **Campus Anchor / Identity Proof + Admin Approval:**
   - **Campus/Ile-Ife Vendor:** Submits business/shop name, WhatsApp phone, physical landmark (*New Buka, Campus Gate, SUB, Mayfair, Sabo, Lagere*), and a shop/ID photo → approved via Admin Moderation panel (**`PENDING_VERIFICATION` → `VERIFIED_SUPPLIER`**).
   - **Student Vendor / Coordinator:** Links their verified `@student.oauife.edu.ng` + OAU Matric Number (ideal for student-run bulk drops like lab coats, textbooks, thrift, or exam-break buses!).
3. **Zero-Upfront Escrow Protection + Public Track Record:**
   - Even verified suppliers **do not receive funds upfront** — Novac holds escrow until buyers confirm pickup via QR/4-digit release code.
   - Every Supply Pool shows the supplier's **"✓ Verified Supplier"** badge, Novac-verified bank status, completed pools count, and pickup rating.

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
| **Bank List** | `GET /api/v1/banks/NG` | Populates live Nigerian banks during supplier onboarding |
| **Bank Account Verify** | `POST /api/v1/banks/account/verify` | Resolves & locks supplier's real legal bank account name before approval |
| **Payouts / Transfer** | `POST /api/v1/transfers` | Releases escrowed pool funds to supplier once buyers confirm pickup via QR/code |
| **Refunds** | `POST /api/v1/refund` | Auto-refunds buyers if a pool expires unfilled or is cancelled |

---

## 5. High-Level 3-Part Breakdown (Playbooks Generated Once Plan Is Finalized)

### Part 1 — Frontend, UI/UX & Demo (`frontend/`, `DESIGN.md`, `docs/peace/`) — **Peace (`@Peaceyy28`)**
- **Creative Authority:** Full freedom over visual direction, colors, typography, layout, and component styling in `DESIGN.md` (mock-first against `fixtures/` so zero waiting on backend).
- **Core Views:**
  1. OAU Access Gate (School Email + Matric No + 1-click Judge Sandbox switch for Student / Verified Supplier / Admin)
  2. **Supply Pools Showcase (`/`)** — AI-sorted category tabs, supplier bulk deal cards with photos, `"Save ₦X"` pill, live slot bar, pickup window, and **"Join & Pay with Novac"**
  3. **Demand Pools Board (`/demand`)** — Live AI-clustered student requests + **"Request an Item"** quick modal (item + budget only → instant AI category sort + matching Supply Pool suggestion!)
  4. **Pool Detail & My Pickup Passes (`/pools/:id`, `/orders`)** — Escrow state tracker, payment callback verification, **Pickup QR Pass + 4-digit release code**, "Share to WhatsApp" button
  5. **Supplier & Verification Portal (`/supplier`)** — Onboarding with live **Novac Bank Account Verification**, **"Publish Supply Pool"** showcase form, **"Claim Demand Pool"** flow, and **"Verify Buyer 4-Digit Pickup Code → Trigger Novac Payout"** screen (plus lightweight Admin 1-click Supplier Approval!)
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
