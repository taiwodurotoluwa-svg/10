import marketplaceSeed from "../fixtures/marketplace_seed.json";
import banksSeed from "../fixtures/banks_ng.json";
import { computeCheckoutFeeKobo, maskExternalRef } from "./formatters";
import { canActAsBuyer, isAdminRole, isVerifiedSupplier } from "../utils/roles";

const RAW_API_BASE_URL = String(import.meta.env.VITE_API_BASE_URL || "").trim();
const API_BASE_URL = (RAW_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");
const RAW_USE_MOCKS = import.meta.env.VITE_USE_MOCKS;
export const USE_MOCKS =
  RAW_USE_MOCKS !== undefined && String(RAW_USE_MOCKS).trim() !== ""
    ? String(RAW_USE_MOCKS).trim().toLowerCase() === "true"
    : !RAW_API_BASE_URL;

// Persist JWT & active user in localStorage so Novac external redirect + return to /payment/callback never loses auth.
const TOKEN_KEY = "oau_bulkbuy_access_token";
const USER_KEY = "oau_bulkbuy_active_user";
const PENDING_REF_KEY = "last_pending_novac_ref";
const MOCK_ORDERS_KEY = "oau_bulkbuy_mock_orders";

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
  const token = safeStorageGet(localStorage, TOKEN_KEY);
  if (!USE_MOCKS && token.startsWith("mock_jwt_")) {
    clearAuthSession();
    return "";
  }
  return token;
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

function readMockOrdersCache() {
  try {
    const raw = safeStorageGet(sessionStorage, MOCK_ORDERS_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveMockOrderCache(order) {
  if (!order?.novac_reference) return;
  const cache = readMockOrdersCache();
  cache[order.novac_reference] = order;
  safeStorageSet(sessionStorage, MOCK_ORDERS_KEY, JSON.stringify(cache));
}

function generateMockPickupCode() {
  const chars = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
  let suffix = "";
  for (let i = 0; i < 4; i += 1) {
    suffix += chars[Math.floor(Math.random() * chars.length)];
  }
  return `OAU-${suffix}`;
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
  supplierRevenueKobo: marketplaceSeed.supplier_dashboard_mock?.total_revenue_kobo || 0,
  appliedSupplierByUser: {},
  pendingOtp: null,
};

function hydrateMockDbFromSession() {
  const cachedOrders = Object.values(readMockOrdersCache());
  for (const order of cachedOrders) {
    if (order.status !== "PAID_IN_ESCROW" && order.status !== "CONFIRMED_RECEIVED") continue;
    if (!mockDb.studentOrders.some((o) => o.novac_reference === order.novac_reference)) {
      mockDb.studentOrders.unshift(order);
    }
    const pool = mockDb.supplyPools.find((p) => p.id === order.supply_pool_id);
    if (pool) {
      pool.paid_slots = Math.min(pool.max_slots, pool.paid_slots + order.quantity);
      if (pool.paid_slots >= pool.min_slots && pool.status === "FUNDING") {
        pool.status = "ESCROWED_LOCKED";
      }
      const masked = maskExternalRef(order.novac_reference);
      if (!(pool.escrow_ledger || []).some((e) => e.external_ref === masked)) {
        pool.escrow_ledger = [
          {
            id: `evt_cached_${order.id}`,
            event_type: "CREDIT_ESCROW",
            amount_kobo: order.unit_price_kobo * order.quantity,
            external_ref: masked,
            created_at: order.paid_at || new Date().toISOString(),
          },
          ...(pool.escrow_ledger || []),
        ];
      }
    }
  }
}

hydrateMockDbFromSession();

const inFlightVerifies = new Map();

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

function classifyMockDemand(rawText) {
  const text = String(rawText || "").toLowerCase();
  if (/(rice|mama\s*gold|ofada)/.test(text)) {
    return {
      normalized_item_key: "rice_50kg_bag",
      category: "Foodstuffs & Groceries",
      display_title: "50kg Mama Gold Rice Split",
      ai_source: "GEMINI",
    };
  }
  if (/garri/.test(text)) {
    return {
      normalized_item_key: "garri_ijebu_25kg",
      category: "Foodstuffs & Groceries",
      display_title: "Ijebu Garri 25kg Bulk Split",
      ai_source: "GEMINI",
    };
  }
  if (/(beans|oloyin)/.test(text)) {
    return {
      normalized_item_key: "beans_oloyin_bag",
      category: "Foodstuffs & Groceries",
      display_title: "Oloyin Beans Bulk Bag Split",
      ai_source: "GEMINI",
    };
  }
  if (/semo/.test(text)) {
    return {
      normalized_item_key: "semovita_10kg_pack",
      category: "Foodstuffs & Groceries",
      display_title: "Semovita 10kg Bulk Pack",
      ai_source: "GEMINI",
    };
  }
  if (/(indomie|noodle|super pack)/.test(text)) {
    return {
      normalized_item_key: "indomie_super_pack_carton",
      category: "Foodstuffs & Groceries",
      display_title: "Indomie Super Pack Cartons",
      ai_source: "GEMINI",
    };
  }
  if (/(egg|crate)/.test(text)) {
    return {
      normalized_item_key: "eggs_crate_jumbo",
      category: "Foodstuffs & Groceries",
      display_title: "Farm-Fresh Jumbo Egg Crates",
      ai_source: "GEMINI",
    };
  }
  if (/(lab\s*coat|white\s*coat)/.test(text)) {
    return {
      normalized_item_key: "lab_coat_white",
      category: "Academics & Lab Gear",
      display_title: "Heavy Cotton OAU Lab Coats",
      ai_source: "GEMINI",
    };
  }
  if (/(drawing\s*board|t-square|mee\s*201|textbook|calculator)/.test(text)) {
    return {
      normalized_item_key: "engineering_drawing_board",
      category: "Academics & Lab Gear",
      display_title: "Engineering Drawing Board + T-Square",
      ai_source: "GEMINI",
    };
  }
  if (/(gas|cylinder|refill|12\.5kg|12kg|fan|kettle|bucket|lamp)/.test(text)) {
    return {
      normalized_item_key: "cooking_gas_refill",
      category: "Hostel & Utilities",
      display_title: "12.5kg Cooking Gas Bulk Refill",
      ai_source: "GEMINI",
    };
  }
  if (/(bus|lagos|berger|ibadan|shuttle|transport|exam\s*break)/.test(text)) {
    return {
      normalized_item_key: "bus_oau_lagos_berger",
      category: "Exam-Break Transport",
      display_title: "OAU -> Lagos Exam-Break Bus",
      ai_source: "GEMINI",
    };
  }

  const cleanTitle = String(rawText || "Campus Bulk Item").trim().slice(0, 48);
  const slug =
    cleanTitle
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_|_$/g, "") || "campus_essential";
  return {
    normalized_item_key: slug,
    category: "Essentials",
    display_title: cleanTitle,
    ai_source: "FALLBACK",
  };
}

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

  async getAuthConfig() {
    if (!USE_MOCKS) {
      return requestLive("/api/auth/config");
    }
    return {
      ok: true,
      data: {
        allowed_email_domain: "student.oauife.edu.ng",
        google_enabled: false,
        google_client_id: null,
        sandbox_login_enabled: true,
        otp_hint_enabled: true,
      },
    };
  },

  async googleStudentAuth({ credential, matric_no = null }) {
    const cleanMatric = matric_no ? String(matric_no).trim().toUpperCase() : null;
    if (!USE_MOCKS) {
      const res = await requestLive("/api/auth/student/google", {
        method: "POST",
        body: JSON.stringify({
          credential: String(credential || "").trim(),
          ...(cleanMatric ? { matric_no: cleanMatric } : {}),
        }),
      });
      if (res.ok && res.data?.access_token && res.data?.user) {
        saveAuthSession(res.data.access_token, res.data.user);
      }
      return res;
    }
    return mockError("AUTH_NOT_CONFIGURED", "OAU Google Sign-In is only available in live mode.", 503);
  },

  async requestStudentOtp({ email, matric_no, full_name }) {
    const cleanEmail = String(email || "").trim().toLowerCase();
    const cleanMatric = String(matric_no || "").trim().toUpperCase();
    const cleanName = String(full_name || "").trim();

    if (!USE_MOCKS) {
      return requestLive("/api/auth/student/request-otp", {
        method: "POST",
        body: JSON.stringify({
          email: cleanEmail,
          matric_no: cleanMatric,
          full_name: cleanName,
        }),
      });
    }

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
    const cleanEmail = String(email || "").trim().toLowerCase();
    const cleanOtp = String(otp || "").trim();

    if (!USE_MOCKS) {
      const res = await requestLive("/api/auth/student/verify-otp", {
        method: "POST",
        body: JSON.stringify({ email: cleanEmail, otp: cleanOtp }),
      });
      if (res.ok) saveAuthSession(res.data.access_token, res.data.user);
      return res;
    }

    if (!mockDb.pendingOtp || Date.now() > mockDb.pendingOtp.expiresAt) {
      mockDb.pendingOtp = null;
      return mockError("OTP_INVALID_OR_EXPIRED", "OTP has expired. Please request a new code.");
    }
    if (
      mockDb.pendingOtp.email !== cleanEmail ||
      cleanOtp !== mockDb.pendingOtp.otp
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
    const PUBLIC_MARKET_STATUSES = new Set([
      "FUNDING",
      "ESCROWED_LOCKED",
      "READY_FOR_PICKUP",
      "SETTLED",
    ]);
    let base = mockDb.supplyPools.map((p) => withActorPoolActions(p, actor));
    if (status) {
      base = base.filter((p) => p.status === status);
    } else if (!isAdminRole(actor)) {
      base = base.filter((p) => PUBLIC_MARKET_STATUSES.has(p.status));
    }
    if (search) {
      const q = search.toLowerCase();
      base = base.filter(
        (p) =>
          p.title.toLowerCase().includes(q) ||
          p.description.toLowerCase().includes(q) ||
          p.pickup_location.toLowerCase().includes(q)
      );
    }

    const categoryCounts = {};
    for (const pool of base) {
      categoryCounts[pool.category] = (categoryCounts[pool.category] || 0) + 1;
    }

    const items =
      category && category !== "All"
        ? base.filter((p) => p.category === category)
        : base;
    return { ok: true, data: { items, category_counts: categoryCounts } };
  },

  async getSupplyPool(poolId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/supply-pools/${encodeURIComponent(poolId)}`);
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

  async submitDemandRequest({ raw_item_text, quantity = 1, target_price_kobo }) {
    const cleanText = String(raw_item_text || "").trim();
    const qty = Math.max(1, Math.floor(Number(quantity) || 1));
    const rawTarget = Number(target_price_kobo);
    const targetKobo = Number.isFinite(rawTarget) ? Math.round(rawTarget) : 0;

    if (!USE_MOCKS) {
      return requestLive("/api/demand-pools/requests", {
        method: "POST",
        body: JSON.stringify({
          raw_item_text: cleanText,
          quantity: qty,
          target_price_kobo: targetKobo,
        }),
      });
    }

    const actor = getStoredUser();
    if (!actor || !canActAsBuyer(actor)) {
      return mockError("FORBIDDEN", "Only verified OAU students can submit demand requests.", 403);
    }
    if (!cleanText || cleanText.length < 3) {
      return mockError("VALIDATION_ERROR", "Please describe the item you want to pool.");
    }
    if (targetKobo < 10000) {
      return mockError("VALIDATION_ERROR", "Enter a realistic target budget (at least ₦100).");
    }

    const sorted = classifyMockDemand(cleanText);
    let existing = mockDb.demandPools.find(
      (d) => d.status === "OPEN" && d.normalized_item_key === sorted.normalized_item_key
    );

    if (existing) {
      const totalBefore = existing.avg_target_price_kobo * existing.request_count;
      existing.request_count += 1;
      existing.avg_target_price_kobo = Math.round(
        (totalBefore + targetKobo) / existing.request_count
      );
      if (!existing.sample_requests.includes(cleanText)) {
        existing.sample_requests = [cleanText, ...existing.sample_requests].slice(0, 4);
      }
    } else {
      existing = {
        id: `dem_${Date.now()}`,
        display_title: sorted.display_title,
        category: sorted.category,
        normalized_item_key: sorted.normalized_item_key,
        request_count: 1,
        avg_target_price_kobo: targetKobo,
        status: "OPEN",
        converted_supply_pool_id: null,
        sample_requests: [cleanText],
      };
      mockDb.demandPools.unshift(existing);
    }

    const matchedSupplyPools = mockDb.supplyPools
      .filter((p) => p.status === "FUNDING" && p.normalized_item_key === sorted.normalized_item_key)
      .map((p) => ({
        id: p.id,
        title: p.title,
        slot_price_kobo: p.slot_price_kobo,
        savings_pct: p.savings_pct,
      }));

    return {
      ok: true,
      data: {
        request_id: `req_mock_${Date.now()}`,
        ai_source: sorted.ai_source,
        category: sorted.category,
        normalized_item_key: sorted.normalized_item_key,
        demand_pool: clone(existing),
        matched_supply_pools: matchedSupplyPools,
      },
    };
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
    const cachedPaid = Object.values(readMockOrdersCache()).filter(
      (o) => o.status !== "PENDING_PAYMENT"
    );
    const merged = [...mockDb.studentOrders];
    for (const cached of cachedPaid) {
      if (!merged.some((m) => m.novac_reference === cached.novac_reference)) {
        merged.unshift(cached);
      }
    }
    const items = merged
      .filter((o) => !o.user_id || o.user_id === actor.id)
      .map((o) => withActorOrderActions(o, actor));
    return { ok: true, data: { items } };
  },

  // --- Suppliers & Banks (wrapped in { ok: true, data: [...] } per P1 parity rule) ---
  async getTopSuppliers() {
    if (!USE_MOCKS) {
      return requestLive("/api/suppliers/top");
    }
    return {
      ok: true,
      data: {
        items: clone(mockDb.topSuppliers.filter((s) => s.status === "VERIFIED")),
      },
    };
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
    const order_id = `ord_mock_${Date.now()}`;

    const pendingOrder = {
      id: order_id,
      user_id: actor.id,
      student_name: actor.full_name || "OAU Student",
      student_matric_no: actor.matric_no || null,
      supply_pool_id: pool.id,
      pool_title: pool.title,
      pool_status: pool.status,
      pickup_location: pool.pickup_location,
      pickup_window: pool.pickup_window,
      supplier_id: pool.supplier?.id || "",
      supplier_name: pool.supplier?.business_name || "OAU Verified Supplier",
      quantity: qty,
      unit_price_kobo: pool.slot_price_kobo,
      fee_kobo,
      total_paid_kobo,
      novac_reference,
      status: "PENDING_PAYMENT",
      pickup_code: null,
      paid_at: null,
      confirmed_at: null,
    };
    saveMockOrderCache(pendingOrder);
    savePendingNovacRef(novac_reference);

    return {
      ok: true,
      data: {
        order_id,
        novac_reference,
        payment_redirect_url: `/payment/callback?reference=${novac_reference}`,
        principal_kobo,
        fee_kobo,
        total_paid_kobo,
      },
    };
  },

  async verifyPayment(reference) {
    const cleanRef = String(reference || "").trim();
    if (!cleanRef) {
      return mockError("NOT_FOUND", "Missing payment reference.", 400);
    }
    if (inFlightVerifies.has(cleanRef)) {
      return inFlightVerifies.get(cleanRef);
    }

    const promise = (async () => {
      if (!USE_MOCKS) {
        const res = await requestLive(`/api/payments/verify/${encodeURIComponent(cleanRef)}`);
        if (res.ok && res.data?.status && res.data.status !== "PENDING_PAYMENT") {
          clearPendingNovacRef();
        }
        return res;
      }

      const actor = getStoredUser();
      if (!actor) {
        return mockError("UNAUTHORIZED", "Please sign in to verify your payment.", 401);
      }

      let order =
        mockDb.studentOrders.find((o) => o.novac_reference === cleanRef) ||
        readMockOrdersCache()[cleanRef];

      if (!order) {
        clearPendingNovacRef();
        return mockError("NOT_FOUND", `No payment order found for reference ${cleanRef}.`, 404);
      }

      if (order.user_id && order.user_id !== actor.id && !isAdminRole(actor)) {
        return mockError("FORBIDDEN", "You do not have permission to verify this payment.", 403);
      }

      if (order.status === "PENDING_PAYMENT") {
        const pool = mockDb.supplyPools.find((p) => p.id === order.supply_pool_id);
        const nowIso = new Date().toISOString();

        if (pool && pool.paid_slots + order.quantity > pool.max_slots) {
          order.status = "OVERBOOKED_REFUND_PENDING";
          saveMockOrderCache(order);
          clearPendingNovacRef();
          return { ok: true, data: withActorOrderActions(order, actor) };
        }

        order.status = "PAID_IN_ESCROW";
        order.paid_at = nowIso;
        order.pickup_code = generateMockPickupCode();

        if (pool) {
          pool.paid_slots += order.quantity;
          if (pool.paid_slots >= pool.min_slots && pool.status === "FUNDING") {
            pool.status = "ESCROWED_LOCKED";
          }
          order.pool_status = pool.status;
          pool.escrow_ledger = [
            {
              id: `evt_mock_${Date.now()}`,
              event_type: "CREDIT_ESCROW",
              amount_kobo: order.unit_price_kobo * order.quantity,
              external_ref: maskExternalRef(cleanRef),
              created_at: nowIso,
            },
            ...(pool.escrow_ledger || []),
          ];
        }

        if (!mockDb.studentOrders.some((o) => o.novac_reference === cleanRef)) {
          mockDb.studentOrders.unshift(order);
        }
        saveMockOrderCache(order);
      }

      if (order.status !== "PENDING_PAYMENT") {
        clearPendingNovacRef();
      }
      return { ok: true, data: withActorOrderActions(order, actor) };
    })();

    inFlightVerifies.set(cleanRef, promise);
    try {
      return await promise;
    } finally {
      inFlightVerifies.delete(cleanRef);
    }
  },

  // --- Orders: Dispute & Rating (P4) ---
  async reportOrderDispute(orderId, reason) {
    const cleanReason = String(reason || "").trim();
    if (!USE_MOCKS) {
      return requestLive(`/api/orders/${encodeURIComponent(orderId)}/dispute`, {
        method: "POST",
        body: JSON.stringify({ reason: cleanReason }),
      });
    }

    const actor = getStoredUser();
    if (!actor || !canActAsBuyer(actor)) {
      return mockError("FORBIDDEN", "Only the owning student can report an issue.", 403);
    }
    if (cleanReason.length < 5) {
      return mockError("VALIDATION_ERROR", "Please describe the issue (at least 5 characters).");
    }

    const order = mockDb.studentOrders.find((o) => o.id === orderId);
    if (!order) return mockError("NOT_FOUND", "Order not found.", 404);
    if (order.status !== "PAID_IN_ESCROW") {
      return mockError("FORBIDDEN", `Order in status ${order.status} cannot be disputed.`, 409);
    }

    const pool = mockDb.supplyPools.find((p) => p.id === order.supply_pool_id);
    if (
      pool &&
      !["ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED"].includes(pool.status)
    ) {
      return mockError(
        "FORBIDDEN",
        `Pool in status ${pool.status} cannot be disputed.`,
        409
      );
    }

    const nowIso = new Date().toISOString();
    order.status = "DISPUTED";
    order.dispute_reason = cleanReason;
    order.pool_status = "DISPUTED";
    saveMockOrderCache(order);

    if (pool) {
      pool.status = "DISPUTED";
      pool.disputed_slots = (pool.disputed_slots || 0) + order.quantity;
      const evt = {
        id: `evt_disp_${Date.now()}`,
        supply_pool_id: pool.id,
        event_type: "DISPUTE_FREEZE",
        amount_kobo: order.unit_price_kobo * order.quantity,
        external_ref: `DISP-${order.id.slice(0, 8).toUpperCase()}`,
        created_at: nowIso,
      };
      pool.escrow_ledger = [evt, ...(pool.escrow_ledger || [])];
      mockDb.recentLedgerEvents.unshift(evt);
    }

    return { ok: true, data: withActorOrderActions(order, actor) };
  },

  async rateOrderSupplier(orderId, { stars, comment }) {
    const ratingStars = Math.min(5, Math.max(1, Math.round(Number(stars) || 5)));
    const cleanComment = String(comment || "").trim();
    if (!USE_MOCKS) {
      return requestLive(`/api/orders/${encodeURIComponent(orderId)}/rate`, {
        method: "POST",
        body: JSON.stringify({ stars: ratingStars, comment: cleanComment }),
      });
    }

    const actor = getStoredUser();
    if (!actor || !canActAsBuyer(actor)) {
      return mockError("FORBIDDEN", "Only verified buyers can rate suppliers.", 403);
    }

    const order = mockDb.studentOrders.find((o) => o.id === orderId);
    if (!order) return mockError("NOT_FOUND", "Order not found.", 404);
    const actions = computeOrderAllowedActions(order, actor);
    if (!actions.can_rate_supplier) {
      return mockError(
        "RATING_NOT_ALLOWED",
        "You can only rate once after confirming pickup (or on a paid defaulted pool).",
        409
      );
    }

    order._rated = true;
    saveMockOrderCache(order);

    const sup = mockDb.topSuppliers.find((s) => s.id === order.supplier_id);
    let nextAvg = 5.0;
    if (sup) {
      const totalStars = (sup.avg_rating || 0) * (sup.reviews_count || 0) + ratingStars;
      sup.reviews_count = (sup.reviews_count || 0) + 1;
      sup.avg_rating = Number((totalStars / sup.reviews_count).toFixed(2));
      nextAvg = sup.avg_rating;
      sup.reviews = [
        {
          id: `rev_mock_${Date.now()}`,
          student_name: actor.full_name || "OAU Student",
          stars: ratingStars,
          comment: cleanComment || "Smooth campus bulk pickup!",
          created_at: new Date().toISOString(),
        },
        ...(sup.reviews || []),
      ];
    }

    return {
      ok: true,
      data: {
        id: `rat_mock_${Date.now()}`,
        stars: ratingStars,
        comment: cleanComment,
        supplier_avg_rating: nextAvg,
      },
    };
  },

  // --- Supplier Onboarding, Dashboard & Pool Ops (P4) ---
  async verifyBankAccount({ bank_code, account_number }) {
    const cleanCode = String(bank_code || "").trim();
    const cleanAcct = String(account_number || "").trim();
    if (!USE_MOCKS) {
      return requestLive("/api/payments/banks/verify", {
        method: "POST",
        body: JSON.stringify({ bank_code: cleanCode, account_number: cleanAcct }),
      });
    }

    const actor = getStoredUser();
    if (!actor) return mockError("UNAUTHORIZED", "Please sign in first.", 401);
    if (!/^\d{10}$/.test(cleanAcct)) {
      return mockError("VALIDATION_ERROR", "Account number must be exactly 10 digits.");
    }
    if (!cleanCode) {
      return mockError("VALIDATION_ERROR", "Please select a Nigerian bank.");
    }

    const bank = banksSeed.find((b) => b.bank_code === cleanCode);
    const ownerName = (actor.full_name || "ADEYEMI TOBI GRACE").toUpperCase();
    return {
      ok: true,
      data: {
        bank_code: cleanCode,
        bank_name: bank?.bank_name || "Nigerian Bank",
        account_number: cleanAcct,
        verified_account_name: ownerName,
      },
    };
  },

  async applyAsSupplier(payload) {
    if (!USE_MOCKS) {
      return requestLive("/api/suppliers/apply", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }

    const actor = getStoredUser();
    if (!actor) return mockError("UNAUTHORIZED", "Please sign in first.", 401);
    if (isAdminRole(actor)) {
      return mockError("FORBIDDEN", "Admin accounts cannot apply as suppliers.", 403);
    }

    const verifiedName = (actor.full_name || "OAU VENDOR").toUpperCase();
    const pendingProfile = {
      id: `sup_pending_${Date.now()}`,
      supplier_type: payload.supplier_type,
      business_name: String(payload.business_name || "").trim(),
      whatsapp_phone: String(payload.whatsapp_phone || "").trim(),
      campus_landmark: String(payload.campus_landmark || "").trim(),
      bank_code: payload.bank_code,
      bank_name: payload.bank_name,
      account_number: payload.account_number,
      verified_account_name: verifiedName,
      status: "PENDING_APPROVAL",
      bank_verified: true,
      created_at: new Date().toISOString(),
    };

    mockDb.appliedSupplierByUser[actor.id] = pendingProfile;
    mockDb.pendingSuppliers.unshift(pendingProfile);
    return { ok: true, data: clone(pendingProfile) };
  },

  async getMySupplierDashboard() {
    if (!USE_MOCKS) {
      return requestLive("/api/suppliers/me/dashboard");
    }

    const actor = getStoredUser();
    if (!actor) return mockError("UNAUTHORIZED", "Please sign in first.", 401);

    if (!actor.supplier_id) {
      const pending = mockDb.appliedSupplierByUser[actor.id];
      if (pending) {
        return {
          ok: true,
          data: {
            supplier: clone(pending),
            total_revenue_kobo: 0,
            pending_escrow_kobo: 0,
            owned_pools: [],
          },
        };
      }
      return mockError("NOT_FOUND", "No supplier profile linked to your account yet.", 404);
    }

    const supplier =
      mockDb.topSuppliers.find((s) => s.id === actor.supplier_id) || mockDb.topSuppliers[0];
    const ownedPools = mockDb.supplyPools
      .filter((p) => p.supplier?.id === actor.supplier_id)
      .map((p) => withActorPoolActions(p, actor));

    const pendingEscrowKobo = ownedPools
      .filter((p) =>
        ["FUNDING", "ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED"].includes(p.status)
      )
      .reduce((sum, p) => sum + (p.slot_price_kobo || 0) * (p.paid_slots || 0), 0);

    return {
      ok: true,
      data: {
        supplier: clone(supplier),
        total_revenue_kobo: mockDb.supplierRevenueKobo,
        pending_escrow_kobo: pendingEscrowKobo,
        owned_pools: ownedPools,
      },
    };
  },

  async createSupplyPool(payload) {
    if (!USE_MOCKS) {
      return requestLive("/api/supply-pools", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }

    const actor = getStoredUser();
    if (!actor || !isVerifiedSupplier(actor)) {
      return mockError("FORBIDDEN", "Only verified suppliers can publish supply pools.", 403);
    }

    const sorted = classifyMockDemand(`${payload.title} ${payload.description}`);
    const soloKobo = Math.round(Number(payload.solo_price_kobo) || 0);
    const slotKobo = Math.round(Number(payload.slot_price_kobo) || 0);
    if (slotKobo <= 0 || slotKobo >= soloKobo) {
      return mockError(
        "VALIDATION_ERROR",
        "Bulk slot price must be greater than ₦0 and lower than solo price."
      );
    }

    const minSlots = Math.max(1, Math.floor(Number(payload.min_slots) || 1));
    const maxSlots = Math.max(minSlots, Math.floor(Number(payload.max_slots) || minSlots));
    const savingsKobo = soloKobo - slotKobo;
    const savingsPct = Math.round((savingsKobo / soloKobo) * 100);
    const supplier =
      mockDb.topSuppliers.find((s) => s.id === actor.supplier_id) || mockDb.topSuppliers[0];

    const newPool = {
      id: `pool_mock_${Date.now()}`,
      title: String(payload.title || "").trim(),
      description: String(payload.description || "").trim(),
      category: sorted.category,
      normalized_item_key: sorted.normalized_item_key,
      image_url: String(payload.image_url || "").trim(),
      pickup_location: String(payload.pickup_location || "").trim(),
      pickup_window: String(payload.pickup_window || "").trim(),
      solo_price_kobo: soloKobo,
      slot_price_kobo: slotKobo,
      fee_kobo: computeCheckoutFeeKobo(slotKobo, 1),
      savings_kobo: savingsKobo,
      savings_pct: savingsPct,
      min_slots: minSlots,
      max_slots: maxSlots,
      paid_slots: 0,
      confirmed_slots: 0,
      disputed_slots: 0,
      status: "FUNDING",
      payout_status: "NONE",
      funding_deadline: new Date(
        Date.now() + (Number(payload.funding_deadline_hours) || 48) * 3600 * 1000
      ).toISOString(),
      payout_reference: null,
      failed_pickup_attempts: 0,
      supplier: clone(supplier),
      escrow_ledger: [],
    };

    mockDb.supplyPools.unshift(newPool);

    if (payload.demand_pool_id) {
      const demand = mockDb.demandPools.find((d) => d.id === payload.demand_pool_id);
      if (demand && demand.status === "OPEN") {
        demand.status = "CONVERTED_TO_SUPPLY";
        demand.converted_supply_pool_id = newPool.id;
      }
    }

    return {
      ok: true,
      data: {
        ...withActorPoolActions(newPool, actor),
        ai_source: sorted.ai_source,
      },
    };
  },

  async markPoolReady(poolId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/supply-pools/${encodeURIComponent(poolId)}/mark-ready`, {
        method: "POST",
      });
    }

    const actor = getStoredUser();
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    if (!isVerifiedSupplier(actor) || pool.supplier?.id !== actor.supplier_id) {
      return mockError("FORBIDDEN", "You do not own this supply pool.", 403);
    }
    if (pool.status !== "ESCROWED_LOCKED" || (pool.disputed_slots || 0) > 0) {
      return mockError("POOL_NOT_JOINABLE", "Pool must be Escrowed with zero disputes.", 409);
    }
    pool.status = "READY_FOR_PICKUP";
    for (const o of mockDb.studentOrders) {
      if (o.supply_pool_id === pool.id) {
        o.pool_status = "READY_FOR_PICKUP";
        saveMockOrderCache(o);
      }
    }
    return { ok: true, data: withActorPoolActions(pool, actor) };
  },

  async confirmPickupCode(poolId, pickup_code) {
    const cleanCode = String(pickup_code || "").trim().toUpperCase();
    if (!USE_MOCKS) {
      return requestLive(`/api/supply-pools/${encodeURIComponent(poolId)}/confirm-pickup`, {
        method: "POST",
        body: JSON.stringify({ pickup_code: cleanCode }),
      });
    }

    const actor = getStoredUser();
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    if (!isVerifiedSupplier(actor) || pool.supplier?.id !== actor.supplier_id) {
      return mockError("FORBIDDEN", "You do not own this supply pool.", 403);
    }
    if (pool.status !== "READY_FOR_PICKUP") {
      return mockError("POOL_NOT_JOINABLE", "Pool must be Ready for Pickup.", 409);
    }
    if ((pool.failed_pickup_attempts || 0) >= 10) {
      return mockError(
        "PICKUP_CODE_LOCKED",
        "Too many wrong pickup codes entered. Contact Admin to unlock.",
        423
      );
    }

    const order = mockDb.studentOrders.find(
      (o) =>
        o.supply_pool_id === pool.id &&
        o.status === "PAID_IN_ESCROW" &&
        String(o.pickup_code || "").toUpperCase() === cleanCode
    );

    if (!order) {
      pool.failed_pickup_attempts = (pool.failed_pickup_attempts || 0) + 1;
      if (pool.failed_pickup_attempts >= 10) {
        return mockError(
          "PICKUP_CODE_LOCKED",
          "Too many wrong pickup codes entered. Contact Admin to unlock.",
          423
        );
      }
      return mockError(
        "INVALID_PICKUP_CODE",
        `Invalid or already-used pickup code (${pool.failed_pickup_attempts}/10 attempts).`,
        400
      );
    }

    order.status = "CONFIRMED_RECEIVED";
    order.confirmed_at = new Date().toISOString();
    saveMockOrderCache(order);
    pool.confirmed_slots = (pool.confirmed_slots || 0) + order.quantity;

    const ratio = pool.paid_slots > 0 ? pool.confirmed_slots / pool.paid_slots : 0;
    const payoutEligible = pool.paid_slots <= 2 ? ratio >= 1 : ratio >= 0.7;

    return {
      ok: true,
      data: {
        slot_order_id: order.id,
        student_name: order.student_name || "Ada Okafor",
        student_matric_no: order.student_matric_no ?? "CSC/2023/045",
        quantity: order.quantity,
        confirmed_slots: pool.confirmed_slots,
        paid_slots: pool.paid_slots,
        payout_eligible: payoutEligible,
        pool_status: pool.status,
      },
    };
  },

  async releasePoolPayout(poolId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/payments/pools/${encodeURIComponent(poolId)}/release`, {
        method: "POST",
      });
    }

    const actor = getStoredUser();
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    const actions = computePoolAllowedActions(pool, actor);
    if (!actions.can_trigger_payout) {
      return mockError(
        "PAYOUT_NOT_ELIGIBLE",
        "Pool needs >=70% confirmed pickups (100% if <=2 slots) and 0 disputes.",
        409
      );
    }

    const payoutAmountKobo = pool.slot_price_kobo * pool.paid_slots;
    const payoutRef = `PO-${pool.id.slice(0, 12).toUpperCase()}`;
    const nowIso = new Date().toISOString();
    pool.status = "SETTLED";
    pool.payout_status = "SUCCEEDED";
    pool.payout_reference = payoutRef;
    mockDb.supplierRevenueKobo += payoutAmountKobo;

    const evt = {
      id: `evt_pay_${Date.now()}`,
      supply_pool_id: pool.id,
      event_type: "PAYOUT_SUPPLIER",
      amount_kobo: payoutAmountKobo,
      external_ref: maskExternalRef(payoutRef),
      created_at: nowIso,
    };
    pool.escrow_ledger = [evt, ...(pool.escrow_ledger || [])];
    mockDb.recentLedgerEvents.unshift(evt);

    for (const o of mockDb.studentOrders) {
      if (o.supply_pool_id === pool.id) {
        o.pool_status = "SETTLED";
        saveMockOrderCache(o);
      }
    }

    return {
      ok: true,
      data: {
        supply_pool_id: pool.id,
        payout_reference: payoutRef,
        payout_status: "SUCCEEDED",
        pool_status: "SETTLED",
        simulated_sandbox_fallback: false,
      },
    };
  },

  // --- Admin Moderation & Escrow Controls (P4) ---
  async getAdminOverview() {
    if (!USE_MOCKS) {
      return requestLive("/api/admin/overview");
    }

    const actor = getStoredUser();
    if (!isAdminRole(actor)) {
      return mockError("FORBIDDEN", "Admin access required.", 403);
    }

    return {
      ok: true,
      data: {
        pending_suppliers: clone(
          mockDb.pendingSuppliers.filter((s) => s.status === "PENDING_APPROVAL")
        ),
        active_pools: mockDb.supplyPools
          .filter((p) => ["FUNDING", "ESCROWED_LOCKED", "READY_FOR_PICKUP"].includes(p.status))
          .map((p) => withActorPoolActions(p, actor)),
        disputed_pools: mockDb.supplyPools
          .filter((p) => p.status === "DISPUTED")
          .map((p) => withActorPoolActions(p, actor)),
        recent_ledger_events: clone(mockDb.recentLedgerEvents.slice(0, 25)),
      },
    };
  },

  async approveSupplier(supplierId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/admin/suppliers/${encodeURIComponent(supplierId)}/approve`, {
        method: "POST",
      });
    }

    const actor = getStoredUser();
    if (!isAdminRole(actor)) return mockError("FORBIDDEN", "Admin access required.", 403);
    const sup = mockDb.pendingSuppliers.find((s) => s.id === supplierId);
    if (!sup || sup.status !== "PENDING_APPROVAL") {
      return mockError("NOT_FOUND", "Pending supplier application not found.", 404);
    }
    sup.status = "VERIFIED";
    mockDb.topSuppliers.push({
      ...clone(sup),
      strikes_count: 0,
      avg_rating: 5.0,
      reviews_count: 0,
      fulfilled_pools_count: 0,
      defaulted_pools_count: 0,
      fulfillment_rate_pct: 100,
      total_units_sold: 0,
      unique_students_served: 0,
      top_items_sold: [],
      reviews: [],
    });
    return { ok: true, data: clone(sup) };
  },

  async banSupplier(supplierId, reason) {
    const cleanReason = String(reason || "").trim() || "Violated campus escrow trust rules";
    if (!USE_MOCKS) {
      return requestLive(`/api/admin/suppliers/${encodeURIComponent(supplierId)}/ban`, {
        method: "POST",
        body: JSON.stringify({ reason: cleanReason }),
      });
    }

    const actor = getStoredUser();
    if (!isAdminRole(actor)) return mockError("FORBIDDEN", "Admin access required.", 403);
    const sup =
      mockDb.pendingSuppliers.find((s) => s.id === supplierId) ||
      mockDb.topSuppliers.find((s) => s.id === supplierId);
    if (!sup) return mockError("NOT_FOUND", "Supplier not found.", 404);
    sup.status = "BANNED";
    return { ok: true, data: clone(sup) };
  },

  async processPoolExpiry(poolId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/admin/pools/${encodeURIComponent(poolId)}/process-expiry`, {
        method: "POST",
      });
    }

    const actor = getStoredUser();
    if (!isAdminRole(actor)) return mockError("FORBIDDEN", "Admin access required.", 403);
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    if (pool.status !== "FUNDING") {
      return mockError("PAYOUT_NOT_ELIGIBLE", "Only FUNDING pools can expire for refund.", 409);
    }

    let refundedCount = 0;
    const nowIso = new Date().toISOString();
    for (const o of mockDb.studentOrders) {
      if (o.supply_pool_id === pool.id && o.status === "PAID_IN_ESCROW") {
        o.status = "REFUNDED";
        o.refunded_at = nowIso;
        o.pool_status = "EXPIRED_REFUNDED";
        saveMockOrderCache(o);
        refundedCount += 1;
      }
    }

    pool.status = "EXPIRED_REFUNDED";
    const evt = {
      id: `evt_exp_${Date.now()}`,
      supply_pool_id: pool.id,
      event_type: "REFUND_BUYER",
      amount_kobo: pool.slot_price_kobo * pool.paid_slots,
      external_ref: `EXP-${pool.id.slice(0, 8).toUpperCase()}`,
      created_at: nowIso,
    };
    pool.escrow_ledger = [evt, ...(pool.escrow_ledger || [])];
    mockDb.recentLedgerEvents.unshift(evt);

    return {
      ok: true,
      data: {
        supply_pool_id: pool.id,
        refunded_count: refundedCount || pool.paid_slots,
        failed_count: 0,
        pool_status: "EXPIRED_REFUNDED",
      },
    };
  },

  async resolvePoolDispute(poolId, { resolution, note = "" }) {
    if (!USE_MOCKS) {
      return requestLive(`/api/admin/pools/${encodeURIComponent(poolId)}/resolve-dispute`, {
        method: "POST",
        body: JSON.stringify({ resolution, note: String(note || "").trim() }),
      });
    }

    const actor = getStoredUser();
    if (!isAdminRole(actor)) return mockError("FORBIDDEN", "Admin access required.", 403);
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    if (pool.status !== "DISPUTED") {
      return mockError("PAYOUT_NOT_ELIGIBLE", "Pool must be in DISPUTED status.", 409);
    }

    const nowIso = new Date().toISOString();
    if (resolution === "RELEASE_TO_SUPPLIER") {
      const amt = pool.slot_price_kobo * pool.paid_slots;
      const payoutRef = `PO-${pool.id.slice(0, 12).toUpperCase()}`;
      pool.status = "SETTLED";
      pool.payout_status = "SUCCEEDED";
      pool.payout_reference = payoutRef;
      pool.disputed_slots = 0;
      mockDb.supplierRevenueKobo += amt;
      for (const o of mockDb.studentOrders) {
        if (o.supply_pool_id === pool.id) {
          o.pool_status = "SETTLED";
          if (o.status === "DISPUTED") o.status = "PAID_IN_ESCROW";
          saveMockOrderCache(o);
        }
      }
      const evt = {
        id: `evt_res_${Date.now()}`,
        supply_pool_id: pool.id,
        event_type: "PAYOUT_SUPPLIER",
        amount_kobo: amt,
        external_ref: maskExternalRef(payoutRef),
        created_at: nowIso,
      };
      pool.escrow_ledger = [evt, ...(pool.escrow_ledger || [])];
      mockDb.recentLedgerEvents.unshift(evt);
      return {
        ok: true,
        data: {
          resolution,
          supply_pool_id: pool.id,
          payout_status: "SUCCEEDED",
          pool_status: "SETTLED",
        },
      };
    }

    let refundedCount = 0;
    for (const o of mockDb.studentOrders) {
      if (
        o.supply_pool_id === pool.id &&
        (o.status === "PAID_IN_ESCROW" || o.status === "DISPUTED")
      ) {
        o.status = "REFUNDED";
        o.refunded_at = nowIso;
        o.pool_status = "DEFAULTED_REFUNDED";
        saveMockOrderCache(o);
        refundedCount += 1;
      }
    }
    pool.status = "DEFAULTED_REFUNDED";

    const sup = mockDb.topSuppliers.find((s) => s.id === pool.supplier?.id);
    if (sup) {
      sup.strikes_count = (sup.strikes_count || 0) + 1;
      if (sup.strikes_count >= 2) sup.status = "BANNED";
      if (pool.supplier) {
        pool.supplier.strikes_count = sup.strikes_count;
        pool.supplier.status = sup.status;
      }
    }

    const evt = {
      id: `evt_def_${Date.now()}`,
      supply_pool_id: pool.id,
      event_type: "REFUND_BUYER",
      amount_kobo: pool.slot_price_kobo * pool.paid_slots,
      external_ref: `DEF-${pool.id.slice(0, 8).toUpperCase()}`,
      created_at: nowIso,
    };
    pool.escrow_ledger = [evt, ...(pool.escrow_ledger || [])];
    mockDb.recentLedgerEvents.unshift(evt);

    return {
      ok: true,
      data: {
        resolution,
        supply_pool_id: pool.id,
        refunded_count: refundedCount,
        pool_status: "DEFAULTED_REFUNDED",
        supplier_strikes_count: sup?.strikes_count || 1,
        supplier_status: sup?.status || "VERIFIED",
      },
    };
  },

  async resetPickupLock(poolId) {
    if (!USE_MOCKS) {
      return requestLive(`/api/admin/pools/${encodeURIComponent(poolId)}/reset-pickup-lock`, {
        method: "POST",
      });
    }
    const actor = getStoredUser();
    if (!isAdminRole(actor)) return mockError("FORBIDDEN", "Admin access required.", 403);
    const pool = mockDb.supplyPools.find((p) => p.id === poolId);
    if (!pool) return mockError("NOT_FOUND", "Supply pool not found.", 404);
    pool.failed_pickup_attempts = 0;
    return { ok: true, data: { supply_pool_id: pool.id, failed_pickup_attempts: 0 } };
  },
};
