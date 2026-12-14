---
version: 1.1.0
name: TBD (Peace to Finalize — Configurable in frontend/src/config/brand.js)
theme: Sunlit Great-Ife Fintech (A+B Hybrid)
description: Two-sided OAU campus bulk-buying platform (Supply Pools + Demand Pools) powered by AI auto-sorting and Novac Payment API escrow. Peace holds full creative authority over brand identity, visual theme, typography, colors, and spatial layout.
---

# DESIGN.md — Frontend Design System & Creative Authority (`Peaceyy28`)

## 0. Creative Authority & Freedom (`Peaceyy28`)

**Peace (`@Peaceyy28`) holds 100% creative authority** over:
- The **Product Name**, tagline, logo/wordmark, and brand voice
- Color palette, surface tokens, dark/light theme choice, borders, shadows, and motion
- Typography pairings (display, body, monospace for kobo/refs/pickup codes)
- Layout composition, card styling, iconography, and demo presentation aesthetics

> [!NOTE]
> **How this doc works (same flexible pattern as `OPEN BUILD AI`):**
> Nothing below locks you into specific colors, fonts, or pixel layouts. Edit Section 1 freely to define your own tokens and aesthetic! The only fixed requirements are the **5 functional routes**, **2 modals**, **accessibility baseline**, and **`allowed_actions` / `snake_case` contract bindings** in `docs/shared/02-api-contracts.md`.

---

## 1. Brand Identity & Design Tokens *(Sunlit Great-Ife Fintech — A+B Hybrid)*

- **Product Name:** *TBD — Peace to finalize later* (centralized in `frontend/src/config/brand.js` so renaming updates every header, title, and WhatsApp share copy at once).
- **One-Line Tagline:** *"Pool together on OAU. Save 20–35%, protected by Novac escrow."*
- **Visual Vibe:** **Sunlit Great-Ife Fintech (A+B Hybrid)** — combines warm sunlit ivory paper (`#FAF8F4`), expressive editorial typography (`Bricolage Grotesque` + `DM Sans` + `JetBrains Mono`), and crisp fintech trust signals anchored in Great Ife Forest Emerald (`#0A5C36`), Burnt Terracotta-Amber savings highlights (`#C2410C` / `#D97706`), and Cobalt Escrow lock states (`#1D4ED8`).
- **Styling Stack:** Plain CSS with CSS custom properties (`frontend/src/styles/tokens.css` + modular component/page stylesheets).

### CSS Custom Properties (`frontend/src/styles/tokens.css`)
```css
:root {
  --brand-primary: #0a5c36;
  --brand-primary-hover: #08482a;
  --brand-primary-soft: #e6f4ec;
  --brand-accent: #c2410c;
  --brand-accent-soft: #fff1eb;
  --surface-canvas: #faf8f4;
  --surface-card: #ffffff;
  --surface-subtle: #f3efe7;
  --border-subtle: #e5dfd3;
  --border-strong: #cfc6b4;
  --ink-primary: #18221d;
  --ink-muted: #5a655e;
  --status-funding: #b45309;
  --status-escrow: #1d4ed8;
  --status-success: #0a5c36;
  --status-warning: #c2410c;
  --status-danger: #b91c1c;
}
```

---

## 2. Multi-Modal Status Signals (Accessibility Baseline)

Never rely on color alone for money or trust states — pair **color + icon + plain-English label**:

| Backend Status Enum | Plain-English Badge | Suggested Icon | Visual Intent |
|---|---|---|---|
| `FUNDING` | Filling Slots | `●` / progress bar | Active group buy accepting payments |
| `ESCROWED_LOCKED` | Escrowed in Novac | `🔒` | Minimum met; money locked safely |
| `READY_FOR_PICKUP` | Ready at Pickup Hub | `📦` | Supplier stocked; buyers confirm pickup |
| `SETTLED` | Completed & Paid Out | `✓` | Pickup confirmed; supplier paid via Novac |
| `DISPUTED` | Escrow Frozen (Dispute) | `⚠` | Payout frozen pending Admin review |
| `EXPIRED_REFUNDED` | Expired — Refunded | `↩` | Pool didn't fill; Novac refunded buyers |
| `DEFAULTED_REFUNDED` | Defaulted — Refunded | `⛔` | Supplier defaulted; buyers refunded |

---

## 3. The 5 Focused Views + 2 Modals (Functional Scope)

Keep the app tight and polished around these **5 routes + 2 modals** (zero bloat!):

### Global Top Bar (Every Page)
- Brand wordmark + navigation links (`Supply Pools`, `Demand Board`, `My Passes`, `Supplier / Admin`).
- **Judge Sandbox 1-Click Switcher:** Compact pill/dropdown (`Demo as: Student | Verified Supplier | Admin`) so Dec 16–17 judges can test every role effortlessly without getting blocked by `@student.oauife.edu.ng`.
- Current user badge (`✓ Verified OAU Student · CSC/2023/045` or `Sign In`).

