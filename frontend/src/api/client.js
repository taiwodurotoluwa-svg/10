import marketplaceSeed from "../fixtures/marketplace_seed.json";
import banksSeed from "../fixtures/banks_ng.json";
import { computeCheckoutFeeKobo } from "./formatters";
import { canActAsBuyer, isAdminRole, isVerifiedSupplier } from "../utils/roles";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
export const USE_MOCKS = String(import.meta.env.VITE_USE_MOCKS ?? "true").toLowerCase() === "true";

// Persist JWT & active user in localStorage so Novac external redirect + return to /payment/callback never loses auth.
const TOKEN_KEY = "oau_bulkbuy_access_token";
const USER_KEY = "oau_bulkbuy_active_user";
const PENDING_REF_KEY = "last_pending_novac_ref";

function safeStorageGet(storage, key) {
  try {
    return storage.getItem(key) || "";
  } catch {
    return "";
  }
}

function safeStorageSet(storage, key, value) {
  try {
    storage.setItem(key, value);
  } catch {
    // Ignore storage quota or private browsing / in-app WebView restrictions.
  }
}

function safeStorageRemove(storage, key) {
  try {
    storage.removeItem(key);
  } catch {
    // Ignore storage errors.
  }
}

export function getStoredToken() {
  return safeStorageGet(localStorage, TOKEN_KEY);
}

