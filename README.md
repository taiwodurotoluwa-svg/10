# BulkBuy — OAU Campus Bulk-Buying Marketplace

> **Event:** GDG on Campus OAU Builders Jam 2026 (`https://build.gdgoau.com`)  
> **Live API:** `https://oau-bulkbuy-api.onrender.com` · **Swagger Docs:** `https://oau-bulkbuy-api.onrender.com/docs` · **Health:** `https://oau-bulkbuy-api.onrender.com/health`  
> **Stack:** Vite + React · Python FastAPI (SQLAlchemy 2.0 async) · Neon PostgreSQL 16 · Novac Payment API (Test Mode) · Gemini 3.1 Flash Lite

**BulkBuy** is a two-sided campus group-buying marketplace built for Obafemi Awolowo University (OAU) students. It pairs **Supply Pools** (supplier-listed bulk deals) with **Demand Pools** (student wishlists automatically sorted and grouped by Gemini AI) and protects every naira with **Novac Payment API escrow** — funds stay locked until students physically inspect their goods at a campus pickup hub and hand over a unique 6-character pickup code.

---

## Quick Access for Judges

1. Open the live frontend link with **`?demo=1`** appended (e.g., `https://<your-frontend-url>/?demo=1`) to unlock **Quick account access** (`Student`, `Verified Supplier`, `Admin`) for the current browser tab.
   - *(Without `?demo=1`, visitors see the clean `@student.oauife.edu.ng` sign-in gate.)*
   - *Note:* The Render free-tier API sleeps after 15 minutes of inactivity (~30–50s cold start). If the first request pauses, wait a few seconds or open `https://oau-bulkbuy-api.onrender.com/health`.
