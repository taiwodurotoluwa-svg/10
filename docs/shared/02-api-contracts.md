# 02 — Frozen API Contracts (`schema_version: 1.0.1`)

> **Single Source of Truth:** All three developers (`frontend/`, `backend/`, `payments/`) implement this exact contract.  
> **Conventions:** All JSON keys are `snake_case`. All money fields end in `_kobo` (`integer`, e.g., `1250000` = `₦12,500`). All timestamps are ISO-8601 UTC strings.  
> **Actor-Scoped Actions:** Every `allowed_actions` object is computed server-side for the **currently authenticated actor** (`user_id`, `role`, `supplier_id`, `supplier_status`). Peace binds buttons directly to `allowed_actions.*`.

---

## 0. Standard Envelope, Fee Formula & Errors

### Success Response
```json
{
  "ok": true,
  "data": { }
}
```

### Error Response
```json
{
  "ok": false,
  "error": {
    "code": "INVALID_OAU_EMAIL",
    "message": "Only official @student.oauife.edu.ng emails are allowed for student accounts."
  }
}
```

Standard error codes:
`INVALID_OAU_EMAIL` · `INVALID_MATRIC_FORMAT` · `IDENTIFIER_BANNED` · `OTP_INVALID_OR_EXPIRED` · `UNAUTHORIZED` · `FORBIDDEN` · `POOL_FULL` · `POOL_NOT_JOINABLE` · `INVALID_PICKUP_CODE` · `PICKUP_CODE_LOCKED` · `PAYOUT_NOT_ELIGIBLE` · `RATING_NOT_ALLOWED` · `NOVAC_API_ERROR` · `NOT_FOUND`

### Shared Checkout & Escrow Fee Formula (FE Preview == BE Charge)
- `principal_kobo = slot_price_kobo * quantity`
- `fee_kobo = max(10000, floor(principal_kobo * 0.02))` *(2% min ₦100)*
- `total_paid_kobo = principal_kobo + fee_kobo`
- Note: `SupplyPoolDetail.fee_kobo` gives the `quantity = 1` fee; for `quantity > 1`, frontend computes `Math.max(10000, Math.floor(slot_price_kobo * quantity * 0.02))`.

### Canonical Categories (Exact 5 Strings)
1. `Foodstuffs & Groceries`
2. `Academics & Lab Gear`
3. `Hostel & Utilities`
4. `Exam-Break Transport`
5. `Essentials`

### Auth Header
Authenticated routes accept `Authorization: Bearer <jwt_token>`.  
**Role Gate Rule (Supports `STUDENT_VENDOR`!):**
- Buying / requesting slots is allowed when `actor.role == "STUDENT"` OR `actor.matric_no` is present.
- Publishing Supply Pools / claiming Demand Pools / verifying pickup codes is gated on `actor.supplier_id is not None and actor.supplier_status == "VERIFIED"` (NOT exclusively `role == "SUPPLIER"`).

---

## 1. Auth & Judge Sandbox (`/api/auth`)

### `GET /api/auth/config`
Public capability discovery so the frontend activates `"Continue with OAU Google"` automatically whenever `GOOGLE_CLIENT_ID` is configured.
- **Response (`200`):**
  ```json
  {
    "ok": true,
    "data": {
      "allowed_email_domain": "student.oauife.edu.ng",
      "google_enabled": true,
      "google_client_id": "1234567890-xxx.apps.googleusercontent.com",
      "sandbox_login_enabled": true,
      "otp_hint_enabled": true
    }
  }
  ```

### `POST /api/auth/student/google` *(OAU Google Workspace SSO)*
Verifies a Google Identity Services ID token and strictly enforces `aud == GOOGLE_CLIENT_ID`, `email_verified == true`, and `hd == "student.oauife.edu.ng"`. Cryptographically verified students automatically reclaim any unverified OTP squatters holding their matric number.
- **Request:** `{ "credential": "<google_id_token>", "matric_no": "CSC/2023/045" }` *(`matric_no` optional on returning login; if omitted on first-time signup, returns `needs_matric: true` so UI prompts once.)*
- **Response (`200` — first-time without matric):** `{ "ok": true, "data": { "needs_matric": true, "email": "...", "full_name": "..." } }`
- **Response (`200` — verified):** `{ "ok": true, "data": { "needs_matric": false, "access_token": "...", "user": { ...UserSummary } } }`

