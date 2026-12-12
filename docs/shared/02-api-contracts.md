# 02 — Frozen API Contracts (`schema_version: 1.0.0`)

> **Single Source of Truth:** All three developers (`frontend/`, `backend/`, `payments/`) implement this exact contract.  
> **Conventions:** All JSON keys are `snake_case`. All money fields end in `_kobo` (`integer`, e.g., `1250000` = `₦12,500`). All timestamps are ISO-8601 UTC strings.

---

## 0. Standard Envelope & Errors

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

### Auth Header
Authenticated routes accept `Authorization: Bearer <jwt_token>`.

---

## 1. Auth & Judge Sandbox (`/api/auth`)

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
  *(Note: `demo_otp_hint` is returned ONLY when `SANDBOX_SHOW_OTP_HINT=true`.)*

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
  "supplier_id": null,
  "supplier_status": null
}
```

---

## 2. Supply Pools — Supplier Showcase (`/api/supply-pools`)

### `GET /api/supply-pools?category=&search=&status=`
Returns list of `SupplyPoolSummary` objects + `categories` counts.

### `GET /api/supply-pools/{pool_id}`
Returns detailed `SupplyPoolDetail` (including `supplier`, `allowed_actions`, and `escrow_ledger`).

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
  "pickup_window": "Ready within 24–48 hrs after pool fills",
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
    "reviews_count": 14,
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
      "external_ref": "OAU-RICE-9A1B2C3D4E",
      "created_at": "2026-12-12T10:15:00Z"
    }
  ]
}
```

### `POST /api/supply-pools` *(Verified Supplier only)*
AI auto-sorts `category` and `normalized_item_key` automatically from `title` + `description`. Optionally links `demand_pool_id` when claiming a Demand Pool!
- **Request:**
  ```json
  {
    "title": "50kg Mama Gold Rice Split (10kg / slot)",
    "description": "Measured 10kg packs from fresh 50kg wholesale bag.",
    "image_url": "",
    "pickup_location": "SUB Car Park",
    "pickup_window": "Ready within 24–48 hrs after pool fills",
    "solo_price_kobo": 1600000,
    "slot_price_kobo": 1250000,
    "min_slots": 5,
    "max_slots": 5,
    "funding_deadline_hours": 48,
    "demand_pool_id": null
  }
  ```
- **Response (`201`):** `{ "ok": true, "data": { ...SupplyPoolDetail, "ai_source": "GEMINI" } }`

### `POST /api/supply-pools/{pool_id}/mark-ready` *(Owning Supplier, requires `ESCROWED_LOCKED`)*
Transitions pool `ESCROWED_LOCKED → READY_FOR_PICKUP`. Returns updated `SupplyPoolDetail`.

### `POST /api/supply-pools/{pool_id}/confirm-pickup` *(Owning Supplier, requires `READY_FOR_PICKUP`)*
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
Returns AI-clustered `DemandPool` cards sorted by `request_count DESC`.

