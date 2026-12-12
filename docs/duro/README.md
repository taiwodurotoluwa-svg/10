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
- [ ] Implement `backend/config.py`, `backend/database.py` (**sanitize `DATABASE_URL`**: rewrite `postgresql://` → `postgresql+asyncpg://`, strip `sslmode` & `channel_binding` query params that crash `asyncpg`, and pass `connect_args={"ssl": "require"}` for remote hosts!), `backend/models.py` (exact 8 tables + `disputed_slots`, `payout_status`, `failed_pickup_attempts` on `supply_pools` + `UNIQUE(supply_pool_id, pickup_code) WHERE pickup_code IS NOT NULL` on `slot_orders` + partial unique index `UNIQUE(normalized_item_key) WHERE status='OPEN'` on `demand_pools`).
- [ ] Write `backend/seed.py` using **deterministic `uuid.uuid5`** IDs so re-running `seed.py` is 100% idempotent (populating 3 Judge Sandbox users, 3 verified OAU suppliers, 3 active Supply Pools + 1 `DISPUTED` pool, 3 Demand Pools, and 1 Pending Supplier).
- [ ] Scaffold `backend/main.py` with comma-separated `CORS_ORIGINS` (localhost + Vercel preview/prod) and `GET /health`.
- **Acceptance:** `uvicorn backend.main:app --reload` boots cleanly, tables migrate on Postgres, `/health` returns `{"ok": true}` and `/docs` loads cleanly.

### D2 — OAU Student Auth, Judge Sandbox, Suppliers & Admin Moderation
**Branch:** `feat/d2-auth-suppliers`
- [ ] Implement `POST /api/auth/student/request-otp` & `verify-otp`:
  - Strictly enforce `@student.oauife.edu.ng` email domain (`INVALID_OAU_EMAIL` otherwise).
  - Strictly enforce OAU matric regex `^[A-Z]{2,4}/\d{4}/\d{3,4}$` (`INVALID_MATRIC_FORMAT` otherwise).
  - Check `banned_identifiers` (`IDENTIFIER_BANNED`).
  - Store SHA-256 hashed 6-digit OTP w/ 5-min TTL (`demo_otp_hint` returned when `SANDBOX_SHOW_OTP_HINT=true`).
- [ ] Implement `POST /api/auth/sandbox-login` (`STUDENT | SUPPLIER | ADMIN`) and `GET /api/auth/me`. Ensure `get_current_actor` returns `payments.contracts.AuthenticatedActor` (including `matric_no`, `supplier_id`, `supplier_status`).
- [ ] **Role Gate Rule (Supports `STUDENT_VENDOR`!):** Gate supplier creation/pickup routes on `actor.supplier_id is not None and actor.supplier_status == "VERIFIED"` (NOT exclusively `role == "SUPPLIER"`), and allow checkout when `actor.role == "STUDENT"` or `actor.matric_no` is set.
- [ ] Implement `POST /api/suppliers/apply` (calls injected `NovacGatewayPort.verify_bank_account`, checks `banned_identifiers`, locks verified bank details, saves `PENDING_APPROVAL`).
- [ ] Implement `GET /api/suppliers/top`, `GET /api/suppliers/{id}`, `GET /api/suppliers/me/dashboard`, and Admin `approve` / `ban` (blacklisting `BANK_ACCOUNT`, `PHONE`, `EMAIL`, `MATRIC` — works on both pending and verified suppliers).

### D3 — Deterministic-First AI Auto-Sorter, Demand Pools & Supply Pools
**Branch:** `feat/d3-ai-pools`
- [ ] Build `backend/services/ai_sorter.py`:
  1. **Deterministic normalizer FIRST** (covers OAU staples: rice, garri, indomie/noodles, eggs, oil, lab coat, drawing board, textbook, cooking gas, power bank, Lagos/Ibadan bus → canonical `normalized_item_key` + `category`).
  2. Wrap **Gemini Flash** structured JSON extraction on top with `asyncio.wait_for(..., timeout=2.5)`. On any error/timeout, fall back seamlessly (`ai_source = "FALLBACK"`).
- [ ] Implement `POST /api/demand-pools/requests` (auto-sorts item, queries active `FUNDING` Supply Pools for matching `normalized_item_key`, upserts open `DemandPool` atomically using Postgres `INSERT ... ON CONFLICT (normalized_item_key) WHERE status = 'OPEN' DO UPDATE`, returns `matched_supply_pools[]`).
- [ ] Implement `GET/POST /api/supply-pools` (auto-sorts supplier uploads, supports claiming a `demand_pool_id` to mark it `CONVERTED_TO_SUPPLY`, **masks `escrow_ledger[*].external_ref`** as `OAU-RICE-***3D4E`!).
- [ ] Build actor-scoped `allowed_actions` helper so every Supply Pool and Order response matches `docs/shared/02-api-contracts.md`.