### `POST /api/auth/student/request-otp`
Validates `@student.oauife.edu.ng` email + OAU matric (`^[A-Z]{2,4}/\d{4}/\d{3,4}$`) + checks `banned_identifiers`.
- **Request:**
  ```json
  {
    "email": "ada.okafor@student.oauife.edu.ng",
    "matric_no": "CSC/2023/045",
    "full_name": "Ada Okafor"
  }
  ```
- **Response (`200`):**
  ```json
  {
    "ok": true,
    "data": {
      "email": "ada.okafor@student.oauife.edu.ng",
      "expires_in_seconds": 300,
      "demo_otp_hint": "482910"
    }
  }
  ```
  *(`demo_otp_hint` is returned ONLY when `SANDBOX_SHOW_OTP_HINT=true`.)*

### `POST /api/auth/student/verify-otp`
- **Request:** `{ "email": "ada.okafor@student.oauife.edu.ng", "otp": "482910" }`
- **Response (`200`):** `{ "ok": true, "data": { "access_token": "...", "user": { ...UserSummary } } }`

### `POST /api/auth/sandbox-login` *(Judge 1-Click Role Switcher)*
- **Request:** `{ "role": "STUDENT" | "SUPPLIER" | "ADMIN" }`
- **Response (`200`):** `{ "ok": true, "data": { "access_token": "...", "user": { ...UserSummary } } }`

### `GET /api/auth/me`
Returns `{ "ok": true, "data": { ...UserSummary } }`.

```json
// UserSummary shape
{
  "id": "usr_student_01",
  "email": "ada.okafor@student.oauife.edu.ng",
  "matric_no": "CSC/2023/045",
  "full_name": "Ada Okafor",
  "role": "STUDENT",
  "is_verified": true,
  "auth_provider": "OTP",
  "supplier_id": null,
  "supplier_status": null
}
```

---

## 2. Supply Pools — Supplier Showcase (`/api/supply-pools`)

### `GET /api/supply-pools?category=&search=&status=`
- **Response (`200`):**
  ```json
  {
    "ok": true,
    "data": {
      "items": [ "...SupplyPoolDetail" ],
      "category_counts": {
        "Foodstuffs & Groceries": 2,
        "Academics & Lab Gear": 1
      }
    }
  }
  ```

### `GET /api/supply-pools/{pool_id}`
Returns `{ "ok": true, "data": { ...SupplyPoolDetail } }`.  
**Security Rule:** `escrow_ledger[*].external_ref` MUST be masked (e.g. `OAU-RICE-***3D4E`) so nobody can scrape another student's full Novac reference!

```json
// SupplyPoolDetail shape
{
  "id": "pool_rice_01",
  "title": "50kg Mama Gold Rice Split (10kg / slot)",
  "description": "Fresh 50kg bag split cleanly into 5 x 10kg measured packs. Inspect at pickup before sharing code.",
  "category": "Foodstuffs & Groceries",
  "normalized_item_key": "rice_50kg_bag",
  "image_url": "https://images.unsplash.com/photo-1586201375761-83865001e31c?auto=format&fit=crop&w=800&q=80",
  "pickup_location": "SUB Car Park (OAU Campus)",
  "pickup_window": "Ready within 24-48 hrs after pool fills",
  "solo_price_kobo": 1600000,
  "slot_price_kobo": 1250000,
  "fee_kobo": 25000,
  "savings_kobo": 350000,
  "savings_pct": 22,
  "min_slots": 5,
  "max_slots": 5,
  "paid_slots": 3,
  "confirmed_slots": 0,
  "disputed_slots": 0,
  "status": "FUNDING",
  "payout_status": "NONE",
  "funding_deadline": "2026-12-15T18:00:00Z",
  "payout_reference": null,
  "supplier": {
    "id": "sup_01",
    "business_name": "Mama Tobi Wholesale Provisions",
    "campus_landmark": "Mayfair Market / Campus Gate",
    "status": "VERIFIED",
    "bank_verified": true,
    "strikes_count": 0,
    "avg_rating": 4.9,
    "reviews_count": 18,
    "fulfilled_pools_count": 12,
    "fulfillment_rate_pct": 100,
    "total_units_sold": 86,
    "unique_students_served": 64
  },
  "allowed_actions": {
    "can_join": true,
    "can_mark_ready": false,
    "can_verify_pickup_code": false,
    "can_trigger_payout": false,
    "can_report_dispute": false,
    "can_rate_supplier": false,
    "can_simulate_expiry": false
  },
  "escrow_ledger": [
    {
      "id": "evt_01",
      "event_type": "CREDIT_ESCROW",
      "amount_kobo": 1250000,
      "external_ref": "OAU-RICE-***3D4E",
      "created_at": "2026-12-12T10:15:00Z"
    }
  ]
}
```

