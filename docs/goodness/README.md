# Novac Payments & API Integration Playbook — Goodness (`@Goodyness-dev`)

**Developer:** Goodness Adewole (`@Goodyness-dev`, `adewolegoodness22@gmail.com`)  
**Workspace:** `payments/`, `docs/goodness/`  
**Locked Stack:** **Python 3.11+ · `httpx` (Async) · Pydantic v2 · FastAPI `APIRouter` · `pytest` + `pytest-asyncio`**  
**Mandate:** You own the single highest-weighted part of the judging rubric (**40% Technical Implementation & Working Novac Payments** — projects without working Novac payments are disqualified!).

> [!IMPORTANT]
> **Zero SQLAlchemy Rule:** Never import `backend` or `sqlalchemy` inside `payments/`. Everything crosses the frozen [`payments/contracts.py`](../../payments/contracts.py) `Protocol` (`PaymentDomainPort`). You can develop and run `pytest` 100% independently of Taiwo's Postgres database!

---

## Step 0 — DO THIS FIRST TODAY (Saturday Afternoon!)

Before writing code, probe **all 6 Novac Sandbox endpoints** with `curl` / PowerShell using your **Test Secret Key** (`Novac Dashboard → Settings → API Settings`; click `Close ×` on KYC to stay in Test Mode) and post the answers in the team group + resolve `R1` in [`docs/requests.md`](../requests.md):

1. **Currency Unit Check:** Does `POST /api/v1/initiate` (and `transfers` / `refund`) take **Naira** (e.g. `12500`) or **Kobo** (e.g. `1250000`)? *(Confirm from the live checkout screen amount & verify response! Set `NOVAC_AMOUNT_UNIT=naira` or `kobo` in `.env` accordingly.)*
2. **Bank List & Account Verify Check:**
   - `GET https://api.novacpayment.com/api/v1/banks/NG`
   - `POST https://api.novacpayment.com/api/v1/banks/account/verify` with `{"bank_code":"044","account_number":"...","currency":"NGN"}` — confirm whether Sandbox accepts real bank accounts or specific test numbers.
3. **Checkout, Callback Param & Verify Check:**
   - `POST /api/v1/initiate` (pass a clean `redirectUrl` with NO `?`) → open returned `paymentRedirectUrl` → pay with official Test Card (`5555555555554444`, Exp `12/30`, CVC `123`, PIN `1234`, OTP `123456`) → **note the exact query param Novac appends on redirect** (`transactionReference` vs `reference`) → verify via `GET https://api.novacpayment.com/api/v1/checkout/{ref}/verify`.
4. **Transfers & Refunds Sandbox Check:**
   - Test `POST /api/v1/transfers` and `POST /api/v1/refund` in Test Mode to confirm: (a) whether Sandbox requires funded test balance/KYC, and (b) whether `POST /api/v1/refund` expects your checkout `novac_reference` or Novac's `novac_transaction_id` in its `reference` field.

### Exact Questions to Bring to Sunday's Live AMA (Sun Dec 13 @ 5:00 PM WAT)
If any of #2–#4 hits a sandbox restriction, ask Novac directly at the AMA:
1. *"Does `POST /api/v1/transfers` work in Sandbox while merchant KYC is pending, and how do we fund our Sandbox wallet for test payouts?"*
2. *"Which bank code + account number should we use to test `POST /api/v1/banks/account/verify` in Sandbox?"*
3. *"Does `POST /api/v1/refund` work immediately on test card (`5555555555554444`) transactions?"*
4. *"Do Novac webhooks include an HMAC signature header in addition to IP `18.233.137.110`?"*

> **Honest Fallback Insurance:** Never fake Checkout, Verify, Webhooks, or Bank List. ONLY if Novac Sandbox explicitly blocks `transfers` or `refund` due to pending student KYC, allow `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT=true` to return `simulated_sandbox_fallback=True` while still making the real HTTP call and logging Novac's exact response honestly!

---

## Target Payments Directory Tree (`payments/`)

