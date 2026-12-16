import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  BadgeCheck,
  Building2,
  CheckCircle2,
  KeyRound,
  Lock,
  PackageCheck,
  PlusCircle,
  Send,
  Star,
  Store,
} from "lucide-react";
import { apiClient } from "../api/client";
import { formatNaira } from "../api/formatters";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/StatusBadge";
import "./OpsHub.css";

function SupplierOnboardingView({ user, existingProfile, onSubmitted }) {
  const [banks, setBanks] = useState([]);
  const [banksError, setBanksError] = useState("");
  const [supplierType, setSupplierType] = useState(
    user?.matric_no ? "STUDENT_VENDOR" : "CAMPUS_VENDOR"
  );
  const [businessName, setBusinessName] = useState("");
  const [whatsappPhone, setWhatsappPhone] = useState("");
  const [campusLandmark, setCampusLandmark] = useState("");
  const [matricNo, setMatricNo] = useState(user?.matric_no || "");
  const [bankCode, setBankCode] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [verifiedBank, setVerifiedBank] = useState(null);
  const [verifyBusy, setVerifyBusy] = useState(false);
  const [applyBusy, setApplyBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    (async () => {
      const res = await apiClient.getBanks();
      if (!active) return;
      if (!res.ok) {
        setBanksError(res.error?.message || "Could not load Nigerian banks list. Refresh to retry.");
        return;
      }
      const list = Array.isArray(res.data) ? res.data : [];
      setBanks(list);
      if (list.length > 0) setBankCode(list[0].bank_code);
    })();
    return () => {
      active = false;
    };
  }, []);

  if (existingProfile) {
    const isBanned = existingProfile.status === "BANNED";
    return (
      <div className="card ops-section" style={{ marginTop: 18 }}>
        <div className="ops-item-head">
          <div>
            <h2 style={{ fontSize: 20 }}>{existingProfile.business_name}</h2>
            <p className="form-hint" style={{ marginTop: 4 }}>
              Bank Verified: <strong>{existingProfile.verified_account_name}</strong> (
              {existingProfile.bank_name} · {existingProfile.account_number})
            </p>
          </div>
          <span
            className={`status-badge ${
              isBanned ? "status-badge--danger" : "status-badge--funding"
            }`}
          >
            {isBanned ? "Banned from Campus Pools" : "Pending Admin Approval"}
          </span>
        </div>
        <p className="form-hint" style={{ marginTop: 12 }}>
          {isBanned
            ? "This supplier account has been blacklisted from publishing campus pools. Contact support if you believe this is an error."
            : "Your Novac NIBSS bank details are verified and queued for review."}
        </p>
      </div>
    );
  }

  async function handleVerifyBank() {
    setError("");
    setVerifiedBank(null);
    setVerifyBusy(true);
    try {
      const res = await apiClient.verifyBankAccount({
        bank_code: bankCode,
        account_number: accountNumber,
      });
      if (!res.ok) {
        setError(res.error?.message || "Could not verify bank account with Novac.");
        return;
      }
      setVerifiedBank(res.data);
    } finally {
      setVerifyBusy(false);
    }
  }

  async function handleApplySubmit(e) {
    e.preventDefault();
    setError("");
    if (!verifiedBank) {
      setError("Please verify your bank account via Novac NIBSS first.");
      return;
    }

    const selectedBank = banks.find((b) => b.bank_code === bankCode);
    setApplyBusy(true);
    try {
      const res = await apiClient.applyAsSupplier({
        supplier_type: supplierType,
        business_name: businessName,
        whatsapp_phone: whatsappPhone,
        campus_landmark: campusLandmark,
        matric_no: supplierType === "STUDENT_VENDOR" ? matricNo.trim() || null : null,
        bank_code: bankCode,
        bank_name: selectedBank?.bank_name || verifiedBank.bank_name || "Nigerian Bank",
        account_number: accountNumber,
      });
      if (!res.ok) {
        setError(res.error?.message || "Could not submit supplier application.");
        return;
      }
      onSubmitted?.(res.data);
    } finally {
      setApplyBusy(false);
    }
  }

  return (
    <section className="card ops-section" aria-label="Supplier Onboarding">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Building2 size={20} color="var(--brand-primary)" aria-hidden="true" />
        <h2 style={{ fontSize: 20 }}>Verify Your Campus Supplier Account</h2>
      </div>
      <p className="form-hint" style={{ marginTop: 4 }}>
        All suppliers pass live Novac bank account verification and approval before publishing
        escrowed pools.
      </p>

      {(banksError || error) && (
        <div className="form-error" role="alert" style={{ marginTop: 14 }}>
          {error || banksError}
        </div>
      )}

      <form onSubmit={handleApplySubmit}>
        <div className="ops-form-grid">
          <div className="form-field">
            <label className="form-label" htmlFor="sup-type">
              Vendor Type
            </label>
            <select
              id="sup-type"
              className="form-input"
              value={supplierType}
              onChange={(e) => setSupplierType(e.target.value)}
            >
              <option value="STUDENT_VENDOR">Student Vendor (with Matric)</option>
              <option value="CAMPUS_VENDOR">Campus / Market Vendor</option>
            </select>
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="sup-biz">
              Business / Store Name
            </label>
            <input
              id="sup-biz"
              className="form-input"
              value={businessName}
              onChange={(e) => setBusinessName(e.target.value)}
              placeholder="Sabo Grain & Egg Depot"
              required
            />
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="sup-phone">
              WhatsApp Number
            </label>
            <input
              id="sup-phone"
              className="form-input mono"
              value={whatsappPhone}
              onChange={(e) => setWhatsappPhone(e.target.value)}
              placeholder="08031234567"
              required
            />
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="sup-landmark">
              Campus Landmark / Pickup Hub
            </label>
            <input
              id="sup-landmark"
              className="form-input"
              value={campusLandmark}
              onChange={(e) => setCampusLandmark(e.target.value)}
              placeholder="SUB Car Park / Mayfair Gate"
              required
            />
          </div>

          {supplierType === "STUDENT_VENDOR" && (
            <div className="form-field">
              <label className="form-label" htmlFor="sup-matric">
                OAU Matric Number
              </label>
              <input
                id="sup-matric"
                className="form-input mono"
                value={matricNo}
                onChange={(e) => setMatricNo(e.target.value)}
                placeholder="CSC/2023/045"
                required
              />
            </div>
          )}
        </div>

        <div
          style={{
            marginTop: 18,
            padding: 16,
            borderRadius: "var(--radius-md)",
            background: "var(--surface-subtle)",
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          <strong style={{ fontSize: 14 }}>Novac Bank Verification (NIBSS Lookup)</strong>
          <div className="ops-bank-row">
            <div className="form-field" style={{ flex: "1 1 220px" }}>
              <label className="form-label" htmlFor="sup-bank">
                Bank
              </label>
              <select
                id="sup-bank"
                className="form-input"
                value={bankCode}
                onChange={(e) => {
                  setBankCode(e.target.value);
                  setVerifiedBank(null);
                }}
              >
                {banks.map((b) => (
                  <option key={b.bank_code} value={b.bank_code}>
                    {b.bank_name}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-field" style={{ flex: "1 1 180px" }}>
              <label className="form-label" htmlFor="sup-acct">
                10-Digit Account Number
              </label>
              <input
                id="sup-acct"
                className="form-input mono"
                inputMode="numeric"
                maxLength={10}
                value={accountNumber}
                onChange={(e) => {
                  setAccountNumber(e.target.value.replace(/\D/g, ""));
                  setVerifiedBank(null);
                }}
                placeholder="0123456789"
                required
              />
            </div>

            <button
              type="button"
              className="btn btn-secondary"
              disabled={verifyBusy || !bankCode || accountNumber.length !== 10}
              onClick={handleVerifyBank}
            >
              {verifyBusy ? "Checking NIBSS..." : "Verify Bank Account"}
            </button>
          </div>

          {verifiedBank && (
            <div className="ops-bank-verified" role="status">
              <CheckCircle2 size={16} aria-hidden="true" />
              <span>Bank Verified by Novac: {verifiedBank.verified_account_name}</span>
            </div>
          )}
        </div>

        <button
          type="submit"
          className="btn btn-primary"
          style={{ marginTop: 18 }}
          disabled={applyBusy || !verifiedBank}
        >
          <Send size={15} />
          {applyBusy ? "Submitting Application..." : "Submit Application for Review"}
        </button>
      </form>
    </section>
  );
}

export function SupplierHubPage() {
  const { user, isVerifiedSupplier, refreshSession } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const claimDemand = location.state?.claimDemand || null;

  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  // Publish Supply Pool Form
  const [showPublish, setShowPublish] = useState(Boolean(claimDemand));
  const [title, setTitle] = useState(claimDemand ? `${claimDemand.display_title} (Bulk Pool)` : "");
  const [description, setDescription] = useState(
    claimDemand
      ? `Wholesale bulk pool converted from ${claimDemand.request_count} OAU student requests. Inspect at pickup before sharing your 6-char code.`
      : ""
  );
  const [imageUrl, setImageUrl] = useState("");
  const [soloPriceNaira, setSoloPriceNaira] = useState(
    claimDemand ? String(Math.round((claimDemand.avg_target_price_kobo * 1.25) / 100)) : ""
  );
  const [slotPriceNaira, setSlotPriceNaira] = useState(
    claimDemand ? String(Math.round(claimDemand.avg_target_price_kobo / 100)) : ""
  );
  const [minSlots, setMinSlots] = useState("4");
  const [maxSlots, setMaxSlots] = useState("6");
  const [pickupLocation, setPickupLocation] = useState("SUB Car Park (OAU Campus)");
  const [pickupWindow, setPickupWindow] = useState("Ready within 24-48 hrs after pool fills");
  const [deadlineHours, setDeadlineHours] = useState("48");
  const [publishBusy, setPublishBusy] = useState(false);

  // Per-pool loading guards, pickup code inputs, & feedback
  const [busyPools, setBusyPools] = useState({});
  const [codeInputs, setCodeInputs] = useState({});
  const [poolFeedback, setPoolFeedback] = useState({});
  const reqSeqRef = useRef(0);

  const setPoolBusy = useCallback((poolId, isBusy) => {
    setBusyPools((prev) => {
      const next = { ...prev };
      if (isBusy) next[poolId] = true;
      else delete next[poolId];
      return next;
    });
  }, []);

  useEffect(() => {
    if (!claimDemand) return;
    setShowPublish(true);
    setTitle(`${claimDemand.display_title} (Bulk Pool)`);
    setDescription(
      `Wholesale bulk pool converted from ${claimDemand.request_count} OAU student requests. Inspect at pickup before sharing your 6-char code.`
    );
    setSoloPriceNaira(String(Math.round((claimDemand.avg_target_price_kobo * 1.25) / 100)));
    setSlotPriceNaira(String(Math.round(claimDemand.avg_target_price_kobo / 100)));
  }, [claimDemand]);

  const loadDashboard = useCallback(async ({ silent = false } = {}) => {
    const seq = ++reqSeqRef.current;
    if (!silent) setLoading(true);
    setError("");
    const res = await apiClient.getMySupplierDashboard();
    if (seq !== reqSeqRef.current) return;

    if (res.ok) {
      setDashboard(res.data);
    } else if (res.status === 404 || res.error?.code === "NOT_FOUND") {
      setDashboard(null);
    } else {
      if (!silent) setDashboard(null);
      setError(res.error?.message || "Could not load supplier hub.");
    }
    if (!silent) setLoading(false);
  }, []);

  useEffect(() => {
    loadDashboard();
    return () => {
      reqSeqRef.current += 1;
    };
  }, [loadDashboard, user?.id, user?.supplier_status]);

  useEffect(() => {
    const remoteStatus = dashboard?.supplier?.status;
    if (remoteStatus && remoteStatus !== user?.supplier_status) {
      refreshSession();
    }
  }, [dashboard?.supplier?.status, user?.supplier_status, refreshSession]);

  async function handlePublishPool(e) {
    e.preventDefault();
    setError("");
    setToast("");

    const soloKobo = Math.round(Number(soloPriceNaira) * 100);
    const slotKobo = Math.round(Number(slotPriceNaira) * 100);
    const minS = Math.floor(Number(minSlots));
    const maxS = Math.floor(Number(maxSlots));

    if (
      !Number.isFinite(soloKobo) ||
      !Number.isFinite(slotKobo) ||
      slotKobo <= 0 ||
      slotKobo >= soloKobo
    ) {
      setError("Bulk slot price must be greater than ₦0 and strictly lower than the solo price.");
      return;
    }
    if (!Number.isFinite(minS) || !Number.isFinite(maxS) || minS < 1 || maxS < minS) {
      setError("Maximum slots must be greater than or equal to minimum slots.");
      return;
    }
    const cleanImageUrl = imageUrl.trim();
    if (cleanImageUrl && !/^https:\/\//i.test(cleanImageUrl)) {
      setError("Product image URL must use https:// (or leave blank for a category cover).");
      return;
    }
    const cleanDeadlineHours = Math.max(
      6,
      Math.min(168, Math.round(Number(deadlineHours) || 48))
    );

    setPublishBusy(true);
    try {
      const res = await apiClient.createSupplyPool({
        title: title.trim(),
        description: description.trim(),
        image_url: cleanImageUrl,
        pickup_location: pickupLocation.trim(),
        pickup_window: pickupWindow.trim(),
        solo_price_kobo: soloKobo,
        slot_price_kobo: slotKobo,
        min_slots: minS,
        max_slots: maxS,
        funding_deadline_hours: cleanDeadlineHours,
        demand_pool_id: claimDemand?.id || null,
      });
      if (!res.ok) {
        setError(res.error?.message || "Could not publish supply pool.");
        return;
      }
      setToast(`Published "${res.data.title}" · Categorized as ${res.data.category}.`);
      setTitle("");
      setDescription("");
      setImageUrl("");
      setSoloPriceNaira("");
      setSlotPriceNaira("");
      setShowPublish(false);
      if (claimDemand) {
        navigate("/supplier", { replace: true, state: null });
      }
      loadDashboard({ silent: true });
    } finally {
      setPublishBusy(false);
    }
  }

  async function handleMarkReady(poolId) {
    if (busyPools[poolId]) return;
    setPoolFeedback((prev) => ({ ...prev, [poolId]: null }));
    setPoolBusy(poolId, true);
    try {
      const res = await apiClient.markPoolReady(poolId);
      if (!res.ok) {
        setPoolFeedback((prev) => ({
          ...prev,
          [poolId]: { tone: "danger", message: res.error?.message || "Failed to mark ready." },
        }));
        return;
      }
      setPoolFeedback((prev) => ({
        ...prev,
        [poolId]: { tone: "success", message: "Pool marked Ready for Pickup!" },
      }));
      loadDashboard({ silent: true });
    } finally {
      setPoolBusy(poolId, false);
    }
  }

  async function handleVerifyPickup(e, poolId) {
    e.preventDefault();
    if (busyPools[poolId]) return;
    const code = codeInputs[poolId] || "";
    setPoolFeedback((prev) => ({ ...prev, [poolId]: null }));
    setPoolBusy(poolId, true);
    try {
      const res = await apiClient.confirmPickupCode(poolId, code);
      if (!res.ok) {
        setPoolFeedback((prev) => ({
          ...prev,
          [poolId]: { tone: "danger", message: res.error?.message || "Invalid pickup code." },
        }));
        return;
      }
      setCodeInputs((prev) => ({ ...prev, [poolId]: "" }));
      setPoolFeedback((prev) => ({
        ...prev,
        [poolId]: {
          tone: "success",
          message: `Confirmed ${res.data.student_name} (${res.data.confirmed_slots}/${res.data.paid_slots} slots). ${
            res.data.payout_eligible ? "Payout threshold reached!" : ""
          }`,
        },
      }));
      loadDashboard({ silent: true });
    } finally {
      setPoolBusy(poolId, false);
    }
  }

  async function handleReleasePayout(poolId) {
    if (busyPools[poolId]) return;
    setPoolFeedback((prev) => ({ ...prev, [poolId]: null }));
    setPoolBusy(poolId, true);
    try {
      const res = await apiClient.releasePoolPayout(poolId);
      if (!res.ok) {
        setPoolFeedback((prev) => ({
          ...prev,
          [poolId]: { tone: "danger", message: res.error?.message || "Payout failed." },
        }));
        return;
      }
      setPoolFeedback((prev) => ({
        ...prev,
        [poolId]: {
          tone: "success",
          message: `Novac Payout Settled (${res.data.payout_reference})${
            res.data.simulated_sandbox_fallback ? " [Sandbox fallback]" : ""
          }.`,
        },
      }));
      loadDashboard({ silent: true });
    } finally {
      setPoolBusy(poolId, false);
    }
  }

  const supplier = dashboard?.supplier;
  const hasVerifiedDashboard = isVerifiedSupplier || supplier?.status === "VERIFIED";
  const ownedPools = dashboard?.owned_pools || [];

  return (
    <div>
      <section className="card ops-hero" aria-label="Supplier Hub Header">
        <div>
          <span className="shell-kicker">
            <Store size={13} aria-hidden="true" />
            Supplier Operations Hub
          </span>
          <h1 style={{ marginTop: 10, fontSize: "clamp(23px, 2.8vw, 30px)" }}>
            {hasVerifiedDashboard && supplier
              ? supplier.business_name
              : "Campus Supplier Onboarding & Pools"}
          </h1>
          <p className="form-hint" style={{ marginTop: 6, maxWidth: "64ch", fontSize: 14.5 }}>
            {hasVerifiedDashboard
              ? "Manage active bulk pools, confirm student 6-char pickup codes, and release Novac escrow payouts."
              : "Verify your bank account via Novac NIBSS and apply to launch escrowed bulk pools on OAU."}
          </p>
        </div>

        {hasVerifiedDashboard && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setShowPublish((prev) => !prev)}
          >
            <PlusCircle size={16} />
            {showPublish ? "Hide Publish Form" : "Publish Supply Pool"}
          </button>
        )}
      </section>

      {toast && (
        <div className="toast-banner" role="status">
          {toast}
        </div>
      )}

      {error && (
        <div className="form-error" role="alert" style={{ marginTop: 14 }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="card ops-section" aria-busy="true">
          <div className="skeleton" style={{ height: 110 }} />
        </div>
      ) : !hasVerifiedDashboard ? (
        <SupplierOnboardingView
          user={user}
          existingProfile={supplier}
          onSubmitted={() => {
            setToast("Supplier application submitted with verified bank details!");
            loadDashboard({ silent: true });
          }}
        />
      ) : (
        <>
          <div className="ops-stats-grid" aria-label="Private Supplier Analytics">
            <div className="card ops-stat-card is-private">
              <span className="ops-stat-label">Private Total Earnings</span>
              <span className="ops-stat-value">{formatNaira(dashboard?.total_revenue_kobo)}</span>
              <span className="form-hint">Settled payouts (private)</span>
            </div>
            <div className="card ops-stat-card">
              <span className="ops-stat-label">Locked in Escrow</span>
              <span className="ops-stat-value">{formatNaira(dashboard?.pending_escrow_kobo)}</span>
              <span className="form-hint">Pending pickup confirmation</span>
            </div>
            <div className="card ops-stat-card">
              <span className="ops-stat-label">Units Sold / Buyers</span>
              <span className="ops-stat-value">
                {supplier?.total_units_sold ?? 0} / {supplier?.unique_students_served ?? 0}
              </span>
              <span className="form-hint">{supplier?.fulfillment_rate_pct ?? 100}% fulfilled</span>
            </div>
            <div className="card ops-stat-card">
              <span className="ops-stat-label">Verified Rating</span>
              <span className="ops-stat-value">
                <Star
                  size={16}
                  fill="var(--brand-gold)"
                  color="var(--brand-gold)"
                  style={{ marginRight: 4, verticalAlign: "-2px" }}
                  aria-hidden="true"
                />
                {Number(supplier?.avg_rating || 0).toFixed(1)}
              </span>
              <span className="form-hint">{supplier?.reviews_count ?? 0} student reviews</span>
            </div>
          </div>

          {showPublish && (
            <section className="card ops-section" aria-label="Publish Supply Pool">
              <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 8 }}>
                <h2 style={{ fontSize: 19 }}>
                  {claimDemand
                    ? `Convert Demand: ${claimDemand.display_title}`
                    : "Publish New Supply Pool"}
                </h2>
                <span className="form-hint">Category is automatically assigned on submit</span>
              </div>

              <form onSubmit={handlePublishPool}>
                <div className="ops-form-grid">
                  <div className="form-field" style={{ gridColumn: "1 / -1" }}>
                    <label className="form-label" htmlFor="pub-title">
                      Pool Title
                    </label>
                    <input
                      id="pub-title"
                      className="form-input"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="50kg Mama Gold Rice Split (10kg / slot)"
                      required
                    />
                  </div>

                  <div className="form-field" style={{ gridColumn: "1 / -1" }}>
                    <label className="form-label" htmlFor="pub-desc">
                      Description &amp; Measure Details
                    </label>
                    <textarea
                      id="pub-desc"
                      rows={2}
                      className="form-input"
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="Measured 10kg packs from fresh 50kg wholesale bag."
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-solo">
                      Solo Market Price (₦)
                    </label>
                    <input
                      id="pub-solo"
                      type="number"
                      min={100}
                      className="form-input mono"
                      value={soloPriceNaira}
                      onChange={(e) => setSoloPriceNaira(e.target.value)}
                      placeholder="16000"
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-slot">
                      Bulk Slot Price (₦)
                    </label>
                    <input
                      id="pub-slot"
                      type="number"
                      min={100}
                      className="form-input mono"
                      value={slotPriceNaira}
                      onChange={(e) => setSlotPriceNaira(e.target.value)}
                      placeholder="12500"
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-min">
                      Minimum Slots to Lock Escrow
                    </label>
                    <input
                      id="pub-min"
                      type="number"
                      min={1}
                      className="form-input mono"
                      value={minSlots}
                      onChange={(e) => setMinSlots(e.target.value)}
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-max">
                      Maximum Slots
                    </label>
                    <input
                      id="pub-max"
                      type="number"
                      min={1}
                      className="form-input mono"
                      value={maxSlots}
                      onChange={(e) => setMaxSlots(e.target.value)}
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-loc">
                      Campus Pickup Location
                    </label>
                    <input
                      id="pub-loc"
                      className="form-input"
                      value={pickupLocation}
                      onChange={(e) => setPickupLocation(e.target.value)}
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-win">
                      Pickup Window
                    </label>
                    <input
                      id="pub-win"
                      className="form-input"
                      value={pickupWindow}
                      onChange={(e) => setPickupWindow(e.target.value)}
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-hours">
                      Funding Window (hours)
                    </label>
                    <input
                      id="pub-hours"
                      type="number"
                      min={6}
                      max={168}
                      className="form-input mono"
                      value={deadlineHours}
                      onChange={(e) => setDeadlineHours(e.target.value)}
                      required
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label" htmlFor="pub-img">
                      Product Image URL (optional)
                    </label>
                    <input
                      id="pub-img"
                      type="url"
                      pattern="https://.*"
                      title="Must start with https://"
                      className="form-input"
                      value={imageUrl}
                      onChange={(e) => setImageUrl(e.target.value)}
                      placeholder="https://..."
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  className="btn btn-primary"
                  style={{ marginTop: 16 }}
                  disabled={publishBusy}
                >
                  <PlusCircle size={15} />
                  {publishBusy ? "Publishing Pool..." : "Publish Escrowed Supply Pool"}
                </button>
              </form>
            </section>
          )}

          <section className="card ops-section" aria-label="Managed Supply Pools">
            <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 8 }}>
              <h2 style={{ fontSize: 19 }}>Your Supply Pools ({ownedPools.length})</h2>
              <span className="form-hint">
                Payout unlocks at ≥70% confirmed pickups (100% if ≤2 paid slots) &amp; 0 disputes
              </span>
            </div>

            {ownedPools.length === 0 ? (
              <p className="form-hint" style={{ marginTop: 12 }}>
                No supply pools yet. Click &ldquo;Publish Supply Pool&rdquo; or claim one from the
                Demand Board!
              </p>
            ) : (
              <div className="ops-cards-stack">
                {ownedPools.map((pool) => {
                  const fb = poolFeedback[pool.id];
                  const isBusy = Boolean(busyPools[pool.id]);
                  const canMarkReady = Boolean(pool.allowed_actions?.can_mark_ready);
                  const canVerifyCode = Boolean(pool.allowed_actions?.can_verify_pickup_code);
                  const canPayout = Boolean(pool.allowed_actions?.can_trigger_payout);

                  return (
                    <article key={pool.id} className="ops-item-card">
                      <div className="ops-item-head">
                        <div>
                          <Link
                            to={`/pools/${pool.id}`}
                            style={{ fontWeight: 800, fontSize: 16.5 }}
                          >
                            {pool.title}
                          </Link>
                          <div className="form-hint mono" style={{ marginTop: 4 }}>
                            {formatNaira(pool.slot_price_kobo)} / slot · Paid {pool.paid_slots}/
                            {pool.max_slots} · Confirmed {pool.confirmed_slots}/{pool.paid_slots}
                          </div>
                        </div>
                        <StatusBadge status={pool.status} type="pool" />
                      </div>

                      {fb && (
                        <div
                          className={fb.tone === "danger" ? "form-error" : "ops-bank-verified"}
                          role="status"
                        >
                          {fb.tone === "danger" ? (
                            <AlertTriangle size={14} aria-hidden="true" />
                          ) : (
                            <BadgeCheck size={15} aria-hidden="true" />
                          )}
                          <span>{fb.message}</span>
                        </div>
                      )}

                      <div className="ops-controls-row">
                        {canMarkReady && (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={isBusy}
                            onClick={() => handleMarkReady(pool.id)}
                          >
                            <PackageCheck size={15} />
                            Mark Ready for Pickup
                          </button>
                        )}

                        {canVerifyCode && (
                          <form
                            className="ops-code-verifier"
                            onSubmit={(e) => handleVerifyPickup(e, pool.id)}
                          >
                            <input
                              aria-label={`Buyer pickup code for ${pool.title}`}
                              className="form-input ops-code-input"
                              placeholder="OAU-7K4M"
                              disabled={isBusy}
                              value={codeInputs[pool.id] || ""}
                              onChange={(e) =>
                                setCodeInputs((prev) => ({
                                  ...prev,
                                  [pool.id]: e.target.value.toUpperCase(),
                                }))
                              }
                              required
                            />
                            <button type="submit" className="btn btn-secondary btn-sm" disabled={isBusy}>
                              <KeyRound size={14} />
                              Verify Pickup Code
                            </button>
                          </form>
                        )}

                        {canPayout && (
                          <button
                            type="button"
                            className="btn btn-accent btn-sm"
                            disabled={isBusy}
                            onClick={() => handleReleasePayout(pool.id)}
                          >
                            <Lock size={14} />
                            Release Novac Payout
                          </button>
                        )}

                        {pool.payout_reference && (
                          <span className="form-hint mono">
                            Payout Ref: {pool.payout_reference} ({pool.payout_status})
                          </span>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
