# Project `10` — OAU Bulk Buy Platform (GDG OAU Builders Jam 2026)

> **Product Name:** *TBD — Peace (`@Peaceyy28`) holds brand & naming authority in `DESIGN.md`*  
> **Event:** GDG OAU Builders Jam Hackathon (`build.gdgoau.com`)  
> **Hackathon Window:** Mon, Dec 7 – Tue, Dec 15, 2026  
> **Submission Deadline:** **Tue, Dec 15, 2026 at 11:59 PM WAT**  
> **Prizes:** ₦225,000 total (1st: ₦100,000 · 2nd: ₦75,000 · 3rd: ₦50,000)  
> **Visibility:** Private during development (`taiwodurotoluwa-svg/10`) → switch to **Public** before final submission  
> **Status:** Final Plan Review (ready to freeze → then generate `AGENTS.md`, `DESIGN.md`, `docs/shared/02-api-contracts.md`, `fixtures/`, and per-person playbooks)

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
| **20%** | **Creativity & Innovation** | Blue-ocean **two-sided OAU bulk marketplace** (**Supply Pools** + **Demand Pools**) with instant AI sorting/matching, pickup-code escrow release, and verified-buyer supplier ratings (zero overlap with ClassFundz!) |
| **20%** | **Campus Impact** | Saves OAU students **20–35%** on everyday inflation (bulk rice, garri, noodles, eggs, lab coats, textbooks, cooking gas, exam-break buses) |
| **20%** | **Presentation & Demo** | Peace-led UI/UX & crisp 2-minute live `https://` demo showing post → AI auto-sort → Novac checkout → pickup confirm → Novac payout/refund → verified rating |

### Required `/submit` Deliverables (Tue, Dec 15 @ 11:59 PM WAT)
- [ ] **Project Name** (2–80 chars) — *Peace to finalize*
- [ ] **About / Why / How you used Novac** (each 10–1,000 chars)
- [ ] **Live Project Link (`https://`)** — **REQUIRED** by `/submit`
- [ ] **Demo Video / Slides Link (`https://`)** — **REQUIRED** (YouTube/Loom)
- [ ] **Product Screenshot (PNG/JPG, < 1 MB)** — **REQUIRED**
- [ ] **GitHub Repository Link (`https://`)** — switch `taiwodurotoluwa-svg/10` to Public before submitting

---

## 2. Team Roles, Boundaries & Locked Stack

> **Doc Pattern (from `OPEN BUILD AI`):** Once this plan is approved, we will generate strict folder boundaries, `AGENTS.md`, `DESIGN.md` (**Peace holds full creative authority** over brand name, visual identity, colors, typography, and layout), `docs/shared/02-api-contracts.md`, local mock `fixtures/`, `docs/requests.md`, and dedicated playbooks in `docs/peace/`, `docs/duro/`, and `docs/goodness/`.