### `POST /api/supply-pools` *(Verified Supplier only: `supplier_status == "VERIFIED"`)*
AI auto-sorts `category` and `normalized_item_key` automatically from `title` + `description`. Optionally links `demand_pool_id` when claiming a Demand Pool.
- **Request:**
  ```json
  {
    "title": "50kg Mama Gold Rice Split (10kg / slot)",
    "description": "Measured 10kg packs from fresh 50kg wholesale bag.",
    "image_url": "",
    "pickup_location": "SUB Car Park",
    "pickup_window": "Ready within 24-48 hrs after pool fills",
    "solo_price_kobo": 1600000,
    "slot_price_kobo": 1250000,
    "min_slots": 5,
    "max_slots": 5,
    "funding_deadline_hours": 48,
    "demand_pool_id": null
  }
  ```
- **Response (`201`):** `{ "ok": true, "data": { ...SupplyPoolDetail, "ai_source": "GEMINI" } }`

### `POST /api/supply-pools/{pool_id}/mark-ready` *(Owning Verified Supplier, requires `ESCROWED_LOCKED`)*
Transitions pool `ESCROWED_LOCKED → READY_FOR_PICKUP`. Returns `{ "ok": true, "data": { ...SupplyPoolDetail } }`.

### `POST /api/supply-pools/{pool_id}/confirm-pickup` *(Owning Verified Supplier, requires `READY_FOR_PICKUP`)*
Increments `confirmed_slots += order.quantity`. Increments `supply_pools.failed_pickup_attempts` on invalid code (locks with `PICKUP_CODE_LOCKED` at `>= 10`).
- **Request:** `{ "pickup_code": "OAU-7K4M" }`
- **Response (`200`):**
  ```json
  {
    "ok": true,
    "data": {
      "slot_order_id": "ord_01",
      "student_name": "Ada Okafor",
      "student_matric_no": "CSC/2023/045",
      "quantity": 1,
      "confirmed_slots": 4,
      "paid_slots": 5,
      "payout_eligible": true,
      "pool_status": "READY_FOR_PICKUP"
    }
  }
  ```

---

## 3. Demand Pools & AI Auto-Sorter (`/api/demand-pools`)

### `GET /api/demand-pools?category=&status=OPEN`
- **Response (`200`):**
  ```json
  {
    "ok": true,
    "data": {
      "items": [
        {
          "id": "dem_indomie_01",
          "display_title": "Indomie Super Pack Cartons",
          "category": "Foodstuffs & Groceries",
          "normalized_item_key": "indomie_super_pack_carton",
          "request_count": 9,
          "avg_target_price_kobo": 1050000,
          "status": "OPEN",
          "converted_supply_pool_id": null,
          "sample_requests": [
            "Need 1 carton Indomie Super Pack around 10.5k",
            "Looking for bulk indomie carton split"
          ]
        }
      ]
    }
  }
  ```

### `POST /api/demand-pools/requests` *(Authenticated Student — ZERO location fields!)*
Runs AI Auto-Sorter (`Gemini Flash` w/ `4.5s` timeout → deterministic fallback), checks active `FUNDING` **Supply Pools** for an instant match, and upserts the open `DemandPool`.
- **Request:**
  ```json
  {
    "raw_item_text": "I want 10kg Mama Gold rice around 13k",
    "quantity": 1,
    "target_price_kobo": 1300000
  }
  ```
