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

### D1 — Postgres DB, 8-Table Schema, Seeder & FastAPI Shell *(Completed)*
**Branch:** `feat/d1-d5-backend` (merged to `main`)
- [x] Provisioned free **Neon** PostgreSQL 16 DB (`AWS Europe Central 1 — Frankfurt`, project `late-base-38450363`) and verified live connection + `ON CONFLICT` + restart idempotency.
- [x] Implemented `backend/config.py`, `backend/database.py` (sanitizes `DATABASE_URL` to `postgresql+asyncpg://`, strips unsupported libpq params, sets `statement_cache_size=0` and `prepared_statement_cache_size=0` for Neon `-pooler`, preserves `verify-full`/`verify-ca` SSL, serializes `init_db` DDL via `pg_advisory_xact_lock`, and idempotently backfills columns/indexes including `users.auth_provider`), `backend/models.py` (8 tables, `RESTRICT` financial FKs, composite indexes, and `CHECK` constraints).
- [x] Wrote `backend/seed.py` using **deterministic `uuid.uuid5`** IDs (3 Judge Sandbox users, 3 verified OAU suppliers, 1 pending supplier, 6 supply pools including `DISPUTED` eggs & ₦200 live Novac micro-pool, 3 demand pools, and real CC/Unsplash product photos in `frontend/public/images/`).
- [x] Scaffolded `backend/main.py` with lazy cached app factory (`--factory`), CORS, `GET /`, `GET /health` (`SELECT 1` DB check), and fail-closed live-key kill switch.

### D2 — OAU Student Auth (Google SSO + OTP), Judge Sandbox, Suppliers & Admin Moderation *(Completed)*
**Branch:** `feat/d1-d5-backend` (merged to `main`)
- [x] Implemented **OAU Google Workspace SSO** (`GET /api/auth/config` + `POST /api/auth/student/google`): verifies Google ID token via `oauth2.googleapis.com/tokeninfo`, strictly enforces `hd == "student.oauife.edu.ng"` & `email_verified == true`, supports returning 1-click sign-in and 1-time matric onboarding (`needs_matric: true`), and activates automatically on `StudentAuthForm.jsx` whenever `GOOGLE_CLIENT_ID` is set on Render.
- [x] Implemented `POST /api/auth/student/request-otp` & `verify-otp` with dual-bucket rate limits (`20/min` IP via rightmost `X-Forwarded-For` + `5/min` email), HMAC-SHA256 hashed 6-digit OTPs (5-min TTL, wiped after 5 wrong tries, atomic single-use consumption), and **unverified matric anti-squatting** (expired OTP holds are automatically released; Google-verified OAU students immediately reclaim unverified squatters; verified accounts lock `matric_no` 1-to-1).
- [x] Implemented `POST /api/auth/sandbox-login` (`STUDENT | SUPPLIER | ADMIN`, hard-blocked when `ENABLE_SANDBOX_LOGIN=false` or live Novac keys are configured) and `GET /api/auth/me` using short-lived auth DB sessions (zero `IDLE IN TRANSACTION` pool self-deadlocks).
- [x] **Role Gate Rule (`STUDENT_VENDOR`):** Supplier routes gated on `actor.supplier_status == "VERIFIED"`; checkout gated on `actor.role == "STUDENT" or bool(actor.matric_no)` (blocking non-student `CAMPUS_VENDOR`/`ADMIN` and self-purchases).
- [x] Implemented `POST /api/suppliers/apply` (releases DB txn before `NovacGatewayPort.verify_bank_account`, re-checks canonicalized blacklist post-Novac, unique active bank account index, plus order-insensitive **NIBSS ↔ account name-match scoring** surfaced in Admin overview).
- [x] Implemented `GET /api/suppliers/top`, `GET /api/suppliers/{id}`, `GET /api/suppliers/me/dashboard`, and Admin `approve` (re-checks blacklist), `ban` (revokes live JWT via `is_banned` + blacklists `BANK_ACCOUNT`, normalized `PHONE`, `EMAIL`, `MATRIC`), `reset-pickup-lock`, and `reconcile-payout`.

### D3 — Deterministic-First AI Auto-Sorter, Demand Pools & Supply Pools *(Completed)*
**Branch:** `feat/d1-d5-backend` (merged to `main`)
- [x] Built `backend/services/ai_sorter.py`: word-boundary deterministic catalog normalizer FIRST + live **Gemini (`gemini-3.1-flash-lite`)** structured JSON extraction with timeout and seamless fallback (verified live returning `ai_source: "GEMINI"` on novel items).
- [x] Implemented `POST /api/demand-pools/requests` (Postgres `INSERT ... ON CONFLICT (normalized_item_key) WHERE status = 'OPEN' DO UPDATE`, cross-matches verified suppliers' active pools, skips holding open DB txn across Gemini HTTP I/O).
- [x] Implemented `GET/POST /api/supply-pools` (O(1) batch serialization + pagination, skips Gemini on claimed `demand_pool_id`, title-first classification, masks `escrow_ledger[*].external_ref`).
- [x] Built actor-scoped `allowed_actions` helper matching `docs/shared/02-api-contracts.md`.

### D4 — Atomic Escrow Bridge (`PaymentDomainPort`), Pickup Codes, Disputes & Ratings *(Completed)*
**Branch:** `feat/d1-d5-backend` (merged to `main`)
- [x] Implemented `backend/services/payment_bridge.py` with atomic conditional SQL guards, exact integer kobo fee math `(principal * 2) // 100`, currency + amount equality assertions, savepoint-isolated unique pickup codes (`OAU-XXXX`), self-hold replacement, `OVERBOOKED_REFUND_PENDING` auto-refund (without stranding `REFUND_IN_PROGRESS` on retry), `IN_PROGRESS` payout lock guard + `408` ambiguity preservation + Admin `reconcile-payout`, and `PARTIAL_CONFIRMED_HOLD` ledger reconciliation.
- [x] Implemented `mark-ready`, `confirm-pickup` (locks at 10 wrong attempts + Admin `reset-pickup-lock` with `ADMIN_OVERRIDE` audit log), `dispute`, `rate`, Admin `process-expiry` & `resolve-dispute`.
- [x] Mounted Goodness's `create_payments_router(...)` in `backend/main.py` and verified all adversarial regressions in `pytest`.

### D5 — Live Hosting (Render + Neon), Integration & Hardening *(Completed)*
**Branch:** `feat/d1-d5-backend` (merged to `main`)
- [x] Deployed FastAPI to **Render** (`region: frankfurt`) at **`https://oau-bulkbuy-api.onrender.com`** connected to **Neon PostgreSQL 16** (Frankfurt).
- [x] Configured live env vars (`DATABASE_URL`, `JWT_SECRET`, `GEMINI_API_KEY`, Novac Test keys, `FRONTEND_URL`, `CORS_ORIGINS`, `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT=true`) and set Novac **Test Webhook URL** to `https://oau-bulkbuy-api.onrender.com/api/payments/webhooks/novac`.
- [x] Verified `/health` (`db_dialect: postgresql`, `novac_mode: test`), Swagger `/docs`, 270 live Novac banks, live NIBSS account verify, live Novac checkout URL, live Gemini AI sorting, and full live frontend QA against Peace's React app with zero CORS/API/JS errors.
- [ ] **Render Cold-Start Shield:** Set up a free 5-minute **UptimeRobot** ping on `GET https://<api>/health` for Dec 15–17 so Render free tier never sleeps through a Novac webhook (3×5s retry window) or judge test!
