# Cross-Developer Requests & Parking Lot

> **Rule:** Never edit another developer's folder directly (`frontend/`, `backend/`, `payments/`). Log any needed contract change or cross-team dependency here and ping them in WhatsApp.

---

## Open Contract / Integration Requests

| ID | Date (WAT) | From | To | Request | Status | Resolution |
|---|---|---|---|---|---|---|
| R1 | Sat 12 Dec | Taiwo | Goodness | Confirm (a) Novac Sandbox amount unit (Naira vs Kobo), (b) exact query param Novac appends to `redirectUrl` (`transactionReference` vs `reference`), (c) whether `POST /api/v1/refund` takes checkout `novac_reference` or `novac_transaction_id`, and (d) Transfers/Refunds/Bank Verify sandbox limits | `RESOLVED` | See [`docs/goodness/sandbox-probe-results.md`](./goodness/sandbox-probe-results.md): **(a)** `naira` (`NOVAC_AMOUNT_UNIT=naira`). **(b)** `?reference=<ref>&status=<status>` (`reference`, not `transactionReference`). **(c)** Checkout `novac_reference` works directly (`200 OK`). **(d)** Banks (270 NG banks, 6-digit codes like `000014`), Bank Verify, and Refunds all pass in Test Mode; `POST /api/v1/transfers` works without KYC but is capped at `<= NGN 200` per transfer (`Test amount must not be greater than NGN 200.`), wallet starts at ₦1,000 (`₦50` fee). **Heads-up:** Test Mode `/checkout/{ref}/verify` returned `data.status="successful"` even on unpaid refs (`channel=""`, `redirectUrl` `status=pending`) — flagged for Sunday AMA. |
| R2 | Sat 12 Dec | Taiwo | Peace | Confirm chosen product name & update `DESIGN.md` §1 | `RESOLVED` | Finalized product name as **BulkBuy** in `frontend/src/config/brand.js`, `frontend/index.html`, `frontend/public/favicon.svg`, and `DESIGN.md` §1. |

---

## Parking Lot (Post-Hackathon / Cut-List — Do NOT Build Before Core Demo Works)

- Live SMTP delivery for `@student.oauife.edu.ng` OTPs (use `SANDBOX_SHOW_OTP_HINT=true` during hackathon).
- Google OAuth restricted to `hd=student.oauife.edu.ng`.
- Binary image uploads to Supabase Storage / Cloudinary (use image URLs + category cover fallbacks).
- Live camera QR scanner (display QR SVG + type 6-char pickup code).
- Top Students Campus Bulk Savers leaderboard.
- Supplier 5% Commitment Bond for pools > ₦150,000.