export function getStoredUser() {
  if (!getStoredToken()) return null;
  try {
    const raw = safeStorageGet(localStorage, USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveAuthSession(accessToken, user) {
  if (accessToken) safeStorageSet(localStorage, TOKEN_KEY, accessToken);
  if (user) safeStorageSet(localStorage, USER_KEY, JSON.stringify(user));
}

export function clearAuthSession() {
  safeStorageRemove(localStorage, TOKEN_KEY);
  safeStorageRemove(localStorage, USER_KEY);
}

export function savePendingNovacRef(ref) {
  if (!ref) return;
  safeStorageSet(sessionStorage, PENDING_REF_KEY, ref);
  safeStorageSet(localStorage, PENDING_REF_KEY, ref);
}

export function readPendingNovacRef() {
  return (
    safeStorageGet(sessionStorage, PENDING_REF_KEY) ||
    safeStorageGet(localStorage, PENDING_REF_KEY)
  );
}

export function clearPendingNovacRef() {
  safeStorageRemove(sessionStorage, PENDING_REF_KEY);
  safeStorageRemove(localStorage, PENDING_REF_KEY);
}

// ---------------------------------------------------------------------------
// Mock State Store (used when VITE_USE_MOCKS=true)
// Dynamically recomputes allowed_actions whenever Judge Sandbox role switches!
// ---------------------------------------------------------------------------
const clone = (val) => JSON.parse(JSON.stringify(val));

const mockDb = {
  supplyPools: clone(marketplaceSeed.supply_pools),
  demandPools: clone(marketplaceSeed.demand_pools),
  studentOrders: clone(marketplaceSeed.student_orders),
  topSuppliers: clone(marketplaceSeed.top_suppliers),
  pendingSuppliers: clone(marketplaceSeed.pending_suppliers_admin),
  recentLedgerEvents: clone(marketplaceSeed.admin_overview_mock.recent_ledger_events),
  pendingOtp: null,
};

function getActorOrdersForPool(poolId, actor) {
  if (!actor || !canActAsBuyer(actor)) return [];
  return mockDb.studentOrders.filter(
    (o) =>
      o.supply_pool_id === poolId &&
      (!o.user_id || o.user_id === actor.id)
  );
}

function computeOrderAllowedActions(order, actor) {
  if (!actor || !canActAsBuyer(actor)) {
    return { can_report_dispute: false, can_rate_supplier: false };
  }
  if (order.user_id && order.user_id !== actor.id) {
    return { can_report_dispute: false, can_rate_supplier: false };
  }
  const pool = mockDb.supplyPools.find((p) => p.id === order.supply_pool_id);
  const poolStatus = pool?.status || order.pool_status;
  return {
    can_report_dispute:
      order.status === "PAID_IN_ESCROW" &&
      (poolStatus === "ESCROWED_LOCKED" || poolStatus === "READY_FOR_PICKUP"),
    can_rate_supplier:
      !order._rated &&
      (order.status === "CONFIRMED_RECEIVED" ||
        (poolStatus === "DEFAULTED_REFUNDED" && Boolean(order.paid_at))),
  };
}

function computePoolAllowedActions(pool, actor) {
  const isOwner = isVerifiedSupplier(actor) && pool.supplier?.id === actor?.supplier_id;
  const admin = isAdminRole(actor);
  const actorOrders = getActorOrdersForPool(pool.id, actor);
  const computedOrders = actorOrders.map((o) => computeOrderAllowedActions(o, actor));
  const confirmedRatio = pool.paid_slots > 0 ? pool.confirmed_slots / pool.paid_slots : 0;
  const thresholdMet = pool.paid_slots <= 2 ? confirmedRatio >= 1 : confirmedRatio >= 0.7;

  return {
    can_join:
      canActAsBuyer(actor) &&
      !isOwner &&
      pool.status === "FUNDING" &&
      pool.paid_slots < pool.max_slots,
    can_mark_ready: isOwner && pool.status === "ESCROWED_LOCKED",
    can_verify_pickup_code: isOwner && pool.status === "READY_FOR_PICKUP",
    can_trigger_payout:
      (isOwner || admin) &&
      pool.status === "READY_FOR_PICKUP" &&
      thresholdMet &&
      pool.disputed_slots === 0 &&
      pool.payout_status !== "SUCCEEDED",
    can_report_dispute: computedOrders.some((a) => a.can_report_dispute),
    can_rate_supplier: computedOrders.some((a) => a.can_rate_supplier),
    can_simulate_expiry: admin && pool.status === "FUNDING",
  };
}

function withActorPoolActions(pool, actor) {
  return {
    ...clone(pool),
    allowed_actions: computePoolAllowedActions(pool, actor),
  };
}

function withActorOrderActions(order, actor) {
  return {
    ...clone(order),
    allowed_actions: computeOrderAllowedActions(order, actor),
  };
}

const OAU_EMAIL_REGEX = /^[^@\s]+@student\.oauife\.edu\.ng$/i;
const OAU_MATRIC_REGEX = /^[A-Z]{2,4}\/\d{4}\/\d{3,4}$/;

function mockError(code, message, status = 400) {
  return { ok: false, status, error: { code, message } };
}

function extractErrorMessage(payload, status) {
  const detail = payload?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => d?.msg || JSON.stringify(d)).join("; ");
  }
  return `Request failed (${status})`;
}

async function requestLive(path, options = {}) {
  const token = getStoredToken();
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let res;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
    });
  } catch {
    return {
      ok: false,
      status: 0,
      error: {
        code: "NETWORK_ERROR",
        message: "Cannot reach the server. Check your connection and try again.",
      },
    };
  }

  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    if (payload && payload.ok === false) {
      return { ...payload, status: res.status };
    }
    return {
      ok: false,
      status: res.status,
      error: {
        code: res.status === 401 ? "UNAUTHORIZED" : "API_ERROR",
        message: extractErrorMessage(payload, res.status),
      },
    };
  }

  if (!payload || typeof payload !== "object") {
    return {
      ok: false,
      status: res.status,
      error: { code: "INVALID_RESPONSE", message: "Unexpected server response." },
    };
  }
  return payload;
}