### D4 — Atomic Escrow Bridge (`PaymentDomainPort`), Pickup Codes, Disputes & Ratings
**Branch:** `feat/d4-escrow-bridge`
- [ ] Implement `backend/services/payment_bridge.py` fulfilling `payments.contracts.PaymentDomainPort`:
  - `reserve_slot_for_checkout`: enforces `paid_slots + active_unexpired_holds + qty <= max_slots`, calculates `fee_kobo = max(10000, int(principal_kobo * 0.02))`, splits `full_name` safely for single-word names (`parts = name.strip().split(" ", 1); first, last = parts[0], parts[1] if len(parts) > 1 else parts[0]`), sets clean `redirect_url = f"{FRONTEND_URL}/payment/callback"` (no `?`), and creates `PENDING_PAYMENT` order with `hold_expires_at = now + 15m` and unique `novac_reference`.
  - `release_failed_checkout_hold`: flips `PENDING_PAYMENT → EXPIRED_UNPAID` if `novac.initiate_checkout()` raises.
  - `mark_payment_verified(result, actor=None)`:
    1. If `actor` is provided (`/verify/{ref}`), enforce `order.student_id == actor.user_id or actor.role == 'ADMIN'` (`403 FORBIDDEN` otherwise — stops pickup-code theft!).
    2. **Assert `result.amount_kobo == order.total_paid_kobo`** (on mismatch, log `AMOUNT_MISMATCH` ledger event and raise `NOVAC_API_ERROR`).
    3. **Atomic conditional SQL `UPDATE`** (`WHERE novac_reference = :ref AND status = 'PENDING_PAYMENT'`), generates unique 6-char alphanumeric `pickup_code` (`OAU-XXXX`, omitting `0/O/1/I`), atomically increments `supply_pools.paid_slots` (`WHERE paid_slots + qty <= max_slots`), transitions `FUNDING → ESCROWED_LOCKED` when `paid_slots >= min_slots`, or returns `RefundInstruction(supply_pool_id=..., target_pool_status=None)` (`OVERBOOKED_REFUND_PENDING`) if late payment overbooked!
  - `prepare_pool_payout`: allows `READY_FOR_PICKUP` (owning verified supplier or Admin, when `confirmed/paid >= 0.70` or `100%` if `<=2` and `disputed_slots == 0`) OR `DISPUTED` (Admin only!), atomically sets `payout_status = 'IN_PROGRESS', payout_reference = COALESCE(payout_reference, :ref)` where `payout_status IN ('NONE', 'FAILED_RETRYABLE')`. `record_payout_result` sets `status='SETTLED', payout_status='SUCCEEDED'` ONLY on `result.success == True` (otherwise `'FAILED_RETRYABLE'`).
  - `prepare_pool_refunds` & `record_refund_result(result)`: marks eligible orders `REFUND_PENDING` (and re-selects `REFUND_PENDING` on retry!) WITHOUT prematurely closing the pool; `record_refund_result` marks each order `REFUNDED` and flips `supply_pools.status` to `result.target_pool_status` only when 0 orders remain in `PAID_IN_ESCROW | DISPUTED | REFUND_PENDING`.
- [ ] Implement `mark-ready`, `confirm-pickup` (`confirmed_slots += order.quantity`; increments `supply_pools.failed_pickup_attempts` on wrong code, locks at `>= 10`), `dispute` (`disputed_slots += order.quantity`, freezes pool → `DISPUTED`), `rate` (`order.status == 'CONFIRMED_RECEIVED' OR (pool.status == 'DEFAULTED_REFUNDED' AND order.paid_at IS NOT NULL)`), Admin `process-expiry` & `resolve-dispute` calling the **same shared payout/refund orchestration helper** as `payments/router.py`!
- [ ] Mount Goodness's `create_payments_router(...)` in `backend/main.py` and test full lifecycle with `MockNovacClient` in `pytest`.

### D5 — Live Hosting (Render/Railway), Integration & Hardening
**Branch:** `feat/d5-deploy-qa`
- [ ] Deploy FastAPI to **Render / Railway** over `https://` connected to Neon/Supabase Postgres.
- [ ] Set live env vars (`DATABASE_URL`, `JWT_SECRET`, `GEMINI_API_KEY`, `FRONTEND_URL`, plus Goodness's Novac Test keys).
- [ ] Share live backend HTTPS URL with Peace (`VITE_API_BASE_URL`) and Goodness (for Novac Dashboard webhook URL `https://<api>/api/payments/webhooks/novac`).
- [ ] Verify `/health`, Swagger `/docs`, CORS with Vercel, and run full end-to-end payment + webhook + pickup + payout + refund QA with Goodness & Peace.
- [ ] **Render Cold-Start Shield:** Set up a free 5-minute **UptimeRobot** ping on `GET https://<api>/health` for Dec 15–17 so Render free tier never sleeps through a Novac webhook (3×5s retry window) or judge test!
