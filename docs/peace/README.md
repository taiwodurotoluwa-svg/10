# Frontend, UI/UX & Demo Playbook — Peace (`@Peaceyy28`)

**Developer:** Oluwanifemi (Peace) (`@Peaceyy28`, `oluwanifemipeace3@gmail.com`)  
**Workspace:** `frontend/`, `DESIGN.md`, `docs/peace/`  
**Locked Stack:** **Vite + React** (JavaScript or TypeScript — your choice!) + CSS / Tailwind CSS + `qrcode.react`  
**Deploy Target:** Vercel or Netlify (`https://` required by `build.gdgoau.com/submit`)

> [!NOTE]
> **Full Creative Authority (Just Like `OPEN BUILD AI`):**
> You own the **product name**, brand identity, colors, typography, layout, and demo video. Edit [`DESIGN.md`](../../DESIGN.md) freely to establish your aesthetic! The only fixed constraints are the **5 focused views + 2 modals**, **accessibility baseline** (never color alone for money/trust states), and binding buttons to `allowed_actions.*` from [`docs/shared/02-api-contracts.md`](../shared/02-api-contracts.md).

---

## Core Rules (Mock-First = Zero Blocking!)

1. **Start immediately with mocks (`VITE_USE_MOCKS=true`):** Read from `fixtures/marketplace_seed.json` and `fixtures/banks_ng.json` (copy/import into `frontend/src/fixtures/`). You do **not** wait on Taiwo's backend or Goodness's Novac keys to build and style all 5 views!
2. **Never duplicate backend escrow logic:** Bind every action button (`Join & Pay`, `Mark Ready`, `Verify Pickup Code`, `Release Payout`, `Report Issue`, `Rate Supplier`) directly to `pool.allowed_actions.*` and `order.allowed_actions.*`.
3. **Money formatting helper:** Every API money field is integer `*_kobo` (`1250000` → `₦12,500`). Write one shared `formatNaira(kobo)` helper (`Math.round(kobo / 100).toLocaleString("en-NG")`).
4. **Never touch `NOVAC_SECRET_KEY`:** Frontend only talks to Taiwo's FastAPI URL (`VITE_API_BASE_URL`) and redirects the user's browser to `payment_redirect_url` returned by `POST /api/payments/initiate`.

---

## Target Frontend Directory Tree (`frontend/`)

```text
frontend/
├── index.html
├── package.json
├── vite.config.js
└── src/
    ├── main.jsx
    ├── App.jsx                   # Router across the 5 focused views
    ├── styles/
    │   └── tokens.css            # Your DESIGN.md CSS variables & theme
    ├── api/
    │   ├── client.js             # Switches cleanly between VITE_USE_MOCKS & live FastAPI
    │   └── formatters.js         # formatNaira(kobo), status badge config
    ├── fixtures/                 # Copied from root /fixtures/*.json
    ├── components/
    │   ├── TopBar.jsx            # Brand + Nav + 1-Click Judge Sandbox Switcher + Auth Trigger
    │   ├── AuthModal.jsx         # @student.oauife.edu.ng + Matric OTP gate + Judge Sandbox
    │   ├── PoolCard.jsx          # Supply Pool card (image, Save %, slot bar, verified supplier)
    │   ├── RequestItemModal.jsx  # Modal 1: Item + budget -> instant AI Sort & Match banner!
    │   ├── RateSupplierModal.jsx # Modal 2: 1-5 stars (unlocked after verified pickup)
    │   └── PickupPassCard.jsx    # QR SVG + 6-char Pickup Code + Inspect-first safety warning
    └── pages/
        ├── MarketplacePage.jsx   # View 1: Supply Pools Showcase + Top Verified Suppliers strip
        ├── DemandBoardPage.jsx   # View 2: AI-Clustered Demand Pools + Claim button (Supplier)
        ├── PoolDetailPage.jsx    # View 3a: Escrow Stepper + Itemized Fee + Join via Novac
        ├── PaymentCallback.jsx   # View 3b: Auto-verifies ?reference=... & routes to /orders
        ├── MyOrdersPage.jsx      # View 4: Pickup Passes, Report Issue, Rate Supplier
        └── OpsHubPage.jsx        # View 5: Supplier Portal (Bank Verify, Publish, Pickup Code, Payout) & Admin Panel
```

---

## Milestones (`P1` – `P5`)

### P1 — Vite + React Shell, Brand Name, `DESIGN.md` & Judge Switcher
**Branch:** `feat/p1-shell-design`
- [ ] Pick the final **Product Name** and update `DESIGN.md` §1 (colors, fonts, vibe).
- [ ] Scaffold `frontend/` with Vite + React (`npm create vite@latest . -- --template react`), install `react-router-dom` and `qrcode.react`.
- [ ] Build `TopBar`, `AuthModal` (shows real `@student.oauife.edu.ng` + Matric input + OTP step + 1-click **Judge Sandbox Switcher**: `Student | Verified Supplier | Admin`), and `api/client.js` with `VITE_USE_MOCKS=true`.
- [ ] **Persist Auth Across Novac Redirects:** Store JWT (`access_token`) and active user in `localStorage` so leaving to `novacpayment.com` and returning to `/payment/callback` never drops auth with a `401`.
- [ ] **Mock `client.js` Parity:** Wrap `fixtures/banks_ng.json` in `{ ok: true, data: ... }` and dynamically recompute `allowed_actions` on mock pools/orders whenever the Judge Sandbox role switches (`STUDENT | SUPPLIER | ADMIN`).
- **Acceptance:** Loads cleanly at `http://localhost:5173`, switching Judge Sandbox roles updates nav/permissions smoothly, 0 console errors, responsive at `375px` and `1440px`.

