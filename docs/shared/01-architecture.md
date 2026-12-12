# 01 — System Architecture, Hardened Schema & Escrow Invariants

> **Status:** FROZEN (`schema_version: 1.0.1` — Post-Audit Hardened)  
> **Rule:** Changes require an entry in [`docs/requests.md`](../requests.md) approved by affected owners.

---

## 1. High-Level Architecture & Strict Dependency Inversion

```mermaid
flowchart LR
    FE["Peace: frontend/<br/>Vite + React (Vercel)"]
    BE["Taiwo: backend/<br/>FastAPI + SQLAlchemy (Render/Railway)"]
    PAY["Goodness: payments/<br/>httpx + APIRouter (Zero SQLAlchemy!)"]
    DB[("PostgreSQL<br/>Neon / Supabase")]
    AI["Gemini Flash<br/>(2.5s timeout + fallback)"]
    NOVAC["Novac Payment API<br/>api.novacpayment.com"]

    FE <-->|"REST JSON (snake_case, *_kobo, allowed_actions)"| BE
    BE <-->|"SQLAlchemy Async"| DB
    BE <-->|"AI Auto-Sort"| AI
    BE -->|"mounts router & injects SQLAlchemyPaymentBridge"| PAY
    PAY -.->|"calls PaymentDomainPort Protocol ONLY"| BE
    PAY <-->|"Checkout, Verify, Banks, Transfers, Refunds"| NOVAC
    NOVAC -->|"POST /api/payments/webhooks/novac (Trigger ONLY)"| PAY
```

### Why `payments/` Never Imports `backend/`
- `payments/contracts.py` defines pure Pydantic DTOs and a Python `Protocol` (`PaymentDomainPort`).
- **Goodness** builds and tests all 6 Novac flows + webhook idempotency using a 20-line in-memory `FakePaymentDomainPort` — zero Postgres or SQLAlchemy required.
- **Taiwo** implements `SQLAlchemyPaymentBridge` in `backend/services/payment_bridge.py` and mounts `create_payments_router(novac, domain_port, auth_dep)` in `backend/main.py` — and tests the entire escrow state machine using `MockNovacClient`.

---

## 2. Hardened PostgreSQL Schema (8 Core Tables — Neon / Supabase Day 1)

All money fields are **`BIGINT` in integer kobo** (`₦12,500` = `1250000`). All timestamps are timezone-aware **`TIMESTAMPTZ` (UTC)**.