### View 1 — Home / Supply Marketplace (`/`)
- Category filter pills (exact canonical strings): `All`, `Foodstuffs & Groceries`, `Academics & Lab Gear`, `Hostel & Utilities`, `Exam-Break Transport`, `Essentials`.
- **Supply Pool Cards:** Product image (with category fallback), Title, **Savings Pill** (`Save ₦3,500 · 22%`), bulk slot price vs struck-through solo price, live slot progress bar (`7 / 10 slots`), pickup landmark & window, **Supplier Verified Badge** (`✓ Verified · ★ 4.9 · 100% fulfilled`), status badge, and CTA.
- Compact **"Top Verified Campus Suppliers"** strip (name, landmark, `★ rating`, `units_sold`, `unique_students_served`, `fulfillment_rate_pct`).

### View 2 — Demand Board (`/demand`) + Modal 1: "Request an Item"
- Live AI-clustered student wishlists (`"12 OAU students want 50kg Rice · Avg budget ₦13,000"`).
- **"Request an Item" Modal:** Simple form (`raw_item_text`, `quantity`, `target_price`) — **zero location fields!**
  - On submit, shows instant **AI Sort Result Banner**: category badge + AI/fallback tag + **either** *"🔥 Already available in Supply Pool X — Join Now!"* **or** *"Added to Demand Pool Y!"*
- When viewing as a **Verified Supplier**, open Demand Pools show a **"Claim & Convert to Supply Pool"** button (prefills the Publish Supply Pool form!).

### View 3 — Supply Pool Detail (`/pools/:id`) + Payment Callback (`/payment/callback`)
- Full pool showcase + transparent **Escrow Progress Stepper** (`Funding → Escrowed → Pickup Ready → Settled`).
- **Itemized Checkout Breakdown:** `Slot Price` + `Checkout & Escrow Fee` = `Total Payable` (explains why principal stays 100% intact in escrow!).
- **"Join & Pay via Novac"** button (bound to `allowed_actions.can_join`) → redirects to `payment_redirect_url`.
- **"Share to WhatsApp"** button (copies ready-made OAU hall invite text!).
- **`/payment/callback`:** Reads reference via `reference || transactionReference || trxref || sessionStorage.getItem("last_pending_novac_ref")` (with JWT persisted in `localStorage`), automatically calls `GET /api/payments/verify/{ref}`, displays verifying state → success/failed receipt → redirects cleanly to `/orders`.

### View 4 — My Orders & Pickup Passes (`/orders`) + Modal 2: "Rate Supplier"
- Lists the student's paid slots & statuses.
- **Hero Component — Pickup Pass Card:**
  - Generated **QR SVG** (`qrcode.react`) + large monospace **6-Char Pickup Code** (e.g., `OAU-7K4M`).
  - Clear safety callout: *"Inspect your goods at pickup FIRST — share this code with the supplier only when satisfied."*
  - **"Report Issue / Freeze Escrow"** button (bound to `allowed_actions.can_report_dispute`).
  - **"Rate Supplier (1–5 ★)"** button (bound to `allowed_actions.can_rate_supplier`) opening Modal 2.

### View 5 — Operations Hub (`/supplier` & `/admin`)
- **Supplier Tab (`/supplier`):**
  - **Onboarding Form** (for unverified/new suppliers): `supplier_type`, `business_name`, `whatsapp_phone`, `campus_landmark`, optional `matric_no`, live **Novac Bank Dropdown** (`GET /api/payments/banks`), 10-digit account input + **"Verify Bank Account"** button returning green NIBSS legal name (`✓ Bank Verified by Novac`).
  - **Private Supplier Stats Bar:** Units sold, unique students served, fulfillment %, rating, top 3 items, and private total earnings (`total_revenue_kobo`).
  - **Publish Supply Pool Form** (title, description, image URL, solo price, bulk slot price, min/max slots, pickup point & window, deadline — AI auto-sorts category!).
  - **Active Pool Controls:** **"Mark Ready for Pickup"** (`allowed_actions.can_mark_ready`), **6-Char Buyer Pickup Code Verifier** (`allowed_actions.can_verify_pickup_code` showing live `Confirmed X/Y`), and **"Release Novac Payout"** (`allowed_actions.can_trigger_payout`).
- **Admin Tab (`/admin`):**
  - **Pending Suppliers Queue:** Bank-verified name vs applicant details + 1-click **`Approve`** / **`Ban`** (ban rejects fraudulent pending applications too and blacklists bank/phone/email).
  - **Pool Escrow Controls:** **`Simulate Deadline Expiry → Novac Auto-Refund`** (great for live demo!), **Disputed Pools** (`Refund Buyers & Strike Supplier` vs `Resolve & Release`), and **Suspend / Ban Supplier** (`BANNED` + blacklists bank/phone/email).

---

## 4. Contract Binding Rule (`allowed_actions`)

Every Supply Pool and Slot Order from the backend includes an `allowed_actions` object. Always bind CTA visibility/enabled states directly to `allowed_actions.*` instead of re-writing status `if/else` chains in React.

---

## 5. Responsive & Demo Polish Standards
- Works smoothly from **375px mobile** (how OAU students open WhatsApp pool links!) up to **1440px desktop**.
- Zero console errors, visible keyboard focus rings, graceful loading skeletons & error toasts.
- **Mock-First Mode:** `VITE_USE_MOCKS=true` loads straight from `fixtures/marketplace_seed.json` so Peace can design, build, and rehearse the entire demo without waiting on live APIs.
