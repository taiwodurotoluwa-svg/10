# Project `10` — GDG OAU Builders Jam Hackathon (2026)

> **Event:** GDG OAU Builders Jam Hackathon (`build.gdgoau.com`)  
> **Hackathon Window:** Mon, Dec 7 – Tue, Dec 15, 2026  
> **Submission Deadline:** **Tue, Dec 15, 2026 at 11:59 PM WAT**  
> **Prizes:** ₦225,000 total (1st: ₦100,000 · 2nd: ₦75,000 · 3rd: ₦50,000)  
> **Status:** Kickoff & Ideation (Repo codename `10` — rename once product name is locked)

---

## 1. Official Rules & Judging Rubric (Non-Negotiables)

### Mandatory Rules
1. **Team of exactly 3 builders**, and the **team lead must be an OAU student**.
2. **Working Novac Payment API integration is mandatory** — projects without working Novac payments are **disqualified / not judged**.
3. **Working software only** — not slides, mockups, or bare ideas.
4. **Original work only.**
5. **Registration Gate (CRITICAL):** Every single member (all 3) MUST sign up for a Novac account using the official GDG OAU referral link and upload a PNG/JPG screenshot showing their Novac account email on `build.gdgoau.com/register`. If any teammate's screenshot is missing or rejected, the **Final submission** button stays disabled.
   - Official tracked Novac signup link:  
     `https://www.app.novacpayment.com/register?utm_source=gdgife-builder-jam&utm_medium=community&utm_campaign=devrel`

### Judging Criteria (100%)
| Weight | Criterion | What Wins Points |
|---:|---|---|
| **40%** | **Technical Implementation** | Clean code, reliability, real end-to-end **Novac Payment API** integration (checkout + server-side verification + webhooks/payouts/splits) |
| **20%** | **Creativity & Innovation** | Original approach, thoughtful UX, smart use of Novac features beyond a bare checkout button |
| **20%** | **Campus Impact** | Solves an everyday, tangible OAU student pain point |
| **20%** | **Presentation & Demo** | Clear, confident live walkthrough + crisp demo video |

### Required `/submit` Deliverables (Tue, Dec 15 @ 11:59 PM WAT)
- [ ] **Project Name** (2–80 chars)
- [ ] **About your project** (10–1,000 chars)
- [ ] **Why this project?** — OAU campus impact (10–1,000 chars)
- [ ] **How you used Novac** — exact endpoints & payment flows (10–1,000 chars)
- [ ] **Live Project Link (`https://`)** — **REQUIRED** by the submit form
- [ ] **Demo Video / Slides Link (`https://`)** — **REQUIRED** (YouTube/Loom/Drive)
- [ ] **Product Screenshot (PNG/JPG, < 1 MB)** — **REQUIRED**
- [ ] **GitHub Repository Link (`https://`)** — strongly recommended (mentioned in FAQ)

---

## 2. Team & Ownership

| Member | GitHub | Assigned Part | Primary Folder(s) |
|---|---|---|---|
| **Taiwo Durotoluwa** | `@taiwodurotoluwa-svg` | *TBD (assign Part 1, 2, or 3)* | *TBD* |
| **Peace (Oluwanifemi Ojewusi)** | `@Peaceyy28` | *TBD (assign Part 1, 2, or 3)* | *TBD* |
| **Goodness (Goodness Adewole)** | `@Goodyness-dev` | *TBD (assign Part 1, 2, or 3)* | *TBD* |

*(Fill in the **Assigned Part** column right after your kickoff sync so nobody edits the same folder without coordinating.)*

---

## 3. OAU Campus + Novac API Idea Shortlist (Pick 1 Tonight)

Every option below is scoped for **4 days**, solves a **real OAU campus pain point**, and uses **deep Novac API features** (to maximize the 40% Technical score):

1. **OAU Dues, Levies & Event Pass Hub (Checkout + Split Payments + Webhooks + QR Receipts)**
   - **Campus Pain:** Departmental, faculty, fellowship, and hostel dues on OAU rely on chaotic bank-transfer screenshots, fake receipts, and treasurers manually reconciling WhatsApp chats.
   - **Novac Superpower:** Students pay via **Novac Checkout / Virtual Account** → **Webhooks** auto-verify and issue verifiable QR pass/receipts → **Split Payments** automatically route funds (e.g., Faculty vs. Department vs. Association) with live treasurer reconciliation.
