# Project `10` — OAU Bulk Buy Platform (Final Hardened Plan)

> **Product Name:** *TBD — Peace (`@Peaceyy28`) holds brand & naming authority in [`DESIGN.md`](./DESIGN.md)*  
> **Event:** GDG OAU Builders Jam Hackathon (`build.gdgoau.com`)  
> **Hard Deadline:** **Tue, Dec 15, 2026 at 11:59 PM WAT**  
> **Repo:** `https://github.com/taiwodurotoluwa-svg/10` (Private during build → switch to **Public** before final submission)  
> **Status:** **ARCHITECTURE FROZEN** (Hardened after Principal Fintech Systems Review)

---

## 1. Non-Negotiable Hackathon Rules & Judging Rubric

1. **Team of 3 (OAU student lead)** — all 3 members MUST sign up on Novac using the official referral link and upload their email screenshot on `build.gdgoau.com/register`:  
   `https://www.app.novacpayment.com/register?utm_source=gdgife-builder-jam&utm_medium=community&utm_campaign=devrel`
2. **Working Novac Payment API is mandatory** — projects without working Novac payments are disqualified.
3. **Live `https://` deployment + `https://` demo video + screenshot (< 1 MB)** are all **required** on `/submit`.
4. **Judging (100%):** **40%** Technical Implementation & Novac API · **20%** Creativity & Innovation · **20%** OAU Campus Impact · **20%** Presentation & Demo.

---

## 2. Locked 3-Part Team Split & Folder Boundaries