```sql
-- 1. users (Students, Suppliers, Admins)
--    email: UNIQUE NOT NULL (enforced @student.oauife.edu.ng for role='STUDENT')
--    matric_no: UNIQUE NULL (regex ^[A-Z]{2,4}/\d{4}/\d{3,4}$)
--    otp_hash: TEXT NULL, otp_expires_at: TIMESTAMPTZ NULL
--    role: 'STUDENT' | 'SUPPLIER' | 'ADMIN'
--    is_verified: BOOLEAN DEFAULT FALSE

-- 2. suppliers
--    id (UUID PK), user_id (UUID UNIQUE FK -> users.id)
--    supplier_type: 'STUDENT_VENDOR' | 'CAMPUS_VENDOR'
--    business_name, whatsapp_phone, campus_landmark (TEXT NOT NULL)
--    bank_code, bank_name, account_number, verified_account_name (TEXT NOT NULL) -- LOCKED via Novac
--    status: 'PENDING_APPROVAL' | 'VERIFIED' | 'BANNED'
--    strikes_count: INT DEFAULT 0
--    approved_at: TIMESTAMPTZ NULL

-- 3. banned_identifiers (Anti-Alt-Account Blacklist)
--    id (UUID PK)
--    identifier_type: 'BANK_ACCOUNT' | 'PHONE' | 'EMAIL' | 'MATRIC'
--    identifier_value (TEXT NOT NULL) -- e.g. "044:0123456789" for BANK_ACCOUNT
--    reason (TEXT), created_at (TIMESTAMPTZ)
--    UNIQUE (identifier_type, identifier_value)

-- 4. demand_pools (AI-clustered student wishlists)
--    id (UUID PK)
--    normalized_item_key (TEXT NOT NULL) -- e.g. "rice_50kg_bag"
--    category (TEXT NOT NULL)
--    display_title (TEXT NOT NULL)
--    request_count (INT DEFAULT 1)
--    avg_target_price_kobo (BIGINT NOT NULL)
--    status: 'OPEN' | 'CONVERTED_TO_SUPPLY'
--    converted_supply_pool_id (UUID NULL FK -> supply_pools.id)
--    UNIQUE (normalized_item_key) WHERE status = 'OPEN'  -- Postgres partial unique index

-- 5. demand_requests (Individual student item uploads)
--    id (UUID PK)
--    demand_pool_id (UUID FK -> demand_pools.id)
--    student_id (UUID FK -> users.id)
--    raw_item_text (TEXT NOT NULL)
--    quantity (INT DEFAULT 1), target_price_kobo (BIGINT NOT NULL)
--    ai_source: 'GEMINI' | 'FALLBACK'
--    created_at (TIMESTAMPTZ)

-- 6. supply_pools (Escrowed bulk deals)
--    id (UUID PK)
--    supplier_id (UUID FK -> suppliers.id)
--    title, description, category, normalized_item_key, image_url (TEXT)
--    pickup_location, pickup_window (TEXT NOT NULL)
--    solo_price_kobo (BIGINT NOT NULL)
--    slot_price_kobo (BIGINT NOT NULL)     -- CHECK (slot_price_kobo > 0 AND slot_price_kobo < solo_price_kobo)
--    min_slots (INT NOT NULL), max_slots (INT NOT NULL) -- CHECK (min_slots >= 1 AND min_slots <= max_slots)
--    paid_slots (INT DEFAULT 0 NOT NULL)   -- CHECK (paid_slots >= 0 AND paid_slots <= max_slots)
--    confirmed_slots (INT DEFAULT 0 NOT NULL)  -- incremented by order.quantity on pickup confirm
--    disputed_slots (INT DEFAULT 0 NOT NULL)   -- incremented/decremented by order.quantity on dispute
--    status: 'FUNDING' | 'ESCROWED_LOCKED' | 'READY_FOR_PICKUP' | 'SETTLED'
--            | 'DISPUTED' | 'EXPIRED_REFUNDED' | 'DEFAULTED_REFUNDED'
--    payout_status: 'NONE' | 'IN_PROGRESS' | 'SUCCEEDED' | 'FAILED_RETRYABLE' (DEFAULT 'NONE')
--    payout_reference (TEXT UNIQUE NULL)   -- Deterministic idempotency key: PO-{pool_id[:12]}
--    payout_amount_kobo (BIGINT DEFAULT 0)
--    failed_pickup_attempts (INT DEFAULT 0 NOT NULL) -- Lock code verification at >= 10 until Admin resets
--    funding_deadline (TIMESTAMPTZ NOT NULL)
--    created_at (TIMESTAMPTZ)

-- 7. slot_orders (1 row per student checkout attempt)
--    id (UUID PK)
--    supply_pool_id (UUID FK -> supply_pools.id)
--    student_id (UUID FK -> users.id)
--    quantity (INT DEFAULT 1 NOT NULL)
--    unit_price_kobo (BIGINT NOT NULL)
--    fee_kobo (BIGINT NOT NULL)            -- Buyer checkout/escrow fee so principal stays 100% whole
--    total_paid_kobo (BIGINT NOT NULL)     -- (unit_price_kobo * quantity) + fee_kobo
--    novac_reference (TEXT UNIQUE NOT NULL)     -- Generated BEFORE calling Novac (16-50 chars)
--    novac_transaction_id (TEXT UNIQUE NULL)    -- Returned by Novac verify
--    status: 'PENDING_PAYMENT' | 'PAID_IN_ESCROW' | 'CONFIRMED_RECEIVED'
--            | 'DISPUTED' | 'OVERBOOKED_REFUND_PENDING' | 'REFUND_PENDING'
--            | 'REFUNDED' | 'EXPIRED_UNPAID'
--    pickup_code (TEXT NULL)               -- 6-char alphanumeric e.g. OAU-7K4M (set ONLY on PAID_IN_ESCROW)
--    UNIQUE (supply_pool_id, pickup_code) WHERE pickup_code IS NOT NULL
--    refund_reference (TEXT UNIQUE NULL)   -- Deterministic idempotency key: RF-{order_id[:12]}
--    dispute_reason (TEXT NULL)
--    hold_expires_at (TIMESTAMPTZ NOT NULL) -- now + 15 minutes
--    paid_at, confirmed_at, refunded_at (TIMESTAMPTZ NULL)

-- 8. supplier_ratings & escrow_ledger_events
--    supplier_ratings: id, supply_pool_id, slot_order_id (UNIQUE FK), supplier_id, student_id,
--                      stars (INT CHECK 1..5), comment (TEXT), created_at (TIMESTAMPTZ)
--    escrow_ledger_events: id, supply_pool_id, slot_order_id (NULL),
--                          event_type ('CREDIT_ESCROW' | 'PAYOUT_SUPPLIER' | 'REFUND_BUYER'
--                                      | 'OVERBOOK_REFUND' | 'AMOUNT_MISMATCH'
--                                      | 'DISPUTE_FREEZE' | 'ADMIN_OVERRIDE'),
--                          amount_kobo (BIGINT), external_ref (TEXT),
--                          idempotency_key (TEXT UNIQUE NOT NULL), metadata_json (JSONB), created_at
```

