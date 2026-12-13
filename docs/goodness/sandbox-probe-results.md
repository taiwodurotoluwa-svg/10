# Novac Sandbox 6-Endpoint Probe Results (`G1` / `R1`)

- **Executed by:** Goodness Adewole (`@Goodyness-dev`)
- **Date / Time:** Sunday, Dec 13, 2026 · 07:39–07:41 WAT (`2026-12-13T06:39:52Z`)
- **Branch:** `feat/g1-novac-probe-client`
- **Base URL:** `https://api.novacpayment.com`
- **Environment:** Novac **Test Mode** (`domain: "test"`, keys loaded from local `.env`, all key values redacted below)

---

## Executive Summary

| # | Flow | Endpoint | Auth Key | HTTP | Status | Envelope Key | Key Sandbox Finding |
|---|---|---|---|---:|---|---|---|
| 1 | **Bank List** | `GET /api/v1/banks/NG` | Secret Key | `200` | **PASS** | `success` | Returns **270** Nigerian banks with **6-digit NIBSS codes** (e.g. Access Bank = `000014`, GTBank = `000013`, First Bank = `000016`) |
| 2 | **Verify Bank Account** | `POST /api/v1/banks/account/verify` | Secret Key | `200` | **PASS** | `success` | Works live in Test Mode (`000014` + `0123456789` → `"okey Joy Chidimma"` as a plain string in `data`) |
| 3 | **Initiate Checkout** | `POST /api/v1/initiate` | **Public Key** | `200` | **PASS** | `status` | Uses **Naira** (`amount: 12500`). Returns `https://checkout.novacpayment.com/pay/payments?reference=...` |
| 4 | **Verify Checkout** | `GET /api/v1/checkout/{ref}/verify` | Secret Key | `200` / `404` | **PASS (with Sandbox Quirk)** | `status` | Returns `data.amount`, `data.chargedAmount`, `data.id`, `data.redirectUrl`. **Quirk:** Test Mode returns `data.status: "successful"` even on unpaid checkouts (`channel: ""`, `redirectUrl` query `status=pending`) — see §4 & AMA notes! |
| 5 | **Payout Transfer** | `POST /api/v1/transfers` + `GET /api/v1/transfers/{ref}` | Secret Key | `400` (>₦200) / **`200` (≤₦200)** | **PASS (₦200 cap)** | `success` | Test wallet starts with **₦1,000.00**. Transfers `> ₦200` fail with `"Test amount must not be greater than NGN 200."`. Transfer of `₦100` succeeded (`fee: 50.0`), settled to `"successful"`, wallet dropped to `₦850.00` |
| 6 | **Initiate Refund** | `POST /api/v1/refund` | Secret Key | `200` | **PASS** | `status` | Accepts checkout `novac_reference` directly (`OAU-PROBE-...-0002`), returns `refundReference` (`NR...`), `status: "pending"`, and comma-formatted string `amount: "1,000.00"` |

*(Bonus checks run alongside the 6 flows: `POST /api/v1/transaction-fee` → `200 OK`, `POST /api/v1/card-payment` + `POST /api/v1/card/validate-otp` → `200 OK`, `GET /api/v1/balance/NGN` → `200 OK`, `GET /api/v1/refund/{refundReference}` → `404` in Test Mode.)*

---

## Answers to Contract Request `R1` (for Taiwo & Peace)

1. **`R1(a)` — Amount Unit (`NOVAC_AMOUNT_UNIT`):**
   - **Confirmed: `naira`** (major currency units, NOT kobo).
   - Evidence:
     - `POST /api/v1/initiate` with `amount: 12500` returned `data.amount: 12500` and `POST /api/v1/transaction-fee` returned `transactionFee: 187.5` (1.5% of ₦12,500).
     - `GET /api/v1/checkout/{ref}/verify` for `1000` returned `amount: 1000`, `transactionFee: 15`, `expectedSettlementAmount: 985`.
     - `GET /api/v1/balance/NGN` returned `1000.0` (₦1,000), and `POST /api/v1/transfers` error explicitly stated `"Test amount must not be greater than NGN 200."`.
     - `POST /api/v1/refund` returned `"amount": "1,000.00"`.
   - **Action:** Keep `NOVAC_AMOUNT_UNIT=naira` in `.env`. `NovacClient` must divide integer kobo by `100` (`amount_kobo / 100`) when sending to Novac and convert Novac amounts back to integer kobo (`int(round(float(str(amt).replace(",", "")) * 100))`).

