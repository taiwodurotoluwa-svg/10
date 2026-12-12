# Backend, Database, Auth & AI Sorter Playbook — Taiwo / DuroT (`@taiwodurotoluwa-svg`)

**Developer:** Taiwo Durotoluwa (`@taiwodurotoluwa-svg`, `taiwodurotoluwa@gmail.com`)  
**Workspace:** `backend/`, `fixtures/`, `docs/duro/`  
**Locked Stack:** **Python 3.11+ · FastAPI · SQLAlchemy 2.0 Async (`asyncpg`) · Neon/Supabase PostgreSQL (Day 1!) · Gemini Flash w/ Deterministic Fallback**  
**Deploy Target:** Render or Railway (`https://` required for live Novac webhooks & Peace's Vercel frontend)

---

## Core Architectural Rules (From Principal Engineer Review)

1. **Postgres from Day 1 (No SQLite → Postgres Monday fire!):** Provision a free **Neon** or **Supabase** Postgres database today and put its `postgresql+asyncpg://...` URL in `.env`.
2. **All money is integer `BIGINT` kobo** (`₦12,500` = `1250000`). Zero floats anywhere in DB or Python escrow math.
3. **Never touch `payments/` internals:** Mount Goodness's router in `backend/main.py` via `create_payments_router(novac, domain_port, auth_dep)` and implement `PaymentDomainPort` inside `backend/services/payment_bridge.py`.
4. **Atomic SQL Guards Only:** Never check-then-act in Python for payment confirmation, slot increments, or payout reference locks.
5. **Compute `allowed_actions` server-side** on every `SupplyPoolDetail` and `SlotOrderDetail` response so Peace never duplicates state-machine logic in React.

---

## Target Backend Directory Tree (`backend/`)

```text
backend/
├── requirements.txt
├── main.py                     # FastAPI app, CORS, mounts routers + Goodness's payments router
├── config.py                   # Pydantic Settings (DATABASE_URL, JWT_SECRET, GEMINI_API_KEY, NOVAC_*)
├── database.py                 # Async SQLAlchemy engine & session factory (Postgres)
├── models.py                   # Hardened 8 tables (users, suppliers, banned_identifiers,
│                               #   demand_pools, demand_requests, supply_pools, slot_orders,
│                               #   supplier_ratings, escrow_ledger_events)
├── schemas.py                  # Pydantic response/request DTOs matching docs/shared/02-api-contracts.md
├── seed.py                     # Idempotent seeder for Judge Sandbox accounts + OAU demo pools
├── routers/
│   ├── auth.py                 # @student.oauife.edu.ng OTP + Matric regex + Judge Sandbox login
│   ├── supply_pools.py         # List, Detail, Create (AI-sorted), Mark Ready, Confirm 6-char Pickup Code
│   ├── demand_pools.py         # List, Submit Item Request (AI Sort + Cross-Match Supply Pools)
│   ├── orders.py               # My Orders, Report Dispute (Freeze Escrow), Rate Supplier (1-5 stars)
│   ├── suppliers.py            # Top Suppliers, Public Profile, Private Dashboard, Apply (Novac Bank Verify)
│   └── admin.py                # Overview, Approve/Ban Supplier (Blacklist), Process Expiry, Resolve Dispute
├── services/
│   ├── ai_sorter.py            # Deterministic keyword/synonym normalizer FIRST + Gemini Flash (2.5s timeout)
│   ├── escrow.py               # Atomic SQL transitions, 6-char pickup code generator, allowed_actions builder
│   └── payment_bridge.py       # Implements `payments.contracts.PaymentDomainPort`
└── tests/
    └── test_escrow_flow.py     # pytest suite using MockNovacClient (race conditions, overbook, strikes, ratings)
```

---

## Milestones (`D1` – `D5`)

### D1 — Postgres DB, 8-Table Schema, Seeder & FastAPI Shell
**Branch:** `feat/d1-db-contracts`
- [ ] Provision free **Neon** or **Supabase** PostgreSQL DB and verify connection locally.
- [ ] Implement `backend/config.py`, `backend/database.py`, `backend/models.py` (exact 8 tables + `CHECK` constraints + partial unique index `UNIQUE(normalized_item_key) WHERE status='OPEN'` on `demand_pools` + `UNIQUE` constraints on `novac_reference`, `payout_reference`, `refund_reference`, `idempotency_key`).
- [ ] Write `backend/seed.py` populating the 3 Judge Sandbox users (`STUDENT`, `SUPPLIER`, `ADMIN`), 3 verified OAU suppliers, 3 realistic Supply Pools, 3 Demand Pools, and 1 Pending Supplier.
- [ ] Scaffold `backend/main.py` with CORS (`FRONTEND_URL` + localhost:5173) and `GET /health`.
- **Acceptance:** `uvicorn backend.main:app --reload` boots cleanly, tables migrate on Postgres, `/health` returns `{"ok": true}` and `/docs` loads cleanly.

### D2 — OAU Student Auth, Judge Sandbox, Suppliers & Admin Moderation
**Branch:** `feat/d2-auth-suppliers`
- [ ] Implement `POST /api/auth/student/request-otp` & `verify-otp`:
  - Strictly enforce `@student.oauife.edu.ng` email domain (`INVALID_OAU_EMAIL` otherwise).
  - Strictly enforce OAU matric regex `^[A-Z]{2,4}/\d{4}/\d{3,4}$` (`INVALID_MATRIC_FORMAT` otherwise).
  - Check `banned_identifiers` (`IDENTIFIER_BANNED`).
  - Store SHA-256 hashed 6-digit OTP w/ 5-min TTL (`demo_otp_hint` returned when `SANDBOX_SHOW_OTP_HINT=true`).
- [ ] Implement `POST /api/auth/sandbox-login` (`STUDENT | SUPPLIER | ADMIN`) and `GET /api/auth/me`.
- [ ] Implement `POST /api/suppliers/apply` (calls injected `NovacGatewayPort.verify_bank_account`, checks `banned_identifiers`, locks verified bank details, saves `PENDING_APPROVAL`).
- [ ] Implement `GET /api/suppliers/top`, `GET /api/suppliers/{id}`, `GET /api/suppliers/me/dashboard`, and Admin `approve` / `ban` (blacklisting `BANK_ACCOUNT`, `PHONE`, `EMAIL`, `MATRIC`).

### D3 — Deterministic-First AI Auto-Sorter, Demand Pools & Supply Pools
**Branch:** `feat/d3-ai-pools`
- [ ] Build `backend/services/ai_sorter.py`:
  1. **Deterministic normalizer FIRST** (covers OAU staples: rice, garri, indomie/noodles, eggs, oil, lab coat, drawing board, textbook, cooking gas, power bank, Lagos/Ibadan bus → canonical `normalized_item_key` + `category`).
  2. Wrap **Gemini Flash** structured JSON extraction on top with `asyncio.wait_for(..., timeout=2.5)`. On any error/timeout, fall back seamlessly (`ai_source = "FALLBACK"`).
- [ ] Implement `POST /api/demand-pools/requests` (auto-sorts item, queries active `FUNDING` Supply Pools for matching `normalized_item_key`, upserts open `DemandPool`, returns `matched_supply_pools[]`).
- [ ] Implement `GET/POST /api/supply-pools` (auto-sorts supplier uploads, supports claiming a `demand_pool_id` to mark it `CONVERTED_TO_SUPPLY`).
- [ ] Build `allowed_actions` helper so every Supply Pool and Order response matches `docs/shared/02-api-contracts.md`.

### D4 — Atomic Escrow Bridge (`PaymentDomainPort`), Pickup Codes, Disputes & Ratings
**Branch:** `feat/d4-escrow-bridge`
- [ ] Implement `backend/services/payment_bridge.py` fulfilling `payments.contracts.PaymentDomainPort`:
  - `reserve_slot_for_checkout`: enforces `paid_slots + active_unexpired_holds + qty <= max_slots`, calculates `fee_kobo = max(10000, int(principal_kobo * 0.02))`, creates `PENDING_PAYMENT` order with `hold_expires_at = now + 15m` and unique `novac_reference`.
  - `mark_payment_verified`: **atomic conditional SQL `UPDATE`** (`WHERE novac_reference = :ref AND status = 'PENDING_PAYMENT'`), generates 6-char alphanumeric `pickup_code` (`OAU-XXXX`, omitting `0/O/1/I`), atomically increments `supply_pools.paid_slots` (`WHERE paid_slots + qty <= max_slots`), transitions `FUNDING → ESCROWED_LOCKED` when `paid_slots >= min_slots`, or returns `RefundInstruction` (`OVERBOOKED_REFUND_PENDING`) if late payment overbooked!
  - `prepare_pool_payout`: verifies `(confirmed_slots / paid_slots >= 0.70` or `100%` if `paid_slots <= 2`) AND `disputed_orders == 0`, **atomically pre-writes `payout_reference = f"PO-{pool_id[:12]}"`** (`WHERE status='READY_FOR_PICKUP' AND payout_reference IS NULL`) before returning `PayoutInstruction` for confirmed slots' principal.
  - `prepare_pool_refunds` & `record_refund_result`: prepares deterministic `RF-{order_id[:12]}` instructions for expiry or supplier default.