---

## 3. Separate State Machines (Never Mix Pool & Order States!)

### A. `SupplyPool.status`
```mermaid
stateDiagram-v2
    [*] --> FUNDING
    FUNDING --> ESCROWED_LOCKED : paid_slots >= min_slots (atomic)
    FUNDING --> EXPIRED_REFUNDED : deadline passed & paid_slots < min_slots (on-demand endpoint)
    ESCROWED_LOCKED --> READY_FOR_PICKUP : Supplier marks stock ready
    ESCROWED_LOCKED --> DISPUTED : Buyer/Admin flags supplier no-show
    READY_FOR_PICKUP --> SETTLED : confirmed/paid >= 0.70 (or 100% if <=2) & 0 disputes -> 1 Novac Transfer
    READY_FOR_PICKUP --> DISPUTED : Paid buyer clicks Report Issue before confirming
    DISPUTED --> SETTLED : Admin resolves in supplier favor -> Novac Transfer
    DISPUTED --> DEFAULTED_REFUNDED : Admin confirms default -> Novac Refunds + Strike/Ban
```

### B. `SlotOrder.status`
- `PENDING_PAYMENT` → `PAID_IN_ESCROW` *(atomic `WHERE status='PENDING_PAYMENT'`, sets `pickup_code`)*
- `PENDING_PAYMENT` → `EXPIRED_UNPAID` *(if unpaid past `hold_expires_at`)*
- `PENDING_PAYMENT` → `OVERBOOKED_REFUND_PENDING` → `REFUNDED` *(if late payment arrives after pool filled)*
- `PAID_IN_ESCROW` → `CONFIRMED_RECEIVED` *(supplier enters student's 6-char pickup code)*
- `PAID_IN_ESCROW` → `DISPUTED` *(buyer clicks Report Issue before sharing code)*
- `PAID_IN_ESCROW` / `DISPUTED` → `REFUND_PENDING` → `REFUNDED` *(pool expiry or supplier default)*

---

## 4. Non-Negotiable Fintech Concurrency & Money Invariants

1. **Atomic Payment Confirmation + Amount Check (Kills Webhook/Redirect Race & Replay):**
   - **Mandatory Amount Assertion BEFORE Updating State:** Verify `result.amount_kobo == order.total_paid_kobo`. On mismatch, write an `AMOUNT_MISMATCH` row to `escrow_ledger_events` and raise `NOVAC_API_ERROR` — never credit a short-paid slot.
   - **Mandatory Ownership Check on `/verify/{ref}`:** When called with an `actor` (non-webhook), enforce `order.student_id == actor.user_id or actor.role == 'ADMIN'` before returning `pickup_code` (`403 FORBIDDEN` otherwise). Mask `external_ref` in public `escrow_ledger` responses (`OAU-RICE-***3D4E`).
   ```sql
   UPDATE slot_orders
   SET status = 'PAID_IN_ESCROW',
       paid_at = NOW(),
       novac_transaction_id = :txn_id,
       pickup_code = :pickup_code
   WHERE novac_reference = :ref AND status = 'PENDING_PAYMENT';
   ```
   - Only when `rowcount == 1` do we attempt the atomic pool slot increment:
   ```sql
   UPDATE supply_pools
   SET paid_slots = paid_slots + :qty,
       status = CASE WHEN paid_slots + :qty >= min_slots AND status = 'FUNDING'
                     THEN 'ESCROWED_LOCKED' ELSE status END
   WHERE id = :pool_id AND paid_slots + :qty <= max_slots;
   ```
   - If the pool `UPDATE` returns `rowcount == 0` (late payment after hold expiry filled the pool), transition the order to `OVERBOOKED_REFUND_PENDING` and immediately return a `RefundInstruction` (`target_pool_status=None`) so the router fires `POST /api/v1/refund`.
2. **Reservation Hold Gate & Rollback on Checkout Initiate:**
   - Before calling Novac `POST /api/v1/initiate`, verify `paid_slots + active_unexpired_pending_qty + requested_qty <= max_slots` (where active holds have `status = 'PENDING_PAYMENT' AND hold_expires_at > NOW()`).
   - If `novac.initiate_checkout()` raises an error, the router MUST call `domain_port.release_failed_checkout_hold(order_id, reason)` so the 15-minute hold is immediately released (`EXPIRED_UNPAID`).
3. **Transparent Fee Math (Prevents Transfer Balance Shortfall):**
   - `principal_kobo = unit_price_kobo * quantity`
   - `fee_kobo = max(10000, int(principal_kobo * 0.02))` *(2% min ₦100 checkout & escrow fee paid transparently by buyer)*
   - `total_paid_kobo = principal_kobo + fee_kobo`
   - Supplier payout = `sum(unit_price_kobo * quantity)` of **confirmed** slots (or all paid slots if Admin resolves a dispute in supplier favor), strictly `<=` net principal in escrow.
4. **Single-Tranche Retry-Safe Payout (Supports Both Normal Release & Admin Dispute Override):**
   - Lock the payout atomically BEFORE calling `POST /api/v1/transfers`:
   ```sql
   UPDATE supply_pools
   SET payout_status = 'IN_PROGRESS',
       payout_reference = COALESCE(payout_reference, :ref),
       payout_amount_kobo = :amt
   WHERE id = :id
     AND (status = 'READY_FOR_PICKUP' OR (status = 'DISPUTED' AND :is_admin = TRUE))
     AND payout_status IN ('NONE', 'FAILED_RETRYABLE');
   ```
   - `record_payout_result` sets `status = 'SETTLED', payout_status = 'SUCCEEDED'` strictly when `result.success == True`, or `payout_status = 'FAILED_RETRYABLE'` on definite provider rejection (`result.success == False`) so retries reuse the **exact same** `payout_reference`.
5. **Webhook as Trigger, Verify as Truth:**
   - Read right-most proxy-appended client IP (logging mismatches against `18.233.137.110`), extract `transactionReference`, and **always verify server-to-server** via `GET /api/v1/checkout/{ref}/verify` before touching escrow state.
6. **Zero Background Daemons (Render Free Tier Safe):**
   - No Celery/APScheduler. Expiry checks run lazily on `GET /api/supply-pools/{id}` and explicitly via `POST /api/admin/pools/{id}/process-expiry`.
7. **Deterministic-First AI Auto-Sorter:**
   - Build a fast Python synonym/keyword normalizer first (`rice / mama gold / bag of rice -> rice_50kg_bag | Foodstuffs & Groceries`). Wrap Gemini Flash JSON call on top with `timeout=2.5s`; on any error/timeout, fall back cleanly with `ai_source = "FALLBACK"`.
8. **Batch Refund Convergence (Partial-Failure Safe):**
   - All pool refund entry points (`process-expiry`, `resolve-dispute`, `refund-all`) share one helper: `prepare_pool_refunds` transitions eligible `PAID_IN_ESCROW | DISPUTED` orders to `REFUND_PENDING` (and also returns already-`REFUND_PENDING` orders on retry) WITHOUT prematurely closing the pool.
   - `record_refund_result(result)` marks each succeeded order `REFUNDED` and flips `supply_pools.status` to `result.target_pool_status` (`EXPIRED_REFUNDED` or `DEFAULTED_REFUNDED`) **only when 0 orders remain in `PAID_IN_ESCROW | DISPUTED | REFUND_PENDING`**.