- **Response (`201`):**
  ```json
  {
    "ok": true,
    "data": {
      "request_id": "req_01",
      "ai_source": "GEMINI",
      "category": "Foodstuffs & Groceries",
      "normalized_item_key": "rice_50kg_bag",
      "demand_pool": { "...DemandPool" },
      "matched_supply_pools": [
        { "id": "pool_rice_01", "title": "50kg Mama Gold Rice Split (10kg / slot)", "slot_price_kobo": 1250000, "savings_pct": 22 }
      ]
    }
  }
  ```

---

## 4. Student Orders, Pickup Passes, Disputes & Ratings (`/api/orders`)

### `GET /api/orders/me` *(Authenticated Student)*
- **Response (`200`):** `{ "ok": true, "data": { "items": [ "...SlotOrderDetail" ] } }`

```json
// SlotOrderDetail shape (returned ONLY to owning student or ADMIN)
{
  "id": "ord_01",
  "supply_pool_id": "pool_labcoat_01",
  "pool_title": "Heavy Cotton Lab Coats (Bulk 10-Pack)",
  "pool_status": "READY_FOR_PICKUP",
  "pickup_location": "White House / Faculty of Science Front",
  "pickup_window": "Today 2:00 PM - 5:30 PM",
  "supplier_id": "sup_02",
  "supplier_name": "TechLab Campus Gear (CSC '26)",
  "quantity": 1,
  "unit_price_kobo": 520000,
  "fee_kobo": 10400,
  "total_paid_kobo": 530400,
  "novac_reference": "OAU-LABC-9A1B2C3D4E",
  "status": "PAID_IN_ESCROW",
  "pickup_code": "OAU-7K4M",
  "paid_at": "2026-12-11T16:35:00Z",
  "confirmed_at": null,
  "allowed_actions": {
    "can_report_dispute": true,
    "can_rate_supplier": false
  }
}
```

### `POST /api/orders/{order_id}/dispute` *(Owning Student, requires `PAID_IN_ESCROW`)*
Freezes pool payout (`supply_pool.status = 'DISPUTED'`, `slot_order.status = 'DISPUTED'`, `supply_pool.disputed_slots += order.quantity`).
- **Request:** `{ "reason": "Supplier did not show up at SUB Car Park during pickup window" }`
- **Response (`200`):** `{ "ok": true, "data": { ...SlotOrderDetail } }`

### `POST /api/orders/{order_id}/rate` *(Owning Student, requires `can_rate_supplier == true`)*
Allowed ONLY when:
`slot_order.status == 'CONFIRMED_RECEIVED' OR (supply_pool.status == 'DEFAULTED_REFUNDED' AND slot_order.paid_at IS NOT NULL)`  
AND no existing rating for `slot_order_id`.
- **Request:** `{ "stars": 5, "comment": "Exact 10kg measure and friendly pickup at SUB!" }`
- **Response (`201`):** `{ "ok": true, "data": { "id": "rat_01", "stars": 5, "supplier_avg_rating": 4.9 } }`

---

## 5. Suppliers & Analytics (`/api/suppliers`)

### `GET /api/suppliers/top`
- **Response (`200`):** `{ "ok": true, "data": { "items": [ "...SupplierSummary" ] } }`

### `GET /api/suppliers/{supplier_id}`
Public supplier profile: `{ "ok": true, "data": { ...SupplierSummary, "top_items_sold": [...], "reviews": [...] } }` *(does NOT expose private revenue)*.

### `GET /api/suppliers/me/dashboard` *(Authenticated Supplier)*
- **Response (`200`):**
  ```json
  {
    "ok": true,
    "data": {
      "supplier": { "...SupplierSummary" },
      "total_revenue_kobo": 14850000,
      "pending_escrow_kobo": 3750000,
      "owned_pools": [ "...SupplyPoolDetail" ]
    }
  }
  ```

### `POST /api/suppliers/apply` *(Authenticated User — live Novac Bank Verify)*
- **Request:**
  ```json
  {
    "supplier_type": "CAMPUS_VENDOR",
    "business_name": "Mama Tobi Wholesale Provisions",
    "whatsapp_phone": "08031234567",
    "campus_landmark": "Mayfair Market / Campus Gate",
    "matric_no": null,
    "bank_code": "044",
    "bank_name": "Access Bank",
    "account_number": "0123456789"
  }
  ```
  *(Backend verifies bank via `NovacGatewayPort.verify_bank_account`, checks `banned_identifiers`, locks `verified_account_name`, and saves `PENDING_APPROVAL`.)*