| Member | GitHub | Assigned Ownership | Primary Folders | Locked Stack |
|---|---|---|---|---|
| **Peace (Oluwanifemi Ojewusi)** | `@Peaceyy28` | **Part 1 — Frontend, UI/UX, Branding & Demo** *(Full creative authority over product name, `DESIGN.md`, visual style, layout, demo video)* | `frontend/`, `DESIGN.md`, `docs/peace/` | **HTML, CSS, JavaScript + React (Vite)** *(or Vanilla HTML/CSS/JS — Peace's call!)* · Vercel/Netlify deploy |
| **Taiwo / DuroT (Taiwo Durotoluwa)** | `@taiwodurotoluwa-svg` | **Part 2 — Backend, Database, OAU Auth, Ratings & AI Auto-Sorter** | `backend/`, `fixtures/`, `docs/duro/` | **Python (FastAPI + SQLAlchemy/SQLModel)** + SQLite (local) / Postgres (prod) + Gemini AI sorter w/ deterministic fallback |
| **Goodness (Goodness Adewole)** | `@Goodyness-dev` | **Part 3 — Novac Payments & API Integration** | `payments/`, `docs/goodness/` | **Python (`httpx` + Pydantic + FastAPI `APIRouter` + `pytest`)** mounted into `backend/` via `app.include_router(...)` |

---

## 3. Product Design — How OAU Bulk Buy Works End-to-End

### 3.1 Why Bulk Buy (Zero ClassFundz Overlap)
- **ClassFundz** already covers OAU student-Gmail matric verification, departmental/class dues collection, QR tickets, and rep withdrawal visibility.
- **Bulk Buy** is blue-ocean on OAU campus: instead of collecting mandatory dues, it **pools student buying power** to cut everyday campus living costs by **20–35%** with Novac-backed escrow safety.

### 3.2 OAU Student-Only Access Gate (Locked: OAU Student Email Auth)
- **Strict `@student.oauife.edu.ng` Verification:**
  - Students authenticate with their official **`@student.oauife.edu.ng`** school email (backend hard-rejects personal domains like `@gmail.com` / `@yahoo.com`) + valid **OAU Matric Number** (`^[A-Z]{2,4}/\d{4}/\d{3,4}$`, e.g., `CSC/2023/045`, unique per account).
  - Supports **6-digit Email OTP** to `@student.oauife.edu.ng` (plus optional Google OAuth `hd=student.oauife.edu.ng`).
  - Displays a **"✓ Verified OAU Student"** badge on every student account.
- **Judge Sandbox Switch (Crucial for Dec 16–17 Judging):**
  - Because Novac/GDG judges won't all have `@student.oauife.edu.ng` emails, the login screen enforces real `@student.oauife.edu.ng` rejection for normal signups **AND** provides a clearly labeled **Judge Sandbox Access** panel with 1-click demo accounts for **Student**, **Verified Supplier**, and **Admin** so judges can test the entire live Novac lifecycle in 60 seconds.

### 3.3 Two-Sided Bulk Marketplace: **Supply Pools** + **Demand Pools**
Both sides connect through one **AI Auto-Sorter** and one **Novac Escrow Engine**:

1. **Supply Pools (Supplier Showcase — Ready to Fund Now):**
   - Verified suppliers showcase bulk products they can supply: **Product Image** (URL or category cover fallback), **Title**, **Bulk Slot Price vs. Solo Retail Price** (`"Save ₦3,500 · 24%"`), **Minimum Slots**, **Funding Deadline**, and **Honest Campus Pickup Point & Window** (e.g., *"SUB Car Park · Ready 24–48 hrs after pool closes"* — no fake instant-delivery promises!).
   - Every Supply Pool also displays the supplier's **Verified Badge** + **Verified-Buyer Star Rating** (`★ 4.8 · 19 verified pickups`).
   - AI automatically sorts every supplier listing into clean categories (`Foodstuffs & Groceries`, `Academics & Lab Gear`, `Hostel & Utilities`, `Exam-Break Transport`, `Essentials`).
   - Students browse by category and join/pay slots immediately via **Novac Checkout**.

2. **Demand Pools (Student Wishlists — Zero Location Field Needed!):**
   - Students simply upload what they want (item title/description + quantity + target budget) — **no location, delivery address, or vendor details required**.
   - The moment they upload an item, the backend **AI Auto-Sorter** (Gemini structured JSON + deterministic Python keyword/fuzzy fallback so the demo never fails):
     - Auto-sorts it into the right **Category** and **Normalized Item Key** (so `"mama gold rice"`, `"bag of rice"`, and `"10kg rice"` all cluster together).
     - **Instant Cross-Match to Supply Pools:** Immediately checks if a verified supplier already has a matching **Supply Pool** open (*"🔥 Already available! Verified Supplier X has 50kg Rice open at ₦12,500/slot — join now!"*).
     - **Auto-Cluster into Demand Pools:** If no Supply Pool exists yet, matching student requests stack into a live **Demand Pool** (*"12 OAU students want Lab Coats — ₦48,000 pooled demand"*) that verified suppliers can click **"Claim & Convert to Supply Pool"** by adding their bulk price, photo, and pickup window!

### 3.4 Supplier Verification & Verified-Buyer Ratings (No Heavy Redundant KYC!)
- **Do suppliers need their own Novac Merchant KYC?** **No!** Requiring local Buka/Mayfair/Sabo wholesalers to complete separate Novac merchant KYC + CAC filings would kill onboarding. Instead, **our platform is the Novac merchant holding escrow**, and we verify suppliers cleanly in **3 fast layers**:
  1. **Live Bank Account Identity Verification via Novac (`GET /api/v1/banks/NG` + `POST /api/v1/banks/account/verify`):**
     - Supplier picks their Nigerian bank and enters their 10-digit account number.
     - Backend calls Novac's **Verify Bank Account API** live to fetch their **real NIBSS/BVN-linked legal bank account name** → shows **"✓ Bank Verified by Novac"**.
     - All future payouts are **permanently locked** to that verified bank account (cannot swap to a burner account).
  2. **Campus Anchor Proof + Admin 1-Click Approval:**
     - **Campus/Ile-Ife Vendor:** Submits Business/Shop Name, WhatsApp Phone, Physical Landmark (*New Buka, Campus Gate, SUB, Mayfair, Sabo, Lagere*), and optional shop/Novac/ID proof → approved via Admin panel (`PENDING_VERIFICATION → VERIFIED_SUPPLIER`).
     - **Student Vendor / Coordinator:** Links their verified `@student.oauife.edu.ng` + Matric Number (ideal for student-run bulk drops: lab coats, textbooks, thrift, exam-break buses).
  3. **Verified-Buyer-Only Supplier Ratings (Anti-Fake Reviews!):**
     - **Only students who actually paid via Novac AND confirmed pickup (`CONFIRMED_RECEIVED`)** can submit a **1–5 star rating + short review** for that supplier on that pool (1 rating per verified slot — zero fake self-reviews!).
     - Every Supply Pool and Supplier Profile displays: **Average Star Rating (`★ 4.8`)**, **Total Verified Pickups**, **Completed Pools**, and recent buyer reviews.

### 3.5 Four-Layer Money Safety Guarantee (Novac-Backed Escrow)
1. **Escrow Hold — Never Pay Strangers Directly:**
   - Students pay into the **platform's Novac account** via `POST /api/v1/initiate` (`CARD`, `PWBT` Bank Transfer, `USSD`), verified server-side via `GET /api/v1/checkout/{ref}/verify` + `POST /api/webhooks/novac`.
2. **All-or-Nothing Auto-Refund (`POST /api/v1/refund`):**
   - If a pool doesn't reach its target slots before the deadline (or the supplier cancels/fails to fulfill), **every paid buyer is refunded automatically via Novac Refunds API**.
3. **Confirm-on-Pickup Payout Release (`Pickup QR / 4-Digit Code` → `POST /api/v1/transfers`):**
   - Once a pool hits 100% funded, funds stay **ESCROWED** until handover.
   - Each paid buyer receives a unique **Pickup QR Pass + 4-Digit Release Code** (e.g., `7492`).
   - At the pickup point, the student **inspects their share first**, then gives their code → supplier enters/scans it → marks that slot **`CONFIRMED_RECEIVED`** (which also unlocks the buyer's **Rate Supplier** prompt!).
   - Once pickup confirmations reach the release threshold (**≥ 70% of paid slots**, or **100%** for 1–2 slot demo pools), the backend automatically triggers **`POST /api/v1/transfers` (Novac Payouts)** to settle the supplier's verified bank account!
4. **Public Pool Escrow Ledger:**
   - Every pool shows its transparent state lifecycle (`OPEN_DEMAND → FUNDING → ESCROWED_LOCKED → READY_FOR_PICKUP → RELEASED_TO_SUPPLIER` or `REFUNDED`) plus verified Novac transaction references.

---

## 4. Exact Novac API Endpoints (Part 3 — Goodness)

| Novac API | Endpoint | Role in Bulk Buy |
|---|---|---|
| **Checkout Initiate** | `POST /api/v1/initiate` | Buyer pays for slot(s) (`CARD,PWBT,USSD`, custom checkout title, `redirectUrl`) |
| **Verify Transaction** | `GET /api/v1/checkout/{transactionRef}/verify` | Mandatory server-side verification after checkout redirect |
| **Webhooks** | `POST /api/webhooks/novac` *(our endpoint)* | Background payment confirmation (IP whitelist `18.233.137.110`, idempotent, `200 OK`) |
| **Bank List** | `GET /api/v1/banks/NG` | Populates live Nigerian banks during supplier onboarding |
| **Bank Account Verify** | `POST /api/v1/banks/account/verify` | Resolves & locks supplier's real NIBSS/legal bank account name |
| **Payouts / Transfer** | `POST /api/v1/transfers` | Releases escrowed funds to supplier once buyers confirm pickup via code/QR |
| **Refunds** | `POST /api/v1/refund` | Auto-refunds buyers if a pool expires unfilled or is cancelled |

---

## 5. High-Level 3-Part Breakdown (Detailed Playbooks Generated After Plan Approval)

### Part 1 — Frontend, UI/UX, Branding & Demo (`frontend/`, `DESIGN.md`, `docs/peace/`) — **Peace (`@Peaceyy28`)**
- **Creative Authority:** Full freedom over product name, colors, typography, layout, and component styling in `DESIGN.md` (mock-first against `fixtures/`).
- **Core Views:**
  1. OAU Access Gate (`@student.oauife.edu.ng` + Matric No + 1-click Judge Sandbox for Student / Supplier / Admin)
  2. **Supply Pools Showcase (`/`)** — AI-sorted category tabs, supplier bulk deal cards with photo, `"Save ₦X"` pill, verified badge + **star rating**, live slot bar, pickup window, **"Join & Pay with Novac"**
  3. **Demand Pools Board (`/demand`)** — Live AI-clustered student requests + **"Request an Item"** quick modal (item + budget only → instant AI category sort + matching Supply Pool alert!)
  4. **Pool Detail, My Pickup Passes & Rate Supplier (`/pools/:id`, `/orders`)** — Escrow state bar, payment callback verification, **Pickup QR Pass + 4-digit release code**, **1–5 Star Supplier Rating modal** (unlocked after pickup!), "Share to WhatsApp" button
  5. **Supplier & Admin Portal (`/supplier`, `/admin`)** — Supplier onboarding w/ live **Novac Bank Account Verification**, **"Publish Supply Pool"** showcase form, **"Claim Demand Pool"** flow, **"Verify Buyer 4-Digit Pickup Code → Trigger Novac Payout"**, plus Admin 1-click Supplier Approval & Refund control
- **Demo Ownership:** Deploy `frontend/` (`https://` Vercel/Netlify), product screenshot (< 1 MB), and crisp 2-minute demo video.

### Part 2 — Backend, DB, OAU Auth, Ratings & AI Sorter (`backend/`, `fixtures/`, `docs/duro/`) — **Taiwo (`@taiwodurotoluwa-svg`)**
- **API Contract & Fixtures:** Author `docs/shared/02-api-contracts.md` + mock JSON `fixtures/` (unblocks Peace on Day 1).
- **Database Models:** `User`, `Supplier`, `ItemRequest`, `DemandPool`, `SupplyPool`, `PoolSlotPayment`, `EscrowLedgerEvent`, `SupplierRating`.
- **OAU Auth:** `@student.oauife.edu.ng` email OTP verification + Matric No regex/uniqueness + Judge Sandbox accounts + Supplier & Admin roles.
- **AI Auto-Sorter:** Auto-categorizes both Supply Pools and Student Requests on upload + normalizes item keys + cross-matches requests against open Supply Pools (Gemini structured JSON + deterministic keyword/fuzzy fallback).
- **Escrow State Machine, Pickup Codes & Verified Ratings:** Generates 4-digit pickup codes/QR tokens, enforces verified-buyer-only ratings, exposes idempotent ledger hooks for Goodness's `payments/` module.
- **Hosting:** Mount Goodness's router in `backend/main.py`, deploy FastAPI + Postgres behind `https://` (Render/Railway + Supabase/Neon).

### Part 3 — Novac Payments & API Integration (`payments/`, `docs/goodness/`) — **Goodness (`@Goodyness-dev`)**
- **Novac Async Client (`payments/novac_client.py`):** `httpx.AsyncClient` wrapper for all 6 Novac flows (Initiate Checkout, Verify Transaction, Bank List, Verify Bank Account, Initiate Transfer, Initiate Refund).
- **Payments Router (`payments/router.py`, `payments/webhooks.py`):**
  - `POST /api/payments/initiate`
  - `GET /api/payments/verify/{reference}`
  - `POST /api/webhooks/novac` (IP whitelist `18.233.137.110`, idempotent, `200 OK`)
  - `GET /api/payments/banks` + `POST /api/payments/banks/verify`
  - `POST /api/payments/pools/{pool_id}/release` (Novac Payout to supplier)
  - `POST /api/payments/pools/{pool_id}/refund-all` (Novac Refunds on cancel/expiry)
- **Novac Dashboard & QA:** Own Test keys, configure webhook URL, verify all flows with Novac test cards (`5555555555554444` success / `1234567898765432` decline / OTP `123456`) + `pytest` suite.

---

## 6. Scope Protection — Cut Order If Time Gets Tight
- **Never cut:** OAU `@student.oauife.edu.ng` gate (+ Judge Sandbox), AI Auto-Sorter (with fallback), Supply Pools + Demand Pools, Novac Checkout + Verify + Webhook + Bank Verify + Payout + Refund, 4-digit Pickup Code confirmation, Verified Supplier Ratings, live `https://` deploy.
- **Cut first if behind on Mon Dec 14:**
  1. Live camera QR scanner (typing the 4-digit pickup code works reliably on every device during judging, while still displaying the QR visually!).
  2. Binary image file upload storage (use image URLs + clean category cover image fallbacks).
  3. Live SMTP email delivery for OTP (in sandbox/dev mode, show the generated 6-digit OTP cleanly while strictly enforcing `@student.oauife.edu.ng` validation).

---

## 7. Sprint Schedule (Sat Dec 12 – Tue Dec 15 @ 11:59 PM WAT)
| Day | Milestone |
|---|---|
| **Sat, Dec 12 (Today)** | Freeze this plan → generate `AGENTS.md`, `DESIGN.md`, `docs/shared/02-api-contracts.md`, `fixtures/`, and Peace/Duro/Goodness playbooks → scaffold all 3 folders & build core vertical slices in parallel. |
| **Sun, Dec 13** | Wire Peace ↔ Taiwo ↔ Goodness end-to-end; attend **5:00 PM WAT Live AMA & Troubleshooting** if any Novac sandbox/payout/refund snag comes up. |
| **Mon, Dec 14** | Deploy live `https://` FE + BE; run full end-to-end test cycle (AI sort → Novac Checkout → Webhook → Pickup confirm → Novac Payout & Refund → Supplier Rating). |
| **Tue, Dec 15** | Switch repo `10` to Public, Peace records 2-min demo video + captures screenshot (< 1 MB), verify all 3 Novac registration screenshots approved on `build.gdgoau.com`, lock `/submit` before **11:59 PM WAT**. |