2. **`R1(b)` — Redirect Callback Query Param:**
   - **Confirmed: `?reference=<novac_reference>&status=<status>`** (query parameter is **`reference`**, NOT `transactionReference`).
   - Evidence: `GET /api/v1/checkout/{ref}/verify` echoes the constructed `data.redirectUrl`:
     - Unpaid: `https://example.com/payment/callback?reference=OAU-PROBE-1797143992-0001&status=pending`
     - Paid: `https://example.com/payment/callback?reference=OAU-PROBE-1797143992-0002&status=successful`
   - **Action for Peace (`frontend/`):** On `/payment/callback`, read `searchParams.get("reference") || searchParams.get("transactionReference")` (defensive fallback) and call `GET /api/payments/verify/{reference}`.

3. **`R1(c)` — Refund `reference` Field:**
   - **Confirmed: Checkout `novac_reference`** (e.g. `OAU-PROBE-1797143992-0002`).
   - `POST /api/v1/refund` succeeded (`200 OK`) immediately when passed our checkout `transactionReference`.

4. **`R1(d)` — Sandbox Limits & Fallback Flag:**
   - **Banks & Account Verify:** No sandbox blocks (`200 OK` on both).
   - **Transfers (`POST /api/v1/transfers`):** Works without KYC in Test Mode, **but capped at `<= NGN 200` per transfer** (`"Test amount must not be greater than NGN 200."`) and limited by the test wallet balance (₦1,000 starting balance, `₦50` flat transfer fee).
     - **Impact:** Live demo pools with payouts `> ₦200` will hit this 400 error in Test Mode unless `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT=true` is enabled (which still calls Novac first, logs the real response, and records the simulated settlement). Alternatively, for a 100% live unsimulated payout during judging, keep a demo pool's total payout `<= ₦200`.
   - **Refunds (`POST /api/v1/refund`):** Works without KYC (`200 OK` on ₦1,000 card transaction). However, `GET /api/v1/refund/{refundReference}` returned `404` immediately after initiation.

---

## Detailed Probe Logs

### Test 1 — Retrieve Payout Banks (`GET /api/v1/banks/NG`)

- **Auth:** `Authorization: Bearer <SECRET_KEY>`
- **HTTP Status:** `200 OK` (`1423.4 ms`)
- **Result:** Returned **270** Nigerian banks. Note the envelope uses `"success": true` (unlike checkout endpoints which use `"status": true`), and bank codes are **6-digit NIBSS codes** (e.g., `000014` for Access Bank, not `044`).

**Redacted Response (excerpt):**
```json
{
  "success": true,
  "message": "Bank list retrieved",
  "currency": "NGN",
  "bank_count": 270,
  "sample_notable_banks": [
    { "bank_name": "ACCESS BANK", "bank_code": "000014" },
    { "bank_name": "ACCESS BANK PLC (DIAMOND)", "bank_code": "000005" },
    { "bank_name": "FIRST BANK OF NIGERIA", "bank_code": "000016" },
    { "bank_name": "GTBank Plc", "bank_code": "000013" },
    { "bank_name": "ZENITH BANK PLC", "bank_code": "000015" },
    { "bank_name": "KUDA MICROFINANCE BANK", "bank_code": "090267" },
    { "bank_name": "OPAY DIGITAL SERVICES LIMITED", "bank_code": "100004" }
  ]
}
```

> **Note for `NovacClient` & `fixtures/banks_ng.json`:** `NovacClient.list_banks` should parse `payload.get("success") or payload.get("status")` and cache the 270-bank list for 24h. Note that real Novac bank codes are 6 digits (`000014`), whereas the static mock fixture uses 3 digits (`044`).

