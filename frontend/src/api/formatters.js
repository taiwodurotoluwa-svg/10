// Shared money, fee, category, and multi-modal status formatters
// Strictly aligned with docs/shared/02-api-contracts.md & DESIGN.md

export const CANONICAL_CATEGORIES = [
  "All",
  "Foodstuffs & Groceries",
  "Academics & Lab Gear",
  "Hostel & Utilities",
  "Exam-Break Transport",
  "Essentials",
];

/**
 * Formats integer kobo into Nigerian Naira string.
 * Shows 2 decimal places when kobo % 100 !== 0 so itemized breakdown sums stay exact.
 */
export function formatNaira(kobo) {
  const safeKobo = Number.isFinite(Number(kobo)) ? Math.round(Number(kobo)) : 0;
  const hasKobo = safeKobo % 100 !== 0;
  return `₦${(safeKobo / 100).toLocaleString("en-NG", {
    minimumFractionDigits: hasKobo ? 2 : 0,
    maximumFractionDigits: hasKobo ? 2 : 0,
  })}`;
}

/**
 * Shared Checkout & Escrow Fee Formula (matches backend 1:1 with integer math):
 * principal_kobo = slot_price_kobo * quantity
 * fee_kobo = max(10000, floor((principal_kobo * 2) / 100))
 */
export function computeCheckoutFeeKobo(slotPriceKobo, quantity = 1) {
  const qty = Math.max(1, Math.floor(Number(quantity) || 1));
  const unitKobo = Math.max(0, Math.round(Number(slotPriceKobo) || 0));
  const principal = unitKobo * qty;
  return Math.max(10000, Math.floor((principal * 2) / 100));
}

/**
 * Multi-modal Supply Pool status metadata (color tone + icon key + plain-English label).
 */
export const POOL_STATUS_META = {
  FUNDING: {
    label: "Filling Slots",
    tone: "funding",
    icon: "circle-dot",
  },
  ESCROWED_LOCKED: {
    label: "Escrowed in Novac",
    tone: "escrow",
    icon: "lock",
  },
  READY_FOR_PICKUP: {
    label: "Ready at Pickup Hub",
    tone: "warning",
    icon: "package-check",
  },
  SETTLED: {
    label: "Completed & Paid Out",
    tone: "success",
    icon: "check-circle",
  },
  DISPUTED: {
    label: "Escrow Frozen (Dispute)",
    tone: "danger",
    icon: "alert-triangle",
  },
  EXPIRED_REFUNDED: {
    label: "Expired — Refunded",
    tone: "danger",
    icon: "rotate-ccw",
  },
  DEFAULTED_REFUNDED: {
    label: "Defaulted — Refunded",
    tone: "danger",
    icon: "ban",
  },
};

/**
 * Multi-modal SlotOrder status metadata.
 */
export const ORDER_STATUS_META = {
  PENDING_PAYMENT: {
    label: "Awaiting Novac Payment",
    tone: "funding",
    icon: "clock",
  },
  PAID_IN_ESCROW: {
    label: "Paid in Novac Escrow",
    tone: "escrow",
    icon: "lock",
  },
  CONFIRMED_RECEIVED: {
    label: "Pickup Confirmed",
    tone: "success",
    icon: "check-circle",
  },
  DISPUTED: {
    label: "Dispute Open (Frozen)",
    tone: "danger",
    icon: "alert-triangle",
  },
  OVERBOOKED_REFUND_PENDING: {
    label: "Overbooked — Refunding",
    tone: "warning",
    icon: "rotate-ccw",
  },
  REFUND_PENDING: {
    label: "Refund Processing",
    tone: "warning",
    icon: "rotate-ccw",
  },
  REFUNDED: {
    label: "Refunded via Novac",
    tone: "danger",
    icon: "rotate-ccw",
  },
  EXPIRED_UNPAID: {
    label: "Hold Expired",
    tone: "danger",
    icon: "clock",
  },
};

export function maskExternalRef(ref) {
  if (!ref) return "";
  if (ref.length <= 10) return `${ref.slice(0, 3)}***${ref.slice(-2)}`;
  return `${ref.slice(0, 6)}***${ref.slice(-4)}`;
}

export function formatDateTime(isoString) {
  if (!isoString) return "";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString("en-NG", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
