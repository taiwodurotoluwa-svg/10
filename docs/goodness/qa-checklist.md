# Novac Payments Live QA & Integration Runbook (`G5`)

- **Owner:** Goodness Adewole (`@Goodyness-dev`)
- **Package:** `payments/` (`NovacClient`, `MockNovacClient`, `webhooks.py`, `router.py`, `rate_limit.py`, `exceptions.py`)
- **Verification Status (Dec 13, 2026):**
  - Offline `pytest payments/tests -q`: **50 passed, 1 skipped** (live smoke opted out by default)
  - Live Novac Sandbox smoke (`RUN_LIVE_NOVAC_SMOKE=1`): **1 passed** (`NovacClient.from_env()` → `list_banks("NG")` + `verify_bank_account` + `initiate_checkout`)
  - Dependency boundary check: **0** `sqlalchemy` or `backend` imports anywhere in `payments/`

---

## 1. Backend Mounting Guide (for Taiwo — `backend/main.py`)

```python
from payments import MockNovacClient, NovacClient, create_payments_router

# Use real NovacClient when NOVAC_PUBLIC_KEY & NOVAC_SECRET_KEY are set,
# or MockNovacClient in offline/CI test runs:
novac = NovacClient.from_env()  # remember to await novac.aclose() on app shutdown!

app.include_router(
    create_payments_router(
        novac=novac,
        domain_port=sqlalchemy_payment_bridge,
        auth_dep=get_current_actor,
    )
)
```

### Required Render / Backend Environment Variables
| Variable | Value (Test Mode / Hackathon Demo) | Notes |
|---|---|---|
| `NOVAC_BASE_URL` | `https://api.novacpayment.com` | Must be `https://` |
| `NOVAC_PUBLIC_KEY` | `nc_testpk_...` *(from Render Secret Env)* | Used strictly for `POST /api/v1/initiate` |
| `NOVAC_SECRET_KEY` | `nc_testsk_...` *(from Render Secret Env)* | Used for Verify, Banks, Account Verify, Transfers, Refunds |
| `NOVAC_AMOUNT_UNIT` | `naira` | Confirmed in [`sandbox-probe-results.md`](./sandbox-probe-results.md) |
| `NOVAC_WEBHOOK_ALLOWED_IP` | `18.233.137.110` | Logged if mismatched behind Render proxy; never blocks server-side verify |
| `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT` | `true` *(optional for pools > ₦200)* | Calls real `POST /api/v1/transfers` first; falls back ONLY in Test Mode when Novac returns `"Test amount must not be greater than NGN 200."` |

> [!CAUTION]
> Never expose `NOVAC_SECRET_KEY` to `frontend/` or commit `.env` to Git. Keep `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT=false` if demonstrating a live `<= ₦200` sandbox payout.

---

## 2. Novac Dashboard Webhook Configuration (Once Backend Is Live)

1. Log in to **Novac Dashboard** (`https://app.novacpayment.com`) → **Settings → API Settings**.
2. Set **Test Webhook URL** to:
   `https://<your-render-backend-domain>/api/payments/webhooks/novac`
3. Verify **Transaction Settings → Fee Handling** is set to **"I will cover"** so Novac does not double-charge on top of our itemized `total_paid_kobo`.
4. Confirm our webhook endpoint always returns HTTP `200 OK` (`{"received": true}`) and verifies every `transactionReference` server-to-server before updating escrow.

---

## 3. End-to-End Live HTTPS QA Checklist (With Peace & Taiwo)

Run these checks once `frontend/` (Vercel) and `backend/` (Render) are connected:

- [ ] **Bank Onboarding (`GET /api/payments/banks`, `POST /api/payments/banks/verify`):**
  - Bank dropdown loads 270 Nigerian banks with 6-digit NIBSS codes (e.g. `000014` Access Bank).
  - Entering `000014` + `0123456789` returns resolved legal account name (`verified_account_name`).
- [ ] **Success Card Checkout + Redirect Verify + Webhook Idempotency:**
  - Student joins a pool (`POST /api/payments/initiate`) → opens `paymentRedirectUrl`.
  - Pay with Success Test Card: **`5555555555554444`** · Exp **`12/30`** · CVC **`123`** · PIN **`1234`** · OTP **`123456`**.
  - Redirect lands on `/payment/callback?reference=<ref>&status=...` → calls `GET /api/payments/verify/{ref}` → order becomes `PAID_IN_ESCROW` with `OAU-XXXX` pickup code, `paid_slots` increments **strictly once** even after Novac delivers the webhook.
- [ ] **Declined Card Checkout:**
  - Initiate another order → pay with Failed Test Card: **`1234567898765432`** · Exp **`12/30`** · CVC **`455`** · PIN **`567`**.
  - Verify order does **not** credit `paid_slots` and does **not** issue a `pickup_code`.
- [ ] **Hold Rollback on Bad Initiate / Expiry:**
  - Confirm failed initiate releases the 15-min hold (`EXPIRED_UNPAID`).
- [ ] **Single-Tranche Payout (`POST /api/payments/pools/{pool_id}/release`):**
  - Confirm pickup threshold met → trigger release → verify `SETTLED` (live transfer for `<= ₦200` or logged `simulated_sandbox_fallback=true` for larger demo pools) and repeat click returns `409 PAYOUT_NOT_ELIGIBLE`.
- [ ] **Admin Pool Refund (`POST /api/payments/pools/{pool_id}/refund-all`):**
  - Trigger refund on an expired/defaulted test pool → verify orders transition to `REFUNDED` and pool transitions to `EXPIRED_REFUNDED`.