2. **Test a live Novac checkout & payout:**
   - Join a slot on **`OAU Exam Past Questions Print Pack (Live Sandbox Payout Demo)`** (`₦100/slot`, sized within Novac's unverified sandbox `₦200` transfer cap) or **`50kg Mama Gold Rice Split (10kg / slot)`** (`₦12,500/slot`).
   - Pay using Novac test card `5555555555554444` (OTP `123456`).
   - Return to **`/orders`** to view your single-use 6-character QR pickup pass (e.g. `OAU-XXXX`).
   - Switch to **Verified Supplier** (`/supplier`), mark the pool ready (if not already), enter the pickup code, and trigger payout release to the NIBSS-verified bank account.
3. **Test Gemini AI Auto-Sorting:**
   - On **`/demand`**, click **Request an Item** and enter a novel campus request (e.g., `"ergonomic chair cushion for library"`). Gemini 3.1 Flash Lite classifies it into one of 5 canonical OAU categories and groups matching requests so suppliers can claim aggregated demand in one click.
4. **Test Escrow Protection & Admin Moderation:**
   - Switch to **Admin** (`/admin`) to inspect pending supplier NIBSS ↔ student name-match scores (`EXACT` / `PARTIAL` / `MISMATCH`), trigger deadline expiry auto-refunds, freeze/resolve disputed pools, reset pickup-code locks, reconcile timed-out payouts, or ban defaulting suppliers (blacklisting bank account, normalized phone, email, and matric number).

---

## Key Features

- **Supply Pools + Demand Pools:** Students either join active bulk splits or post what they want; verified vendors and student-vendors publish or claim grouped demand.
- **Inspect-Before-Release Escrow (Novac):** Payments are held until pickup confirmation (`>= 70%` confirmed slots with `0` active disputes, or `100%` for `<= 2` slots). Failed pools or defaulted suppliers trigger automatic Novac refunds.
- **OAU-Only Student Identity & Anti-Squat:** Strict `@student.oauife.edu.ng` email domain and OAU matric format (`XXX/YYYY/NNN`), 1-to-1 permanent matric binding, unverified OTP matric reclamation, and OAU Google Workspace SSO (`POST /api/auth/student/google`, checking `hd == "student.oauife.edu.ng"`, `aud`, `iss`, `exp`, and `email_verified`; automatically enabled when `GOOGLE_CLIENT_ID` is configured).
- **Verified Suppliers & Accountability:** Bank accounts verified live via Novac NIBSS lookup, compared against the applicant's student name (`EXACT` / `PARTIAL` / `MISMATCH`), approved by Admin, rated by verified buyers, and governed by a 2-strike auto-ban blacklist.
- **Hybrid AI Auto-Sorter:** Fast deterministic OAU staple matcher paired with **Gemini 3.1 Flash Lite** (`4.5s` timeout) for novel items, returning canonical category, normalized key, and instant cross-matches against open supply pools.
- **Fintech & Concurrency Hardening:** Integer kobo ledger with `CHECK` constraints and `ON DELETE RESTRICT`, atomic `UPDATE ... WHERE` slot/payout/refund guards (eliminating double-credit, overbooking, and double-spend races), webhook-as-trigger / server-verify-as-truth with exact amount & currency assertions, and a fail-closed startup kill switch blocking live Novac keys from booting with sandbox flags enabled.

---

## Novac Payment API Integration (`payments/`)

Isolated in a standalone `payments/` package (zero SQLAlchemy/backend imports) implementing a `PaymentDomainPort` boundary across **6 Novac endpoints + webhooks**:

| Endpoint | Purpose in BulkBuy |
|---|---|
| `POST /api/v1/initiate` | Starts hosted Novac checkout for a reserved pool slot (`15-min` hold, transparent `2%` / min `₦100` escrow fee) |
| `GET /api/v1/checkout/{transactionRef}/verify` | Server-to-server truth check (triggered by both callback redirect and webhook) asserting `SUCCESS`, currency `NGN`, and exact amount |
| `POST /api/payments/webhooks/novac` | Webhook receiver (`Novac` IP allowlist + optional HMAC secret) that never trusts payload status blindly — always calls `/verify` |
| `GET /api/v1/banks/{countryCode}` | Loads Nigerian bank list (`NG`, 270+ banks) for supplier onboarding |
| `POST /api/v1/banks/account/verify` | NIBSS real-time account name resolution + name-match scoring before Admin approves a supplier |
| `POST /api/v1/transfers` | Single-tranche settlement payout to the supplier's verified bank account once pickup confirmation threshold is met |
| `POST /api/v1/refund` | Automatic buyer refunds on late overbooking, expired under-funded pools, or Admin-resolved supplier defaults |

---

## Team (3 Builders)

| Member | GitHub | Ownership |
|---|---|---|
| **Peace (Oluwanifemi Ojewusi)** | `@Peaceyy28` | Frontend (`frontend/`), UI/UX, `BulkBuy` branding & demo |
| **Taiwo Durotoluwa** *(Team Lead)* | `@taiwodurotoluwa-svg` | Backend (`backend/`), Neon Postgres, OAU auth, escrow bridge, AI sorter & deployment |
| **Goodness Adewole** | `@Goodyness-dev` | Novac Payment API integration (`payments/`), webhook handler & payment test suite |

---

## Repository Layout

```text
10/
├── frontend/               # Vite + React app, BulkBuy branding, real CC/Unsplash pool photos, vercel.json
├── backend/                # FastAPI app factory, SQLAlchemy 2.0 async models, escrow bridge, Gemini AI sorter
├── payments/               # Standalone Novac httpx client, FastAPI router, webhook verification & contracts.py
├── fixtures/               # Static OAU JSON fixtures matching docs/shared/02-api-contracts.md
├── docs/
│   ├── shared/             # Architecture (01-architecture.md) & REST API contract (02-api-contracts.md)
│   ├── peace/              # Frontend playbook & P5 live deployment handoff
│   ├── duro/               # Backend D1–D5 checklist & engineering notes
│   └── goodness/           # Novac integration playbook
├── render.yaml             # Render deployment blueprint (Frankfurt, co-located with Neon)
├── DESIGN.md               # Visual design system & BulkBuy brand specification
├── PROJECT_PLAN.md         # Product plan & fintech invariants
└── .env.example            # Environment variable template
```

## Local Setup & Tests

```bash
# Backend + Payments tests (72 passed, 1 live-network skipped)
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
pytest payments/tests backend/tests -q

# Run Backend
cp .env.example .env        # Set DATABASE_URL, NOVAC_* keys, JWT_SECRET
uvicorn backend.main:create_app --factory --reload --port 8000

# Run Frontend
cd frontend
npm install
npm run dev                 # Open http://localhost:5173/?demo=1
```