| Developer | GitHub | Owns | Stack | Playbook |
|---|---|---|---|---|
| **Peace (Oluwanifemi Ojewusi)** | `@Peaceyy28` | **Part 1 — Frontend, UI/UX, Branding & Demo** (`frontend/`, `DESIGN.md`, `docs/peace/`) | **Vite + React** (JS or TS — Peace's call) · Vercel/Netlify | [`docs/peace/README.md`](./docs/peace/README.md) |
| **Taiwo / DuroT (Taiwo Durotoluwa)** | `@taiwodurotoluwa-svg` | **Part 2 — Backend, Postgres DB, OAU Auth, Escrow & AI Sorter** (`backend/`, `fixtures/`, `docs/duro/`) | **Python FastAPI + SQLAlchemy + Postgres (Neon/Supabase)** + Gemini w/ deterministic fallback | [`docs/duro/README.md`](./docs/duro/README.md) |
| **Goodness (Goodness Adewole)** | `@Goodyness-dev` | **Part 3 — Novac Payments & API Integration** (`payments/`, `docs/goodness/`) | **Python `httpx` + Pydantic + FastAPI `APIRouter` + `pytest`** (zero SQLAlchemy imports!) | [`docs/goodness/README.md`](./docs/goodness/README.md) |

---

## 3. Core Product & Hardened Fintech Guarantees

### Why Bulk Buy (Zero ClassFundz Overlap)
ClassFundz already handles OAU dues collection, student-Gmail matric validation, QR tickets, and rep withdrawals. Our platform is **blue-ocean on OAU campus**: a **two-sided OAU bulk marketplace** (**Supply Pools** + **Demand Pools**) powered by an **AI Auto-Sorter** and **Novac Escrow** that cuts student costs on rice, garri, noodles, eggs, lab coats, textbooks, gas, and exam-break buses by **20–35%**.

### Hardened Architecture Invariants (Post-Senior Review)
1. **Atomic Payment Verification (`[BLOCKER 1]`):** Webhook + frontend redirect verify race is neutralized via atomic conditional SQL `UPDATE slot_orders SET status='PAID_IN_ESCROW', pickup_code=:code WHERE novac_reference=:ref AND status='PENDING_PAYMENT'`. Only `rowcount == 1` increments `paid_slots`.
2. **Anti-Overselling Guard (`[BLOCKER 2]`):** 15-minute slot hold on initiate (`paid_slots + active_pending_holds < max_slots`) + atomic `WHERE paid_slots + qty <= max_slots` on confirm; any rare late overbook automatically fires `POST /api/v1/refund`.
3. **Fee-Safe Single-Tranche Settlement (`[BLOCKER 3]`):** Buyer checkout fee (`fee_kobo`) is itemized on top of `slot_price_kobo` so 100% of principal stays intact in escrow. Payout fires **once per pool** (`payout_reference` unique pre-written before calling Novac `POST /api/v1/transfers`) when `confirmed_slots / paid_slots >= 0.70` (or `100%` if `paid_slots <= 2`) AND `disputed_orders == 0`.
4. **Webhook as Trigger, Verify as Truth (`[BLOCKER 4]`):** Never trust webhook payload JSON to credit money — extract `transactionReference`, then immediately call `GET /api/v1/checkout/{ref}/verify` server-to-server with `NOVAC_SECRET_KEY`.
5. **All Money in Integer Kobo (`BIGINT`):** Zero float rounding bugs (`₦12,500` = `1250000`). Convert to Naira *only* at the Novac boundary (verified by Goodness's Day-1 curl probe) or UI display.
6. **Postgres from Day 1 (`[MAJOR 6]`):** Free Neon/Supabase Postgres from Saturday — zero SQLite → Postgres Monday night migration fires.
7. **Zero Sleeping Background Workers (`[MAJOR 7]`):** Expiry and auto-refunds run via on-demand idempotent endpoints (`POST /api/admin/pools/{id}/process-expiry`) + lazy checks on read — also makes live refund demos effortless!
8. **6-Char Scoped Pickup Codes (`[MINOR 8]`):** Alphanumeric `OAU-7K4M` (omitting `0/O/1/I`), `UNIQUE (supply_pool_id, pickup_code)`, max **10 failed attempts per pool** (`supply_pools.failed_pickup_attempts`), paired with a visual QR SVG on the student's Pickup Pass.
9. **Clean Dependency Inversion (`payments/contracts.py`):** `payments/` NEVER imports SQLAlchemy or `backend.models`. Goodness tests against `FakePaymentDomainPort`; Taiwo tests against `MockNovacClient`.
10. **Backend-Driven `allowed_actions`:** Every Pool and Order JSON includes `allowed_actions` booleans so Peace never has to duplicate escrow state-machine logic in React.

---

## 4. Ruthlessly Scoped MVP (Locked for 84 Hours)

- **Included (Must Ship):**
  - OAU `@student.oauife.edu.ng` email OTP auth (hashed 6-digit OTP in DB w/ `demo_otp_hint` in sandbox — no live SMTP) + OAU Matric regex (`^[A-Z]{2,4}/\d{4}/\d{3,4}$`) + **1-click Judge Sandbox Switcher** (`Student | Verified Supplier | Admin`).
  - **5 Focused Frontend Views:** Supply Marketplace (`/`), Demand Board (`/demand`), Pool Detail + Callback (`/pools/:id`, `/payment/callback`), My Orders & Pickup Passes (`/orders`), Operations Hub (`/supplier`, `/admin`).
  - **AI Auto-Sorter:** Deterministic Python normalizer built first + Gemini Flash JSON wrapper (2.5s timeout fallback).
  - **Supplier Verification & Anti-Abuse:** Single onboarding form + live **Novac Bank List (`GET /api/v1/banks/NG`) & Bank Account Verify (`POST /api/v1/banks/account/verify`)** + Admin Approval + Strikes (`PENDING_APPROVAL → VERIFIED` w/ warning badge at `strikes_count >= 1` → `BANNED` + `banned_identifiers` blacklist) + Verified-Buyer 1–5 Star Ratings + Supplier Stats (`units_sold`, `unique_students_served`, `fulfillment_rate_pct`, top 3 items; revenue private in `/supplier`).
  - **All 6 Novac API Flows:** Checkout Initiate, Verify, Webhooks, Bank List, Bank Account Verify, Transfers (Payout), Refunds.
- **Explicitly Cut (Do Not Build):** Live SMTP email delivery, Google OAuth, live camera QR scanner, binary image uploads (use URLs + curated category covers), Top Students leaderboard, rolling 7-day ₦50k probation cap, public revenue toggle charts.

---

## 5. Document Map

- [`AGENTS.md`](./AGENTS.md) — Team & AI agent rules, identity detection, boundaries, git & PR protocol
- [`DESIGN.md`](./DESIGN.md) — Peace's creative-authority design spec & required UI states
- [`docs/shared/01-architecture.md`](./docs/shared/01-architecture.md) — Hardened 8-table schema, state machines & `PaymentDomainPort` architecture
- [`docs/shared/02-api-contracts.md`](./docs/shared/02-api-contracts.md) — Frozen REST API & JSON contract (`snake_case`, `*_kobo`, `allowed_actions`)
- [`docs/requests.md`](./docs/requests.md) — Cross-developer contract change log
- [`payments/contracts.py`](./payments/contracts.py) — Frozen Python DTOs & `PaymentDomainPort` Protocol
- [`fixtures/`](./fixtures/) — Static OAU mock JSON fixtures for Peace's offline-first UI build
- Playbooks: [`docs/peace/README.md`](./docs/peace/README.md) · [`docs/duro/README.md`](./docs/duro/README.md) · [`docs/goodness/README.md`](./docs/goodness/README.md)