---

### Test 2 — Verify Bank Account (`POST /api/v1/banks/account/verify`)

- **Auth:** `Authorization: Bearer <SECRET_KEY>`
- **HTTP Status:** `200 OK` (`2786.3 ms`)

**Request Payload:**
```json
{
  "bank_code": "000014",
  "account_number": "0123456789",
  "currency": "NGN"
}
```

**Response Body:**
```json
{
  "success": true,
  "message": "Account name retrieved",
  "data": "okey Joy Chidimma"
}
```

---

### Test 3 — Initiate Checkout (`POST /api/v1/initiate`) + Fee & Test Card Flow

#### 3A. Checkout Initiation (Uncompleted Reference for Browser Inspection)
- **Auth:** `Authorization: Bearer <PUBLIC_KEY>`
- **HTTP Status:** `200 OK` (`938.1 ms`)

**Request Payload:**
```json
{
  "transactionReference": "OAU-PROBE-1797143992-0001",
  "amount": 12500,
  "currency": "NGN",
  "metaData": "{\"pool_id\": \"pool_probe_01\", \"student\": \"ada\"}",
  "redirectUrl": "https://example.com/payment/callback",
  "allowedPaymentOptions": "CARD,PWBT,USSD",
  "checkoutCustomerData": {
    "email": "ada.okafor@student.oauife.edu.ng",
    "firstName": "Ada",
    "lastName": "Okafor",
    "phoneNumber": "08031234567"
  },
  "checkoutCustomizationData": {
    "logoUrl": "",
    "paymentDescription": "OAU Bulk Buy Sandbox Probe (50kg Rice Split)",
    "checkoutModalTitle": "OAU Bulk Buy Escrow"
  }
}
```

**Redacted Response Body:**
```json
{
  "status": true,
  "message": "Transaction Initialized successfully",
  "data": {
    "transactionReference": "OAU-PROBE-1797143992-0001",
    "amount": 12500,
    "statusCode": "01",
    "statusMessage": "Transaction initiated successfully",
    "publicKey": "<REDACTED_NOVAC_KEY>",
    "paymentRedirectUrl": "https://checkout.novacpayment.com/pay/payments?reference=OAU-PROBE-1797143992-0001",
    "collectionPaymentOptions": "CARD,PWBT,USSD"
  }
}
```

#### 3B. Transaction Fee Probe (`POST /api/v1/transaction-fee`)
- **HTTP Status:** `200 OK` (`928.5 ms`)
- **Response:** `amount: 12500.0`, `transactionFee: 187.5`, `totalAmountPayable: 12500.0` *(confirms dashboard is set to merchant-covers-fee and amounts are in Naira)*.

#### 3C. Test Card Completion (`POST /api/v1/card-payment` + `POST /api/v1/card/validate-otp`)
- Initiated second checkout `OAU-PROBE-1797143992-0002` for `amount: 1000` (`200 OK`, `923.5 ms`).
- Submitted official Success Test Card (`5555555555554444`, Exp `12/30`, CVC `123`, PIN `1234`, `paymentMethod: "card"`) → `200 OK` (`4146.4 ms`, `authMode: "no-auth"`, `authMessage: "Transaction Completed"`).
- Submitted `POST /api/v1/card/validate-otp` (`otp: "123456"`) → `200 OK` (`9858.5 ms`, `responseCode: "00"`, `responseMessage: "Payment Successful"`).

---

### Test 4 — Verify Checkout Transaction (`GET /api/v1/checkout/{ref}/verify`)

- **Auth:** `Authorization: Bearer <SECRET_KEY>`

#### 4A. Paid Card Transaction (`OAU-PROBE-1797143992-0002`)
- **HTTP Status:** `200 OK` (`942.0 ms`)