- [ ] Implement `mark-ready`, `confirm-pickup` (max 5 failed attempts per order!), `dispute` (freezes pool → `DISPUTED`), `rate` (only `CONFIRMED_RECEIVED` or `DEFAULTED_REFUNDED` orders), Admin `process-expiry` (on-demand!), and Admin `resolve-dispute` (`REFUND_AND_STRIKE` auto-bans at 2 strikes!).
- [ ] Mount Goodness's `create_payments_router(...)` in `backend/main.py` and test full lifecycle with `MockNovacClient` in `pytest`.

### D5 — Live Hosting (Render/Railway), Integration & Hardening
**Branch:** `feat/d5-deploy-qa`
- [ ] Deploy FastAPI to **Render / Railway** over `https://` connected to Neon/Supabase Postgres.
- [ ] Set live env vars (`DATABASE_URL`, `JWT_SECRET`, `GEMINI_API_KEY`, `FRONTEND_URL`, plus Goodness's Novac Test keys).
- [ ] Share live backend HTTPS URL with Peace (`VITE_API_BASE_URL`) and Goodness (for Novac Dashboard webhook URL `https://<api>/api/payments/webhooks/novac`).
- [ ] Verify `/health`, Swagger `/docs`, CORS with Vercel, and run full end-to-end payment + webhook + pickup + payout + refund QA with Goodness & Peace.