```text
payments/
├── __init__.py
├── contracts.py             # FROZEN (v1.0.1) — Pydantic DTOs + NovacGatewayPort + PaymentDomainPort
├── novac_client.py          # Real httpx.AsyncClient wrapper for all 6 Novac API endpoints
├── mock_novac.py            # Deterministic in-memory MockNovacClient (for Taiwo's tests & offline dev)
├── webhooks.py              # Proxy-safe IP check helper + "Webhook as Trigger, Verify as Truth" handler
├── router.py                # FastAPI router factory: create_payments_router(novac, domain_port, auth_dep)
└── tests/
    ├── fake_domain.py       # 40-line in-memory FakePaymentDomainPort (zero DB needed!)
    └── test_payments.py     # pytest suite covering checkout, verify, hold rollback, webhook race/spoof, banks, payouts, refunds
```

---

## Official Novac API Reference (Verified Against OpenAPI)

- **Base URL (Test & Live):** `https://api.novacpayment.com`
- **Auth Header:** `Authorization: Bearer <NOVAC_SECRET_KEY>` + `Content-Type: application/json`
- **Docs Index (LLM-friendly):** `https://developer.novacpayment.com/llms.txt`
- **Official Test Cards:**
  - Success: `5555555555554444` · Exp `12/30` · CVC `123` · PIN `1234` · OTP `123456`
  - Decline: `1234567898765432` · Exp `12/30` · CVC `455` · PIN `567`
- **Official Webhook IP:** `18.233.137.110` *(must return `200 OK`; retries 3× every 5s)*

| Flow | Method & Path | Key Fields |
|---|---|---|
| **Initiate Checkout** | `POST /api/v1/initiate` | `transactionReference` (16–50 chars), `amount`, `currency: "NGN"`, `redirectUrl` (clean, no `?`), `allowedPaymentOptions: "CARD,PWBT,USSD"`, `checkoutCustomerData`, `checkoutCustomizationData` |
| **Verify Checkout** | `GET /api/v1/checkout/{ref}/verify` | Returns `status`, `data.status` (`successful`/`paid`/`failed`/`pending`) & verified amount |
| **Bank List** | `GET /api/v1/banks/NG` | Returns `data: [{ bank_name, bank_code }]` |
| **Verify Bank Account** | `POST /api/v1/banks/account/verify` | `{ bank_code, account_number, currency: "NGN" }` → `data: "<LEGAL NAME>"` |
| **Initiate Payout** | `POST /api/v1/transfers` | `{ currency: "NGN", amount, bankCode, bankName, accountNumber, accountName, narration, reference }` |
| **Initiate Refund** | `POST /api/v1/refund` | `{ reference, customer_note, merchant_note }` |

---

## Milestones (`G1` – `G5`)

### G1 — Day-1 Sandbox Probe + `NovacClient` & `MockNovacClient`
**Branch:** `feat/g1-novac-probe-client`
- [ ] Run Day-1 sandbox `curl` probe; document Naira vs Kobo unit, callback query param, and refund reference field in `docs/requests.md` (`R1`).
- [ ] Implement `payments/novac_client.py` (`NovacClient` implementing `NovacGatewayPort` from `payments/contracts.py`):
  - Clean `kobo_to_novac_amount(amount_kobo)` and `novac_amount_to_kobo(amount)` helpers driven by `NOVAC_AMOUNT_UNIT` (`naira` vs `kobo`).
  - Proper timeouts (`15.0s`), structured error handling (never leak `NOVAC_SECRET_KEY` in exceptions/logs), and in-memory 24h cache for `list_banks("NG")`.
- [ ] Implement `payments/mock_novac.py` (`MockNovacClient`) so Taiwo can immediately run full backend tests without hitting Novac's network.