```json
{
  "status": true,
  "message": "Transaction details retrieved successfully",
  "data": {
    "status": "successful",
    "id": 2107931,
    "transactionReference": "OAU-PROBE-1797143992-0002",
    "amount": 1000,
    "chargedAmount": 1000,
    "expectedSettlementAmount": 985,
    "currency": "NGN",
    "transactionFee": 15,
    "gatewayResponseCode": "00",
    "gatewayResponseMessage": "Transaction successful",
    "domain": "test",
    "channel": "card",
    "transactionType": "sale",
    "redirectUrl": "https://example.com/payment/callback?reference=OAU-PROBE-1797143992-0002&status=successful",
    "card": {
      "first6Digits": "555555",
      "last4Digits": "4444",
      "country": "840",
      "type": "MASTERCARD"
    }
  }
}
```

#### 4B. Nonexistent Reference (`OAU-PROBE-NONE-1797143992`)
- **HTTP Status:** `404 Not Found` (`875.4 ms`)
```json
{
  "status": false,
  "message": "Invalid reference, transaction not found."
}
```

#### 4C. CRITICAL Sandbox Quirk Observed on Unpaid & Declined Checkouts
We also probed `GET /api/v1/checkout/{ref}/verify` on:
1. Unpaid reference `OAU-PROBE-1797143992-0001` (`200 OK`, `957.4 ms`)
2. Brand-new unpaid reference `OAU-UNPAID-1797144039-0003` (`200 OK`, `957.2 ms`)
3. Declined test card (`1234567898765432`) reference `OAU-DECLIN-1797144039-0004` (`200 OK`, `970.3 ms`)

**Observed anomaly in Novac Test Mode:**
- On **both** unpaid references (`OAU-PROBE-...-0001` and `OAU-UNPAID-...-0003`), Novac returned `"data.status": "successful"` and `"gatewayResponseCode": "00"` **even though no payment was ever made**, while simultaneously setting:
  - `"channel": ""`
  - `"transactionFee": 0`
  - `"redirectUrl": "https://example.com/payment/callback?reference=...&status=pending"` *(explicitly `status=pending` in the embedded `redirectUrl`!)*
- On the declined test card (`OAU-DECLIN-...-0004`), `data.status` also returned `"successful"`, while `data.redirectUrl` contained `&status=verification_pending` and `card.first6Digits: "123456"` / `last4Digits: "5432"`.
- On `GET /api/v1/transaction/OAU-UNPAID-1797144039-0003/verify`, Novac also returned `"status": "successful"`, while `GET /api/v1/checkout/transaction/OAU-UNPAID-1797144039-0003` only returned checkout metadata (`statusCode: "01"`, no payment state).

> **Action / AMA Question:** Ask Novac at Sunday's AMA why `GET /api/v1/checkout/{ref}/verify` in Test Mode returns `data.status: "successful"` (with `channel: ""` and `redirectUrl` showing `status=pending`) immediately after `/api/v1/initiate` before any customer payment occurs, and how to reliably distinguish an unpaid test session from a completed test payment via API.

---

### Test 5 — Wallet Balance & Payout Transfer (`GET /api/v1/balance/NGN`, `POST /api/v1/transfers`, `GET /api/v1/transfers/{ref}`)

- **Auth:** `Authorization: Bearer <SECRET_KEY>`

#### 5A. Wallet Balance Before Transfer
- `GET /api/v1/balance/NGN` → `200 OK` (`876.8 ms`): `{"success": true, "message": "Balance Fetched Successfully", "data": {"currency": "NGN", "balance": 1000.0}}`

#### 5B. Transfer > ₦200 (Cap Hit)
- `POST /api/v1/transfers` (`amount: 500`, `bankCode: "000014"`, `accountNumber: "0123456789"`) → **`400 Bad Request`** (`2780.7 ms`):
```json
{
  "success": false,
  "message": "Test amount must not be greater than NGN 200."
}
```