2. **Campus Food & Errand Escrow (New Buka / Sub / Gate Delivery) (Checkout + Payouts + Refunds)**
   - **Campus Pain:** Paying campus food vendors or student errand runners upfront carries flaking/dispute risk, while pay-on-delivery hurts vendors.
   - **Novac Superpower:** Buyer pays via **Novac Checkout** → order enters escrowed status → buyer shares a 4-digit release PIN on delivery → backend triggers **Novac Payouts** (or split between vendor & runner) and supports 1-click **Novac Refunds** if cancelled.
3. **Hostel & Lodge Group Bill Pool (Virtual Accounts + Webhooks + Novac Bills API)**
   - **Campus Pain:** Roommates (Awo, Faj, Angola, Mozambique, Moremi, Maintenance/Asherifa lodges) constantly chase contributions for light units, shared data/Wi-Fi, or group purchases.
   - **Novac Superpower:** Create a group pool with a shared **Payment Link / Dedicated Virtual Account** → track who paid live via **Webhooks** → automatically purchase **Electricity / Data / Airtime** directly through the **Novac Bills API** once the goal is reached.
4. **Verified OAU Student Marketplace (Textbooks, Lab Coats, Past Questions & Services) (Checkout + Split Payments)**
   - **Campus Pain:** Fragmented WhatsApp status/group selling with scam risk and no searchable catalog.
   - **Novac Superpower:** Verified student listings + **Novac Checkout** + **Split Payments** for automatic seller settlement + instant digital receipt/pickup code.

---

## 4. Task Division — Three Main Parts

To build fast in 4 days without blocking each other, work is split into **3 independent parts** connected by a shared API contract (`docs/api-contract.md`).

### Part 1 — Frontend & UI (`frontend/`)
**Goal:** Build a fast, mobile-first, judge-ready web app that feels like a real OAU campus product.

- [ ] **P1.1 Project & Design Setup:** Initialize frontend app (e.g., Next.js / React + Tailwind), color tokens, typography, mobile-first navigation shell.
- [ ] **P1.2 Core User Flows (Mock-First):** Build all main screens (Landing/Hero, Auth/Onboarding, Main Campus Flow, History/Dashboard) against typed mock fixtures so UI never waits on the backend.
- [ ] **P1.3 Payment UX States:** Build clean checkout trigger, payment redirect/callback landing page (`/payment/callback`), loading/verifying spinner, success receipt (with QR/reference), and graceful failure/retry UI.
- [ ] **P1.4 API Integration:** Swap mock adapter for live backend API endpoints once Part 2 & Part 3 endpoints are ready.
- [ ] **P1.5 Live Frontend Deployment:** Deploy to an **`https://`** URL (Vercel / Netlify) and verify mobile + desktop responsiveness.

---

### Part 2 — Backend & Database (`backend/`)
**Goal:** Own the database schema, authentication, core domain logic, transaction ledger, and stable REST API.

- [ ] **P2.1 API Contract & Schema Freeze:** Define `docs/api-contract.md` (request/response JSON shapes + error format) and DB models (Users, Core Campus Entities, `Transactions` ledger with `reference`, `amount`, `status`, `novac_payload`, `created_at`).
- [ ] **P2.2 Backend Scaffold & Auth:** Set up server (FastAPI / Express / NestJS / Next.js API), CORS, environment validation, and lightweight auth (student email/matric or Google/JWT).
- [ ] **P2.3 Core Domain CRUD Endpoints:** Implement create/list/detail/update endpoints for the chosen OAU campus workflow.
- [ ] **P2.4 Payment State Machine & Idempotency:** Enforce clean state transitions (`PENDING` → `PAID` → `FULFILLED` / `FAILED` / `REFUNDED`) so duplicate webhook calls or browser refreshes can never double-credit or break state.
- [ ] **P2.5 Live Backend & DB Deployment:** Deploy backend + hosted DB (Render / Railway / Supabase / Neon) behind `https://`, configure CORS for Part 1's live domain, and expose `/health`.

---

### Part 3 — Novac Payments, Integration & Demo (`payments/` + `docs/`)
**Goal:** Nail the mandatory **40% Technical / Novac Payment API** requirement, glue the whole stack together, and package a winning submission.