---

## 6. Admin Moderation & Escrow Controls (`/api/admin`)

- `GET /api/admin/overview`
  ```json
  {
    "ok": true,
    "data": {
      "pending_suppliers": [ "...PendingSupplier (includes owner_full_name, owner_email, owner_matric_no, owner_auth_provider, name_match)" ],
      "active_pools": [ "...SupplyPoolDetail" ],
      "disputed_pools": [ "...SupplyPoolDetail" ],
      "recent_ledger_events": [ "...EscrowLedgerEvent" ]
    }
  }
  ```
- `POST /api/admin/suppliers/{supplier_id}/approve` — Re-checks `banned_identifiers`, then flips `PENDING_APPROVAL → VERIFIED`.
- `POST /api/admin/suppliers/{supplier_id}/ban` — Body `{ "reason": "..." }` → Sets `BANNED` (works on both pending and verified suppliers), revokes live JWT, blacklists bank/phone/email/matric in `banned_identifiers`, and returns `affected_active_pool_ids[]` so Admin can trigger expiry/refund on open pools.
- `POST /api/admin/pools/{pool_id}/reset-pickup-lock` — Resets `failed_pickup_attempts` back to `0` after 10 wrong pickup guesses and writes an `ADMIN_OVERRIDE` ledger event.
- `POST /api/admin/pools/{pool_id}/reconcile-payout` — Body `{ "action": "MARK_SUCCEEDED" | "MARK_RETRYABLE", "note": "..." }` → Recovers a transfer frozen in `IN_PROGRESS` after an ambiguous `408`/5xx timeout and logs an `ADMIN_OVERRIDE` ledger event.
- `POST /api/admin/pools/{pool_id}/process-expiry` — On-demand expiry trigger → executes shared refund orchestration (`target_pool_status = "EXPIRED_REFUNDED"`).
- `POST /api/admin/pools/{pool_id}/resolve-dispute` — Body `{ "resolution": "REFUND_AND_STRIKE" | "RELEASE_TO_SUPPLIER", "note": "..." }` → executes shared refund (`DEFAULTED_REFUNDED` + strike/auto-ban at 2) OR shared payout (`RELEASE_TO_SUPPLIER`) orchestration.

---

## 7. Novac Payments & Webhooks (`/api/payments` — Owned by Goodness!)

Mounted by Taiwo in `backend/main.py` via `create_payments_router(novac, domain_port, auth_dep)`.

| Method | Route | Auth | Exact Response `data` Shape |
|---|---|---|---|
| `GET` | `/api/payments/banks` | Public | `[ { "bank_name": "Access Bank", "bank_code": "044" }, ... ]` |
| `POST` | `/api/payments/banks/verify` | Auth | `{ "bank_code": "044", "account_number": "0123456789", "verified_account_name": "ADEYEMI TOBI GRACE" }` |
| `POST` | `/api/payments/initiate` | Student | `{ "order_id": "...", "novac_reference": "...", "payment_redirect_url": "...", "principal_kobo": 1250000, "fee_kobo": 25000, "total_paid_kobo": 1275000 }` |
| `GET` | `/api/payments/verify/{reference}` | **Owner Student or Admin ONLY (`403` otherwise!)** | `{ ...SlotOrderDetail }` *(verified server-to-server + amount matched!)* |
| `POST` | `/api/payments/webhooks/novac` | Novac IP log + Server Verify | `{ "received": true }` — **always HTTP `200 OK`** |
| `POST` | `/api/payments/pools/{pool_id}/release` | Owning Verified Supplier or Admin | `{ "supply_pool_id": "...", "payout_reference": "...", "payout_status": "SUCCEEDED", "pool_status": "SETTLED", "simulated_sandbox_fallback": false }` |
| `POST` | `/api/payments/pools/{pool_id}/refund-all` | Admin | `{ "supply_pool_id": "...", "refunded_count": 3, "failed_count": 0, "pool_status": "EXPIRED_REFUNDED" }` |