### P2 — View 1 (Supply Marketplace `/`) & View 2 (Demand Board `/demand`)
**Branch:** `feat/p2-market-demand`
- [ ] Build Supply Pool grid with category pills (`All`, `Foodstuffs & Groceries`, `Academics & Lab Gear`, `Hostel & Utilities`, `Exam-Break Transport`, `Essentials`), savings pill (`Save ₦3,500 · 22%`), live slot progress bar, verified supplier badge (`✓ Verified · ★ 4.9 · 100%`), and compact **Top Verified Suppliers** strip.
- [ ] Build Demand Board (`/demand`) + **RequestItemModal** (zero location fields!) displaying instant AI category sort + **either** *"🔥 Match Found! Join Supply Pool"* **or** *"Added to Demand Pool"*.
- [ ] Show **"Claim & Convert to Supply Pool"** CTA on Demand Pools when role is `SUPPLIER`.

### P3 — View 3 (Pool Detail `/pools/:id` & Payment Callback `/payment/callback`)
**Branch:** `feat/p3-pool-checkout`
- [ ] Build Escrow Progress Stepper (`Funding → Escrowed → Pickup Ready → Settled`), itemized fee breakdown (`Slot Price + Checkout/Escrow Fee = Total`, computing multi-slot fee via `Math.max(10000, Math.floor(slot_price_kobo * qty * 0.02))`), **"Join & Pay via Novac"** button (`allowed_actions.can_join`), **"Share to WhatsApp"** copy button, and live escrow ledger preview.
- [ ] **Before redirecting to `payment_redirect_url`**, save `novac_reference` to `sessionStorage.setItem("last_pending_novac_ref", novac_reference)`.
- [ ] Build `/payment/callback`: read reference from `reference || transactionReference || trxref || sessionStorage.getItem("last_pending_novac_ref")`, call `GET /api/payments/verify/{ref}` (with JWT from `localStorage`), show verifying spinner → verified success card → redirect cleanly to `/orders` (or retry state if failed).

### P4 — View 4 (My Orders & Pickup Passes `/orders`) + View 5 (Supplier & Admin Hub `/supplier`, `/admin`)
**Branch:** `feat/p4-orders-passes`
- [ ] Build `PickupPassCard` (QR SVG via `qrcode.react`, bold monospace 6-char Pickup Code `OAU-7K4M`, *"Inspect item first before sharing code!"* banner, **Report Issue / Freeze Escrow** button, and **RateSupplierModal** bound to `allowed_actions.can_rate_supplier`).
- [ ] Build Supplier Portal (`/supplier`):
  - Onboarding form with live **Novac Bank Dropdown** (`GET /api/payments/banks`) + **"Verify Bank Account"** button returning green NIBSS legal name.
  - Private supplier analytics strip (units sold, students served, fulfillment %, rating, top items, private revenue).
  - **"Publish Supply Pool"** form (prefillable when claiming a Demand Pool!).
  - Active pool controls: **"Mark Ready for Pickup"**, **6-Char Pickup Code Verifier**, and **"Release Novac Payout"** (`allowed_actions.can_trigger_payout`).
- [ ] Build Admin Panel (`/admin`): Pending Suppliers (`Approve` / `Ban`), Active Pools (`Simulate Deadline Expiry → Novac Auto-Refund`), Disputed Pools (`Refund & Strike` vs `Release`).

### P5 — Live API Hookup, Vercel Deploy & Winning 2-Minute Demo Video
**Branch:** `feat/p5-ops-demo`
- [ ] Flip `VITE_USE_MOCKS=false`, point `VITE_API_BASE_URL` at Taiwo's live Render/Railway HTTPS backend, and test full live Novac checkout + callback + pickup code + payout + refund.
- [ ] Deploy `frontend/` to **Vercel / Netlify** (`https://`) — add SPA rewrite (`vercel.json` so `/payment/callback` and `/pools/:id` never 404 on refresh!).
- [ ] Capture clean product screenshot (**PNG/JPG < 1 MB**) and record the **2-minute Demo Video** (`https://` YouTube/Loom):
  1. **0:00–0:20:** OAU student gate (show `outsider@gmail.com` rejected → switch to verified OAU student).
  2. **0:20–0:45:** Post an item on Demand Board → AI instantly auto-sorts & matches an open Supply Pool!
  3. **0:45–1:25:** Join Supply Pool → **Live Novac Checkout** with test card `5555555555554444` + OTP `123456` → callback verifies → **Pickup QR Pass + 6-char code** appears!
  4. **1:25–1:45:** Switch to Verified Supplier (show live Novac Bank Verification badge) → enter student's 6-char code → hit ≥70% threshold → fire **Novac Payout (`POST /api/v1/transfers`)**!
  5. **1:45–2:00:** Show buyer submitting verified 5-star rating + Admin triggering **Deadline Expiry → Novac Auto-Refund (`POST /api/v1/refund`)** on an unfilled pool.
