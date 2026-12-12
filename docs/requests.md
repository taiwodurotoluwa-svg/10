# Cross-Developer Requests & Parking Lot

> **Rule:** Never edit another developer's folder directly (`frontend/`, `backend/`, `payments/`). Log any needed contract change or cross-team dependency here and ping them in WhatsApp.

---

## Open Contract / Integration Requests

| ID | Date (WAT) | From | To | Request | Status | Resolution |
|---|---|---|---|---|---|---|
| R1 | Sat 12 Dec | Taiwo | Goodness | Confirm (a) Novac Sandbox amount unit (Naira vs Kobo), (b) exact query param Novac appends to `redirectUrl` (`transactionReference` vs `reference`), (c) whether `POST /api/v1/refund` takes checkout `novac_reference` or `novac_transaction_id`, and (d) Transfers/Refunds/Bank Verify sandbox limits | `OPEN` | *Pending Goodness G1 probe* |
| R2 | Sat 12 Dec | Taiwo | Peace | Confirm chosen product name & update `DESIGN.md` §1 | `OPEN` | *Pending Peace P1* |

---

## Parking Lot (Post-Hackathon / Cut-List — Do NOT Build Before Core Demo Works)

- Live SMTP delivery for `@student.oauife.edu.ng` OTPs (use `SANDBOX_SHOW_OTP_HINT=true` during hackathon).
- Google OAuth restricted to `hd=student.oauife.edu.ng`.
- Binary image uploads to Supabase Storage / Cloudinary (use image URLs + category cover fallbacks).
- Live camera QR scanner (display QR SVG + type 6-char pickup code).
- Top Students Campus Bulk Savers leaderboard.
- Supplier 5% Commitment Bond for pools > ₦150,000.