- [ ] **P3.1 Novac Merchant & Sandbox Config:** Set up Novac Test API keys (`NOVAC_PUBLIC_KEY`, `NOVAC_SECRET_KEY`), configure callback URL and webhook endpoint in Novac Dashboard.
- [ ] **P3.2 Novac Service Module:** Build clean server-side client against `https://api.novacpayment.com/` covering:
  - Initiate Checkout / Payment Link with unique `transaction_reference`
  - Server-side **Verify Transaction** by reference (never trust redirect params alone!)
  - At least 1 high-impact value-add Novac flow (e.g., **Split Payment**, **Dedicated Virtual Account**, **Payouts**, **Refunds**, or **Bills API**)
- [ ] **P3.3 Webhook Handler & Verification:** Implement `POST /api/webhooks/novac` returning HTTP `200 OK`, validating source IP (`18.233.137.110` per Novac docs), verifying transaction status server-side, and updating Part 2's ledger idempotently.
- [ ] **P3.4 End-to-End Payment QA:** Test full flow using Novac's official test cards (Success + Decline + 3DS OTP) on both local and live deployed `https://` URLs.
- [ ] **P3.5 Demo, Submission & Polish:**
  - Confirm all 3 teammates' Novac signup screenshots are approved on `build.gdgoau.com`.
  - Capture clean working screenshot (< 1 MB) and record a crisp 2-minute demo video showing real Novac checkout + verification live.
  - Draft and finalize all `/submit` fields before **Tue, Dec 15 @ 11:59 PM WAT**.

---

## 5. 4-Day Sprint Schedule (Dec 11 – Dec 15, 2026)

| Day | Focus | Key Milestone |
|---|---|---|
| **Fri, Dec 11 (Tonight)** | Registration + Ideation + Contract | All 3 sign up on Novac (referral link) & `build.gdgoau.com`; pick idea, stack, and Part 1/2/3 owners; freeze `docs/api-contract.md`. |
| **Sat, Dec 12** | Parallel Core Build | Part 1 builds UI w/ mocks; Part 2 builds DB + CRUD; Part 3 gets live Novac Test Checkout + Verify + Webhook working. |
| **Sun, Dec 13** | Integration + **5:00 PM WAT Live AMA** | Wire FE ↔ BE ↔ Novac end-to-end; bring any Novac sandbox/webhook questions to the **5:00 PM WAT Live AMA & Troubleshooting** session! |
| **Mon, Dec 14** | Deploy + Hardening | Deploy live `https://` FE + BE; run full end-to-end test payments (success, fail, webhook, receipt); fix edge cases. |
| **Tue, Dec 15** | Demo + Submission (**11:59 PM WAT**) | Record demo video, take screenshot, save `/submit` draft by **6:00 PM WAT**, verify everything live, lock **Final Submission** well before midnight. |

---

## 6. Novac Payment API Quick Reference

- **Docs Portal / LLM Index:** `https://developer.novacpayment.com/llms.txt` (and `https://novacpayment.mintlify.site`)
- **Base URL (Test & Production):** `https://api.novacpayment.com/` *(environment is determined by Test vs. Live API keys)*
- **Auth Header:** `Authorization: Bearer <NOVAC_SECRET_KEY>` (server-side only — never expose Secret Key in frontend code!)
- **Official Webhook Whitelist IP:** `18.233.137.110` (must always return `200 OK`; retries 3× every 5s on non-200)
- **Official Sandbox Test Credentials:**
  - **Success Card:** `5555555555554444` · Exp `12/30` · CVC `123` · PIN `1234`
  - **Failed/Declined Card:** `1234567898765432` · Exp `12/30` · CVC `455` · PIN `567`
  - **3DS / OTP:** Any 6 digits (e.g., `123456`)

---

## 7. Git & Repo Workflow

```text
10/
├── frontend/          # Part 1 — UI & client app
├── backend/           # Part 2 — Core API & database
├── payments/          # Part 3 — Novac API client, webhooks & payment tests (or module inside backend/)
├── docs/              # Shared API contract, architecture notes & demo assets
├── PROJECT_PLAN.md    # This master plan
├── .env.example       # Template env vars (NEVER commit real .env)
└── README.md          # Repo overview & run instructions
```

- Work on dedicated branches so merges stay clean:
  - `part1/frontend`
  - `part2/backend`
  - `part3/novac-integration`
- Never commit `.env` or Novac secret keys. Always keep `.env.example` updated when adding variables.
- Pull `main` before opening a PR or merging at the end of each day.