### `POST /api/demand-pools/requests` *(Authenticated Student — ZERO location fields!)*
Runs AI Auto-Sorter (`Gemini Flash` w/ `2.5s` timeout → deterministic fallback), checks active **Supply Pools** for an instant match, and adds to/creates a `DemandPool`.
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
      "demand_pool": {
        "id": "dem_rice_01",
        "display_title": "50kg Rice Bulk Split",
        "category": "Foodstuffs & Groceries",
        "normalized_item_key": "rice_50kg_bag",
        "request_count": 8,
        "avg_target_price_kobo": 1280000,
        "status": "OPEN"
      },
      "matched_supply_pools": [
        { "id": "pool_rice_01", "title": "50kg Mama Gold Rice Split (10kg / slot)", "slot_price_kobo": 1250000, "savings_pct": 22 }
      ]
    }
  }
  ```

---

## 4. Student Orders, Pickup Passes, Disputes & Ratings (`/api/orders`)

### `GET /api/orders/me` *(Authenticated Student)*
Returns list of student's `SlotOrderDetail` objects:
```json
{
  "id": "ord_01",
  "supply_pool_id": "pool_rice_01",
  "pool_title": "50kg Mama Gold Rice Split (10kg / slot)",
  "pool_status": "READY_FOR_PICKUP",
  "pickup_location": "SUB Car Park (OAU Campus)",
  "pickup_window": "Ready within 24–48 hrs after pool fills",
  "supplier_id": "sup_01",
  "supplier_name": "Mama Tobi Wholesale Provisions",
  "quantity": 1,
  "unit_price_kobo": 1250000,
  "fee_kobo": 25000,
  "total_paid_kobo": 1275000,
  "novac_reference": "OAU-RICE-9A1B2C3D4E",
  "status": "PAID_IN_ESCROW",
  "pickup_code": "OAU-7K4M",
  "paid_at": "2026-12-12T10:15:00Z",
  "confirmed_at": null,
  "allowed_actions": {
    "can_report_dispute": true,
    "can_rate_supplier": false
  }
}
```

### `POST /api/orders/{order_id}/dispute` *(Owning Student, requires `PAID_IN_ESCROW`)*
Freezes pool payout (`supply_pool.status = 'DISPUTED'`, `slot_order.status = 'DISPUTED'`).
- **Request:** `{ "reason": "Supplier did not show up at SUB Car Park during pickup window" }`
- **Response (`200`):** Updated `SlotOrderDetail`.

### `POST /api/orders/{order_id}/rate` *(Owning Student, requires `can_rate_supplier == true`)*
Allowed ONLY if `slot_order.status == 'CONFIRMED_RECEIVED'` OR `supply_pool.status == 'DEFAULTED_REFUNDED'`. One rating per `slot_order_id`.
- **Request:** `{ "stars": 5, "comment": "Exact 10kg measure and friendly pickup at SUB!" }`
- **Response (`201`):** `{ "ok": true, "data": { "id": "rat_01", "stars": 5, "supplier_avg_rating": 4.9 } }`

---

## 5. Suppliers & Analytics (`/api/suppliers`)

### `GET /api/suppliers/top`
Returns top verified suppliers sorted by rating & fulfillment rate (powers homepage trust strip).

### `GET /api/suppliers/{supplier_id}`
Public supplier profile: `business_name`, `campus_landmark`, `status`, `bank_verified`, `strikes_count`, `avg_rating`, `reviews_count`, `fulfilled_pools_count`, `fulfillment_rate_pct`, `total_units_sold`, `unique_students_served`, `top_items_sold[]`, and recent `reviews[]`. *(Does NOT expose private revenue.)*

### `GET /api/suppliers/me/dashboard` *(Authenticated Supplier)*
Includes public stats PLUS **private `total_revenue_kobo`**, pending escrow total, and owned Supply Pools.

### `POST /api/suppliers/apply` *(Authenticated User — requires verified Novac bank details!)*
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
  *(Backend re-verifies bank account via Goodness's `NovacClient.verify_bank_account`, checks `banned_identifiers`, locks `verified_account_name`, and saves supplier as `PENDING_APPROVAL`.)*

---

## 6. Admin Moderation & Escrow Controls (`/api/admin`)

- `GET /api/admin/overview` — Pending suppliers, active/disputed pools, recent escrow ledger events.
- `POST /api/admin/suppliers/{supplier_id}/approve` — Flips `PENDING_APPROVAL → VERIFIED`.
- `POST /api/admin/suppliers/{supplier_id}/ban` — Body `{ "reason": "..." }` → Sets `BANNED` + adds bank/phone/email/matric to `banned_identifiers`.
- `POST /api/admin/pools/{pool_id}/process-expiry` — On-demand expiry check (for Render free tier + live demo!) → transitions unfilled pool to `EXPIRED_REFUNDED` and calls Goodness's refund pipeline.
- `POST /api/admin/pools/{pool_id}/resolve-dispute` — Body `{ "resolution": "REFUND_AND_STRIKE" | "RELEASE_TO_SUPPLIER", "note": "..." }`.

---

## 7. Novac Payments & Webhooks (`/api/payments` — Owned by Goodness!)

Mounted by Taiwo in `backend/main.py` via `create_payments_router(novac, domain_port, auth_dep)`.

| Method | Route | Auth | Description |
|---|---|---|---|
| `GET` | `/api/payments/banks` | Public | Fetches live Nigerian bank list from Novac `GET /api/v1/banks/NG` (cached 24h in memory) |
| `POST` | `/api/payments/banks/verify` | Auth | `{ "bank_code", "account_number" }` → calls Novac `POST /api/v1/banks/account/verify` → returns `{ "verified_account_name": "..." }` |
| `POST` | `/api/payments/initiate` | Student | `{ "supply_pool_id", "quantity" }` → calls `domain_port.reserve_slot_for_checkout(...)` → calls Novac `POST /api/v1/initiate` → returns `{ "novac_reference", "payment_redirect_url", "total_paid_kobo" }` |
| `GET` | `/api/payments/verify/{reference}` | Auth | Calls Novac `GET /api/v1/checkout/{reference}/verify` → calls `domain_port.mark_payment_verified(...)` (atomic!) → returns updated `SlotOrderDetail` |
| `POST` | `/api/payments/webhooks/novac` | Novac IP + Verify | Extracts `transactionReference`, logs IP check (`18.233.137.110`), calls `GET /api/v1/checkout/{ref}/verify` server-to-server, invokes `domain_port.mark_payment_verified(...)`, **always returns HTTP `200 OK`** |
| `POST` | `/api/payments/pools/{pool_id}/release` | Supplier/Admin | Calls `domain_port.prepare_pool_payout(...)` → calls Novac `POST /api/v1/transfers` → calls `domain_port.record_payout_result(...)` |
| `POST` | `/api/payments/pools/{pool_id}/refund-all` | Admin | Calls `domain_port.prepare_pool_refunds(...)` → calls Novac `POST /api/v1/refund` per paid order → calls `domain_port.record_refund_result(...)` |