#### 5C. Transfer ≤ ₦200 (`amount: 100`) — Succeeded!
- `POST /api/v1/transfers` (`amount: 100`, `reference: "PO-PROBE-1797144039-100"`) → **`200 OK`** (`2596.0 ms`):
```json
{
  "success": true,
  "message": "Transfer successfully logged and Processing",
  "data": {
    "id": "144834",
    "reference": "PO-PROBE-1797144039-100",
    "currency": "NGN",
    "amount": 100,
    "fee": 50.0,
    "stampDutyFee": 0.0,
    "bankCode": "000014",
    "bankName": "ACCESS BANK",
    "accountNumber": "0123456789",
    "accountName": "okey Joy Chidimma",
    "narration": "OAU Bulk Buy Sandbox Probe 100",
    "domain": "test",
    "status": "pending",
    "providerResponseMessage": "Transaction in progress"
  }
}
```
- `GET /api/v1/transfers/PO-PROBE-1797144039-100` → **`200 OK`** (`871.4 ms`): `data.status: "successful"`, `sessionId: "MOCK202612130640511733"`, `providerResponseMessage: "Transaction successful"`.
- `GET /api/v1/balance/NGN` after transfer → **`200 OK`**: `balance: 850.0` (`₦1,000 - ₦100 - ₦50 fee = ₦850`).

---

### Test 6 — Initiate Refund (`POST /api/v1/refund`)

- **Auth:** `Authorization: Bearer <SECRET_KEY>`
- **HTTP Status:** `200 OK` (`911.7 ms`)

**Request Payload:**
```json
{
  "reference": "OAU-PROBE-1797143992-0002",
  "customer_note": "OAU Bulk Buy sandbox refund probe",
  "merchant_note": "G1 sandbox test"
}
```

**Response Body:**
```json
{
  "status": true,
  "message": "Refund submitted and in progress ",
  "data": {
    "id": "23855",
    "refundReference": "NR1733K0PNA1LTQ3INJR",
    "amount": "1,000.00",
    "currency": "NGN",
    "domain": "test",
    "channel": "API",
    "merchantNote": "G1 sandbox test",
    "customerNote": "OAU Bulk Buy sandbox refund probe",
    "status": "pending",
    "createdAt": "2026-12-13T06:40:19.0000000"
  }
}
```
- Note: Calling `GET /api/v1/refund/NR1733K0PNA1LTQ3INJR` immediately afterward returned `404` (`{"status": false, "message": "no record found for transaction with reference NR1733K0PNA1LTQ3INJR"}`), so `NovacClient.initiate_refund` should treat `"status": true` / `"status": "pending"` from `POST /api/v1/refund` as accepted (`success=True`).

---

## Implementation Notes for `payments/novac_client.py`

1. **Envelope normalization:** Checkout (`initiate`, `verify`, `refund`) uses `"status": bool`, whereas Payouts (`banks`, `banks/account/verify`, `transfers`, `balance`) use `"success": bool`. Check both!
2. **Numeric parsing:** `POST /api/v1/refund` returns `"amount": "1,000.00"` (comma-separated string). Strip commas before parsing to `Decimal` → integer kobo.
3. **`data.id` type difference:** `GET /api/v1/checkout/{ref}/verify` returns `data.id` as `int` (`2107931`), while `POST /api/v1/transfers` and `POST /api/v1/refund` return `data.id` as `str`. Always coerce `str(data["id"])`.
4. **Key separation:** Use `NOVAC_PUBLIC_KEY` for `POST /api/v1/initiate` and `NOVAC_SECRET_KEY` for all other endpoints (`verify`, `banks`, `account/verify`, `transfers`, `refund`).
5. **Test Mode Payout Cap:** Keep `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT` ready for payouts `> ₦200` in Test Mode when Novac returns `"Test amount must not be greater than NGN 200."`.

## Questions for Novac AMA (Sun Dec 13 @ 5:00 PM WAT)
1. Why does `GET /api/v1/checkout/{ref}/verify` return `data.status: "successful"` (`channel: ""`, `redirectUrl` containing `&status=pending`) immediately after `POST /api/v1/initiate` before any customer payment in Test Mode? How should sandbox integrations detect a true `pending` vs `failed` vs `successful` checkout?
2. Can our Test Mode transfer limit (`Test amount must not be greater than NGN 200.`) be raised for hackathon demos, or should demo pools stay ≤ ₦200 for live transfers?
3. Why does `GET /api/v1/refund/{refundReference}` return `404` immediately after `POST /api/v1/refund` succeeds in Test Mode?
