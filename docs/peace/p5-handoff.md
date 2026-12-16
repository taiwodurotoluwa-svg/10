# Milestone P5 — Live API Handoff, Vercel Config & Demo Script

## 1. Deployment Environment Checklist (For Taiwo)

Do **not** leave `VITE_USE_MOCKS=true` in production.

### Vercel Project Settings (`frontend/` root directory)
- **Framework Preset:** Vite
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **SPA Rewrite:** Handled by `frontend/vercel.json` (`/(.*) -> /index.html`), required so external Novac redirects back to `/payment/callback?reference=...` do not 404.
- **Environment Variables:**
  - `VITE_API_BASE_URL` = `https://oau-bulkbuy-api.onrender.com` *(exact Render URL, no trailing slash)*
  - `VITE_USE_MOCKS` = `false` *(also automatically defaults to `false` when `VITE_API_BASE_URL` is set and `VITE_USE_MOCKS` is omitted)*

### Render Backend Settings (`backend/`)
- Add the exact Vercel deployment URL (e.g. `https://<your-app>.vercel.app`) to `CORS_ORIGINS` (comma-separated if testing localhost + Vercel together).
- Confirm `ENABLE_SANDBOX_LOGIN=true` on staging/sandbox if judges will use the hidden `?demo=1` quick switcher against live FastAPI (`/api/auth/sandbox-login`).
- Keep `NOVAC_SECRET_KEY` strictly on Render (never in `frontend/`).

---

## 2. Clean Production UI vs. Judge Quick Access (`?demo=1`)

- Normal visitors opening `/` see **only** the clean `@student.oauife.edu.ng` OTP sign-in flow (zero hackathon/sandbox clutter).
- Opening `https://<your-app>.vercel.app/?demo=1` unlocks **Quick account access** (`Student`, `Verified Supplier`, `Admin`) and persists it in `sessionStorage` for that browser tab across route changes (`/`, `/demand`, `/orders`, `/supplier`, `/admin`). Pass `?demo=0` to hide it again.

---

## 3. Live FastAPI End-to-End Smoke Verification

Once `VITE_API_BASE_URL` points to the live Render service and `VITE_USE_MOCKS=false`:
1. **Auth & Isolation:** Open `/` -> sign in via `?demo=1` as **Student** -> confirm `/admin` redirects away and Admin nav link is hidden.
2. **Marketplace & Demand AI:** Submit a demand request via **Request Item** modal -> confirm Gemini categorization (`normalized_item_key`, `category`, `display_title`) on `/demand`.
3. **Supplier Publish + Escrow Checkout:** Switch to **Verified Supplier** -> publish a pool with blank or HTTPS `image_url` -> switch back to **Student** -> join slot on `/pools/:id` -> complete Novac redirect back to `/payment/callback?reference=...` -> confirm auto-redirect / pickup code on `/orders`.
4. **Pickup Confirmation & Release:** On **Verified Supplier** (`/supplier`), mark pool ready, verify student's 6-char pickup code (`CONFIRMED_RECEIVED`), and release payout once confirmed threshold (`>= 70%` or `100%` for `<= 2` paid slots) is reached.
5. **Admin Controls:** On **Admin** (`/admin`), verify pending supplier queue, pool expiry refund trigger, and disputed pool resolution.

---

## 4. 2-Minute Demo Script & Hackathon Screenshot

- **Screenshot Deliverable (`< 1 MB`):** Capture full Marketplace (`/`) + live Pool Escrow page (`/pools/:id`) at `1440x900` showing real savings badges (`Save ₦...`), verified supplier tick, and escrow stepper.
- **0:00–0:25 Hook & Demand Clustering:** Show `/` campus market & Demand Board (`/demand`) grouping student requests ("beans", "drawing board", "rice") via Gemini AI so suppliers see real bulk demand before stocking.
- **0:25–0:55 Novac Escrow Join:** Student clicks a `FUNDING` pool -> reviews exact slot price + 2% escrow fee breakdown -> pays via Novac hosted checkout -> lands on `/payment/callback` and receives a single-use 6-char QR Pickup Pass on `/orders`.
- **0:55–1:30 Physical Verification & Safe Release:** Verified Supplier (`/supplier`) inspects goods on campus, marks ready, enters the student's 6-char pickup code -> reaches payout threshold -> triggers Novac NIBSS settlement to verified bank account.
- **1:30–2:00 Protection Guarantees:** Briefly highlight Admin `/admin` dispute freeze + automatic Novac refund if a `FUNDING` pool expires before `min_slots`, or if a supplier defaults after escrow lock.

---

## 5. Brand Identity (`R2` — Resolved)

- Finalized product name: **`BulkBuy`** (`frontend/src/config/brand.js`, `DESIGN.md` §1, `frontend/index.html`) with custom split-crate SVG emblem (`frontend/public/favicon.svg` + `frontend/src/components/BrandMark.jsx`).
