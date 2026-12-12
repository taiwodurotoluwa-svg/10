# AGENTS.md — Project `10` (OAU Bulk Buy Platform)

Read this file first at the start of every coding session.

We are building a **two-sided OAU campus bulk-buying platform (Supply Pools + Demand Pools)** powered by an **AI Auto-Sorter** and **Novac Payment API Escrow** for the **GDG OAU Builders Jam Hackathon 2026** (`build.gdgoau.com`).

- **Hard Submission Deadline:** **Tue, Dec 15, 2026 at 11:59 PM WAT** (Internal lock target: **6:00 PM WAT**)
- **Mandatory Gate:** Working **Novac Payment API** integration on a **live `https://` deployment** + demo video + screenshot (< 1 MB) + all 3 Novac referral registration screenshots approved.

---

## 0. Mandatory Start-of-Session Checklist

1. **Confirm who you are working for** (Section 1). Never guess and never cross workspace boundaries.
2. Read, in order:
   - `PROJECT_PLAN.md`
   - `docs/shared/01-architecture.md`
   - `docs/shared/02-api-contracts.md`
   - `docs/requests.md`
   - Your developer playbook (`docs/peace/README.md`, `docs/duro/README.md`, or `docs/goodness/README.md`) — and for Peace, `DESIGN.md`.
3. Run `git status` and `git branch --show-current`. Work on your assigned feature branch, never directly on `main`.
4. Finish only your current milestone and run its verification commands before committing.

---

## 1. Developer Identity & Workspace Boundaries

| Human | Role | GitHub | Owns (Write Access) | Read-Only / Do Not Edit |
|---|---|---|---|---|
| **Peace** (Oluwanifemi Ojewusi) | Frontend, UI/UX, Branding & Demo | `Peaceyy28` | `frontend/**`, `DESIGN.md`, `docs/peace/**` | `backend/**`, `payments/**`, `fixtures/**` |
| **Taiwo / DuroT** (Taiwo Durotoluwa) | Backend, Postgres DB, Auth, Escrow & AI Sorter | `taiwodurotoluwa-svg` | `backend/**`, `fixtures/**`, `docs/duro/**` | `frontend/**`, `DESIGN.md`, `payments/**` (except `payments/contracts.py` via agreed PR) |
| **Goodness** (Goodness Adewole) | Novac Payments & API Integration | `Goodyness-dev` | `payments/**`, `docs/goodness/**` | `frontend/**`, `DESIGN.md`, `backend/**` |

**Shared files (`AGENTS.md`, `PROJECT_PLAN.md`, `docs/shared/**`, `payments/contracts.py`, `.env.example`):**
- Never change a field name, enum value, or endpoint signature unilaterally.
- Log any needed contract change in `docs/requests.md` first and get confirmation from the affected developer(s).
- **Creative Override:** Peace (`Peaceyy28`) may edit `DESIGN.md` unilaterally for product name, colors, fonts, copy, and visual layout without waiting on PR approval.

---

## 2. Hard Fintech & Engineering Rules (Violating These Breaks Money Safety)

1. **Contract is law:** `docs/shared/02-api-contracts.md` and `payments/contracts.py` are the single source of truth. All API JSON fields are `snake_case`.
2. **All money is integer kobo (`BIGINT`):** Never use floats (`float`) for money in DB or Python calculations (`₦12,500` = `1250000` kobo). Convert to Naira **only** at the Novac HTTP client boundary (per Goodness's live sandbox check) or UI currency formatter.
3. **Zero SQLAlchemy in `payments/`:** `payments/` must **never** import `backend` or `sqlalchemy`. Communicate strictly through `PaymentDomainPort` in `payments/contracts.py`.
4. **Atomic DB guards & anti-theft checks for money:**
   - Never check-then-act in Python for payment confirmation. Always assert `result.amount_kobo == order.total_paid_kobo` first, then run an atomic conditional `UPDATE ... WHERE novac_reference = :ref AND status = 'PENDING_PAYMENT'`.
   - Mask `external_ref` in public `escrow_ledger` responses (`OAU-RICE-***3D4E`), and enforce `order.student_id == actor.user_id` (or `ADMIN`) before returning `pickup_code` from `GET /api/payments/verify/{ref}` (`403 FORBIDDEN` otherwise).
   - Always lock `payout_status = 'IN_PROGRESS'` and `payout_reference` (`UNIQUE`) in DB *before* calling Novac `POST /api/v1/transfers`.
5. **Webhook as trigger, Verify as truth:** `POST /api/payments/webhooks/novac` MUST extract `transactionReference` and immediately call `GET /api/v1/checkout/{ref}/verify` server-to-server. Never trust webhook body status alone. Always return HTTP `200 OK` for valid/idempotent events.
6. **Never expose secrets:** Never commit `.env` or `NOVAC_SECRET_KEY`. Never pass `NOVAC_SECRET_KEY` to `frontend/`. Update `.env.example` with placeholders only.
7. **Honest sandbox behavior:** Never fake Novac Checkout, Verify, Webhooks, or Bank List. If Novac Sandbox restricts Transfers or Refunds due to pending KYC, use the explicit `NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT` env flag and log the real Novac response honestly.
8. **AI Sorter must never crash uploads:** Always run Gemini Flash with a `2.5s` timeout and silent fallback to the deterministic Python keyword/synonym classifier.
9. **Backend owns `allowed_actions`:** Peace binds action buttons directly to `allowed_actions.*` returned by the API — never duplicate escrow state-machine rules in frontend JS.
10. **No scope creep:** Stick strictly to the locked 5 views and 8 tables. Put extra ideas in `docs/requests.md` under *Parking Lot*.

---

## 3. Git Workflow & Branch Discipline

- Always branch from latest `main`:
  - Peace: `feat/p1-shell-design`, `feat/p2-market-demand`, `feat/p3-pool-checkout`, `feat/p4-orders-passes`, `feat/p5-ops-demo`
  - Taiwo: `feat/d1-db-contracts`, `feat/d2-auth-suppliers`, `feat/d3-ai-pools`, `feat/d4-escrow-bridge`, `feat/d5-deploy-qa`
  - Goodness: `feat/g1-novac-probe-client`, `feat/g2-checkout-verify`, `feat/g3-webhooks-banks`, `feat/g4-payouts-refunds`, `feat/g5-live-qa`
- Conventional commits: `feat(frontend): ...`, `feat(backend): ...`, `feat(payments): ...`, `fix(...): ...`, `test(...): ...`, `docs(...): ...`.
- Never force-push `main`. Pull `main` before merging.
- **Note for Windows + proxy environments:** If `git push` hits a `schannel` cert error inside an IDE agent shell, use `git -c http.sslBackend=openssl -c "http.sslCAInfo=$env:SSL_CERT_FILE" push` (or push from a regular PowerShell terminal).

---

## 4. Verification Baseline (Every Milestone)

- **Backend (`backend/`):** `pytest -q` passes + Swagger `/docs` loads with 0 schema errors.
- **Payments (`payments/`):** `pytest payments/tests -q` passes (with `MockNovacClient` + `FakePaymentDomainPort`) + live Novac sandbox smoke tests documented in `docs/goodness/`.
- **Frontend (`frontend/`):** `npm run build` passes cleanly, `0` browser console errors, mobile responsive down to `375px`, accessible status badges (color + icon + text label).