// ---------------------------------------------------------------------------
// Public API Client (switches cleanly between Mock Fixtures and FastAPI)
// ---------------------------------------------------------------------------
export const apiClient = {
  // --- Auth & Judge Sandbox ---
  async sandboxLogin(role) {
    if (!USE_MOCKS) {
      const res = await requestLive("/api/auth/sandbox-login", {
        method: "POST",
        body: JSON.stringify({ role }),
      });
      if (res.ok) saveAuthSession(res.data.access_token, res.data.user);
      return res;
    }

    const user = clone(marketplaceSeed.sandbox_users[role]);
    if (!user) return mockError("NOT_FOUND", `Unknown sandbox role: ${role}`, 404);
    const accessToken = `mock_jwt_${role.toLowerCase()}_${Date.now()}`;
    saveAuthSession(accessToken, user);
    return { ok: true, data: { access_token: accessToken, user } };
  },

  async requestStudentOtp({ email, matric_no, full_name }) {
    if (!USE_MOCKS) {
      return requestLive("/api/auth/student/request-otp", {
        method: "POST",
        body: JSON.stringify({ email, matric_no, full_name }),
      });
    }

    const cleanEmail = String(email || "").trim().toLowerCase();
    const cleanMatric = String(matric_no || "").trim().toUpperCase();
    const cleanName = String(full_name || "").trim();

    if (!OAU_EMAIL_REGEX.test(cleanEmail)) {
      return mockError(
        "INVALID_OAU_EMAIL",
        "Only official @student.oauife.edu.ng emails are allowed for student accounts."
      );
    }
    if (!OAU_MATRIC_REGEX.test(cleanMatric)) {
      return mockError(
        "INVALID_MATRIC_FORMAT",
        "Matric number must match OAU format (e.g., CSC/2023/045)."
      );
    }
    if (!cleanName) {
      return mockError("VALIDATION_ERROR", "Please enter your full name.");
    }

    const demoOtp = "482910";
    mockDb.pendingOtp = {
      email: cleanEmail,
      matric_no: cleanMatric,
      full_name: cleanName,
      otp: demoOtp,
      expiresAt: Date.now() + 300_000,
    };
    return {
      ok: true,
      data: {
        email: cleanEmail,
        expires_in_seconds: 300,
        demo_otp_hint: demoOtp,
      },
    };
  },

  async verifyStudentOtp({ email, otp }) {
    if (!USE_MOCKS) {
      const res = await requestLive("/api/auth/student/verify-otp", {
        method: "POST",
        body: JSON.stringify({ email, otp }),
      });
      if (res.ok) saveAuthSession(res.data.access_token, res.data.user);
      return res;
    }

    const cleanEmail = String(email || "").trim().toLowerCase();
    if (!mockDb.pendingOtp || Date.now() > mockDb.pendingOtp.expiresAt) {
      mockDb.pendingOtp = null;
      return mockError("OTP_INVALID_OR_EXPIRED", "OTP has expired. Please request a new code.");
    }
    if (
      mockDb.pendingOtp.email !== cleanEmail ||
      String(otp || "").trim() !== mockDb.pendingOtp.otp
    ) {
      return mockError("OTP_INVALID_OR_EXPIRED", "Invalid OTP code. Check the sandbox hint.");
    }

    const user = {
      id: "usr_student_verified",
      email: mockDb.pendingOtp.email,
      matric_no: mockDb.pendingOtp.matric_no,
      full_name: mockDb.pendingOtp.full_name,
      role: "STUDENT",
      is_verified: true,
      supplier_id: null,
      supplier_status: null,
    };
    mockDb.pendingOtp = null;
    const accessToken = `mock_jwt_student_${Date.now()}`;
    saveAuthSession(accessToken, user);
    return { ok: true, data: { access_token: accessToken, user } };
  },

  async getMe() {
    if (!USE_MOCKS) {
      const res = await requestLive("/api/auth/me");
      if (res.ok) saveAuthSession(getStoredToken(), res.data);
      return res;
    }
    const user = getStoredUser();
    if (!user) return mockError("UNAUTHORIZED", "Not signed in.", 401);
    return { ok: true, data: user };
  },

  // --- Supply Pools ---
  async getSupplyPools({ category = "", search = "", status = "" } = {}) {
    if (!USE_MOCKS) {
      const qs = new URLSearchParams();
      if (category && category !== "All") qs.set("category", category);
      if (search) qs.set("search", search);
      if (status) qs.set("status", status);
      const query = qs.toString() ? `?${qs.toString()}` : "";
      return requestLive(`/api/supply-pools${query}`);
    }

    const actor = getStoredUser();
    const categoryCounts = {};
    for (const pool of mockDb.supplyPools) {
      categoryCounts[pool.category] = (categoryCounts[pool.category] || 0) + 1;
    }

    let items = mockDb.supplyPools.map((p) => withActorPoolActions(p, actor));
    if (category && category !== "All") {
      items = items.filter((p) => p.category === category);
    }
    if (status) {
      items = items.filter((p) => p.status === status);
    }
    if (search) {
      const q = search.toLowerCase();
      items = items.filter(
        (p) =>
          p.title.toLowerCase().includes(q) ||
          p.description.toLowerCase().includes(q) ||
          p.pickup_location.toLowerCase().includes(q)
      );
    }
    return { ok: true, data: { items, category_counts: categoryCounts } };
  },

  async getSupplyPool(poolId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/supply-pools/${poolId}`);
    }
    const actor = getStoredUser();
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    return { ok: true, data: withActorPoolActions(pool, actor) };
  },

  // --- Demand Pools ---
  async getDemandPools({ category = "", status = "OPEN" } = {}) {
    if (!USE_MOCKS) {
      const qs = new URLSearchParams();
      if (category && category !== "All") qs.set("category", category);
      if (status) qs.set("status", status);
      const query = qs.toString() ? `?${qs.toString()}` : "";
      return requestLive(`/api/demand-pools${query}`);
    }
    let items = clone(mockDb.demandPools);
    if (category && category !== "All") items = items.filter((d) => d.category === category);
    if (status) items = items.filter((d) => d.status === status);
    return { ok: true, data: { items } };
  },

  // --- Orders ---
  async getMyOrders() {
    if (!USE_MOCKS) {
      return requestLive("/api/orders/me");
    }
    const actor = getStoredUser();
    if (!actor) return mockError("UNAUTHORIZED", "Please sign in to view your orders.", 401);
    if (!canActAsBuyer(actor)) {
      return { ok: true, data: { items: [] } };
    }
    const items = mockDb.studentOrders
      .filter((o) => !o.user_id || o.user_id === actor.id)
      .map((o) => withActorOrderActions(o, actor));
    return { ok: true, data: { items } };
  },

  // --- Suppliers & Banks (wrapped in { ok: true, data: [...] } per P1 parity rule) ---
  async getTopSuppliers() {
    if (!USE_MOCKS) {
      return requestLive("/api/suppliers/top");
    }
    return { ok: true, data: { items: clone(mockDb.topSuppliers) } };
  },

  async getBanks() {
    if (!USE_MOCKS) {
      const res = await requestLive("/api/payments/banks");
      if (!res.ok) return res;
      const list = Array.isArray(res.data) ? res.data : res.data?.items || [];
      return { ...res, data: list };
    }
    return { ok: true, data: clone(banksSeed) };
  },

  async initiateCheckout({ supply_pool_id, quantity = 1 }) {
    const qty = Math.max(1, Math.floor(Number(quantity) || 1));
    if (!USE_MOCKS) {
      const res = await requestLive("/api/payments/initiate", {
        method: "POST",
        body: JSON.stringify({ supply_pool_id, quantity: qty }),
      });
      if (res.ok && res.data?.novac_reference) {
        savePendingNovacRef(res.data.novac_reference);
      }
      return res;
    }

    const actor = getStoredUser();
    if (!actor || !canActAsBuyer(actor)) {
      return mockError("FORBIDDEN", "Only verified OAU students can join supply pools.", 403);
    }
    const pool = mockDb.supplyPools.find((p) => p.id === supply_pool_id);
    if (!pool) return mockError("NOT_FOUND", "Pool not found.", 404);
    const actions = computePoolAllowedActions(pool, actor);
    if (!actions.can_join) {
      return mockError("POOL_NOT_JOINABLE", "This pool is not open for joining.", 400);
    }
    if (pool.paid_slots + qty > pool.max_slots) {
      return mockError("POOL_FULL", "Not enough remaining slots in this pool.", 400);
    }

    const principal_kobo = pool.slot_price_kobo * qty;
    const fee_kobo = computeCheckoutFeeKobo(pool.slot_price_kobo, qty);
    const total_paid_kobo = principal_kobo + fee_kobo;
    const novac_reference = `OAU-MOCK-${Math.random().toString(36).slice(2, 10).toUpperCase()}`;
    savePendingNovacRef(novac_reference);
    return {
      ok: true,
      data: {
        order_id: `ord_mock_${Date.now()}`,
        novac_reference,
        payment_redirect_url: `/payment/callback?reference=${novac_reference}`,
        principal_kobo,
        fee_kobo,
        total_paid_kobo,
      },
    };
  },
};