### G2 — Checkout Initiate (With Hold Rollback) & Ownership-Checked Verification
**Branch:** `feat/g2-checkout-verify`
- [ ] In `payments/router.py`, implement `create_payments_router(novac: NovacGatewayPort, domain_port: PaymentDomainPort, auth_dep: AuthDependency)` (ensuring `auth_dep` yields `AuthenticatedActor`):
  - `POST /initiate`:
    1. Calls `init_data = await domain_port.reserve_slot_for_checkout(actor, req.supply_pool_id, req.quantity)`.
    2. Wraps `await novac.initiate_checkout(init_data)` in `try/except`: **on ANY failure, MUST call `await domain_port.release_failed_checkout_hold(init_data.order_id, str(exc))`** before returning `NOVAC_API_ERROR` so the 15-min slot hold never leaks!
    3. Returns `{ ok: true, data: { order_id, novac_reference, payment_redirect_url, principal_kobo, fee_kobo, total_paid_kobo } }`.
  - `GET /verify/{reference}`:
    1. Calls `verified = await novac.verify_transaction(reference)`.
    2. Calls `order_payload, overbook_refund = await domain_port.mark_payment_verified(verified, actor=current_actor)` (passing `actor` so backend enforces owner/admin ownership and stops pickup-code theft!).
    3. If `overbook_refund is not None`, immediately calls `refund_res = await novac.initiate_refund(overbook_refund)` and `await domain_port.record_refund_result(refund_res)` (1 arg!).

### G3 — Proxy-Safe Webhook Listener & Bank Verification Endpoints
**Branch:** `feat/g3-webhooks-banks`
- [ ] Implement `POST /webhooks/novac` (`payments/webhooks.py`):
  - **CRITICAL Security Rule (Webhook as Trigger, Verify as Truth):** Read right-most proxy-appended IP from `X-Forwarded-For` / `request.client.host`, log if it differs from `18.233.137.110` (don't crash behind Render proxy), extract `transactionReference`, and **immediately call `novac.verify_transaction(ref)` server-to-server** before calling `domain_port.mark_payment_verified(verified, actor=None)`! (If an `overbook_refund` instruction is returned, execute it immediately via `initiate_refund` + `record_refund_result(refund_res)`.)
  - Always return HTTP `200 OK` (`{"received": true}`) so Novac doesn't retry idempotent/duplicate events forever.
- [ ] Implement `GET /banks` returning `{ ok: true, data: [BankInfo...] }` and `POST /banks/verify` returning `{ ok: true, data: VerifiedBankAccount }`.

### G4 — Single-Tranche Retry-Safe Payouts (`POST /transfers`) & Convergent Auto-Refunds (`POST /refund`)
**Branch:** `feat/g4-payouts-refunds`
- [ ] Implement `POST /pools/{pool_id}/release`: calls `domain_port.prepare_pool_payout(pool_id, actor)` → `novac.initiate_transfer(instruction)` → `domain_port.record_payout_result(pool_id, transfer_res)`.
- [ ] Implement `POST /pools/{pool_id}/refund-all`: calls `domain_port.prepare_pool_refunds(pool_id, req.reason, actor)` → loops `novac.initiate_refund(instr)` per paid/pending order → calls `domain_port.record_refund_result(refund_res)` (1 arg, keyed by `order_id`; pool transitions to terminal refunded state only once zero orders remain pending).
- [ ] Support `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT` cleanly *only* if Sandbox blocks transfer/refund calls due to pending KYC (always attempting the real call first and recording the raw Novac response!).

### G5 — Unit Tests (`pytest`) & Live HTTPS Webhook QA
**Branch:** `feat/g5-live-qa`
- [ ] Write `payments/tests/fake_domain.py` & `payments/tests/test_payments.py` testing:
  - Initiate + Verify happy path, declined card path, and **`initiate_checkout` failure → `release_failed_checkout_hold` rollback**
  - Ownership check: non-owner supplier calling `GET /verify/{ref}` gets `403 FORBIDDEN`
  - Spoofed webhook payload (fake `"status": "successful"` in body, but server verify returns `PENDING` → **must NOT credit slot!**)
  - Duplicate concurrent webhook + redirect verify idempotency
  - Overbook late-payment → auto-refund trigger (`record_refund_result(refund_res)`)
  - Bank list, bank account verify, single-tranche payout (+ retry on `FAILED_RETRYABLE`), and partial-failure convergent refund-all
- [ ] Configure live webhook URL (`https://<render-api>/api/payments/webhooks/novac`) in Novac Dashboard once Taiwo deploys, and run end-to-end QA with Peace & Taiwo using both Success (`5555555555554444`) and Declined (`1234567898765432`) test cards!
