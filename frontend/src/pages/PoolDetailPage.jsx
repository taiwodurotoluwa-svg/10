import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  BadgeCheck,
  CalendarClock,
  Check,
  Clock,
  Lock,
  MapPin,
  Package,
  Share2,
  ShieldCheck,
  Star,
} from "lucide-react";
import { apiClient, savePendingNovacRef } from "../api/client";
import {
  computeCheckoutFeeKobo,
  formatDateTime,
  formatNaira,
  maskExternalRef,
} from "../api/formatters";
import { BRAND } from "../config/brand";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/StatusBadge";
import "../components/PoolCard.css";
import "./PoolDetailPage.css";

const ESCROW_STEPS = [
  { key: "FUNDING", title: "1. Funding", sub: "Students join slots" },
  { key: "ESCROWED_LOCKED", title: "2. Escrowed", sub: "Min met, locked in Novac" },
  { key: "READY_FOR_PICKUP", title: "3. Pickup Ready", sub: "Inspect & share 6-char code" },
  { key: "SETTLED", title: "4. Settled", sub: "Supplier paid via Novac" },
];

const STEP_INDEX = {
  FUNDING: 0,
  ESCROWED_LOCKED: 1,
  READY_FOR_PICKUP: 2,
  SETTLED: 3,
};

export function PoolDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();

  const [pool, setPool] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [failedImgUrl, setFailedImgUrl] = useState(null);
  const [quantity, setQuantity] = useState(1);
  const [checkoutBusy, setCheckoutBusy] = useState(false);
  const [checkoutError, setCheckoutError] = useState("");
  const [shareCopied, setShareCopied] = useState(false);
  const shareTimerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (shareTimerRef.current) clearTimeout(shareTimerRef.current);
    };
  }, []);

  useEffect(() => {
    let active = true;
    async function loadPool() {
      setLoading(true);
      setError("");
      setCheckoutError("");
      const res = await apiClient.getSupplyPool(id);
      if (!active) return;

      if (res.ok) {
        setPool(res.data);
        setQuantity(1);
      } else {
        setPool(null);
        setError(res.error?.message || "Could not load supply pool.");
      }
      setLoading(false);
    }
    loadPool();
    return () => {
      active = false;
    };
  }, [id, user]);

  if (loading) {
    return (
      <div className="card" style={{ padding: 24, display: "grid", gap: 14 }} aria-busy="true">
        <div className="skeleton" style={{ height: 220 }} />
        <div className="skeleton" style={{ height: 28, width: "65%" }} />
        <div className="skeleton" style={{ height: 80 }} />
      </div>
    );
  }

  if (error || !pool) {
    return (
      <div className="card" style={{ padding: 28, display: "grid", gap: 12 }}>
        <h2>Supply Pool Unavailable</h2>
        <div className="form-error" role="alert">
          {error || "This supply pool could not be found."}
        </div>
        <Link to="/" className="btn btn-secondary" style={{ width: "fit-content" }}>
          <ArrowLeft size={15} />
          Back to Supply Pools
        </Link>
      </div>
    );
  }

  const maxSlots = Math.max(1, Number(pool.max_slots) || 1);
  const paidSlots = Math.max(0, Number(pool.paid_slots) || 0);
  const remainingSlots = Math.max(0, maxSlots - paidSlots);
  const maxSelectable = Math.max(1, remainingSlots);
  const safeQty = Math.min(quantity, maxSelectable);

  const principalKobo = pool.slot_price_kobo * safeQty;
  const feeKobo =
    safeQty === 1 && Number.isFinite(Number(pool.fee_kobo))
      ? Number(pool.fee_kobo)
      : computeCheckoutFeeKobo(pool.slot_price_kobo, safeQty);
  const totalPayableKobo = principalKobo + feeKobo;

  const canJoin = Boolean(pool.allowed_actions?.can_join) && remainingSlots > 0;
  const activeStepIdx = STEP_INDEX[pool.status] ?? -1;
  const isExceptionState =
    pool.status === "DISPUTED" ||
    pool.status === "EXPIRED_REFUNDED" ||
    pool.status === "DEFAULTED_REFUNDED";

  const fillClass = isExceptionState
    ? "is-danger"
    : pool.status === "ESCROWED_LOCKED" || pool.status === "READY_FOR_PICKUP"
      ? "is-locked"
      : "";

  const isPoolOwner = Boolean(user?.supplier_id && pool.supplier?.id === user.supplier_id);
  const disabledLabel =
    pool.status !== "FUNDING"
      ? "Pool Closed for New Slots"
      : remainingSlots === 0
        ? "Pool Full"
        : isPoolOwner
          ? "You Own This Pool"
          : "Student Account Required to Join";

  const imgFailed = Boolean(pool.image_url) && failedImgUrl === pool.image_url;
  const supplier = pool.supplier || {};
  const progressPct = Math.min(100, Math.round((paidSlots / maxSlots) * 100));

  async function handleJoinAndPay() {
    setCheckoutError("");
    setCheckoutBusy(true);
    let redirecting = false;
    try {
      const res = await apiClient.initiateCheckout({
        supply_pool_id: pool.id,
        quantity: safeQty,
      });
      if (!res.ok) {
        setCheckoutError(res.error?.message || "Could not initiate Novac checkout.");
        return;
      }

      const ref = res.data?.novac_reference;
      if (ref) {
        savePendingNovacRef(ref);
      }

      const redirectUrl = res.data?.payment_redirect_url;
      if (!redirectUrl) {
        setCheckoutError("Checkout did not return a Novac redirect URL.");
        return;
      }

      if (redirectUrl.startsWith("/") && !redirectUrl.startsWith("//")) {
        redirecting = true;
        navigate(redirectUrl);
      } else if (/^https?:\/\//i.test(redirectUrl)) {
        redirecting = true;
        window.location.assign(redirectUrl);
      } else {
        setCheckoutError("Invalid checkout redirect URL returned by server.");
      }
    } finally {
      if (!redirecting) setCheckoutBusy(false);
    }
  }

  const shareText = `Join "${pool.title}" on ${BRAND.name}! Pay ${formatNaira(
    pool.slot_price_kobo
  )} instead of ${formatNaira(pool.solo_price_kobo)} (Save ${
    pool.savings_pct
  }%), backed by Novac escrow. Pickup: ${pool.pickup_location}. ${window.location.href}`;

  async function handleCopyWhatsApp() {
    try {
      await navigator.clipboard.writeText(shareText);
      setShareCopied(true);
      if (shareTimerRef.current) clearTimeout(shareTimerRef.current);
      shareTimerRef.current = setTimeout(() => setShareCopied(false), 2600);
    } catch {
      window.open(
        `https://wa.me/?text=${encodeURIComponent(shareText)}`,
        "_blank",
        "noopener,noreferrer"
      );
    }
  }

  return (
    <div>
      <Link to="/" className="pool-detail-back">
        <ArrowLeft size={15} aria-hidden="true" />
        Back to Supply Pools
      </Link>

      <div className="pool-detail-layout">
        <div className="pool-detail-main">
          <article className="card pool-detail-hero">
            <div className="pool-detail-media">
              {pool.image_url && !imgFailed ? (
                <img
                  src={pool.image_url}
                  alt={pool.title}
                  onError={() => setFailedImgUrl(pool.image_url)}
                />
              ) : (
                <div className="pool-card-fallback">
                  <Package size={38} aria-hidden="true" />
                  <span>{pool.category}</span>
                </div>
              )}

              <div className="pool-card-badges">
                <StatusBadge status={pool.status} type="pool" />
                {pool.savings_kobo > 0 && (
                  <span className="pool-savings-pill">
                    Save {formatNaira(pool.savings_kobo)} · {pool.savings_pct}%
                  </span>
                )}
              </div>
            </div>

            <div className="pool-detail-hero-body">
              <div>
                <div className="pool-card-category">{pool.category}</div>
                <h1 className="pool-detail-title" style={{ marginTop: 4 }}>
                  {pool.title}
                </h1>
              </div>

              <p className="pool-detail-desc">{pool.description}</p>

              <div className="pool-progress-wrap">
                <div className="pool-progress-meta">
                  <span>
                    <strong className="mono">{paidSlots}</strong> / {maxSlots} slots filled (Min{" "}
                    {pool.min_slots} to lock escrow)
                  </span>
                  <span className="mono" style={{ fontWeight: 700 }}>
                    {remainingSlots > 0 ? `${remainingSlots} left` : "Pool full"}
                  </span>
                </div>
                <div
                  className="pool-progress-track"
                  role="progressbar"
                  aria-valuenow={paidSlots}
                  aria-valuemin={0}
                  aria-valuemax={maxSlots}
                  aria-label={`${paidSlots} of ${maxSlots} slots filled`}
                >
                  <div className={`pool-progress-fill ${fillClass}`} style={{ width: `${progressPct}%` }} />
                </div>
              </div>

              <div className="pool-detail-facts">
                <div className="pool-fact-item">
                  <MapPin
                    size={16}
                    color="var(--brand-primary)"
                    style={{ flexShrink: 0, marginTop: 2 }}
                    aria-hidden="true"
                  />
                  <div>
                    <span className="pool-fact-label">Campus Pickup Hub</span>
                    <strong>{pool.pickup_location}</strong>
                  </div>
                </div>
                <div className="pool-fact-item">
                  <Clock
                    size={16}
                    color="var(--brand-primary)"
                    style={{ flexShrink: 0, marginTop: 2 }}
                    aria-hidden="true"
                  />
                  <div>
                    <span className="pool-fact-label">Pickup Window</span>
                    <strong>{pool.pickup_window}</strong>
                  </div>
                </div>
                <div className="pool-fact-item">
                  <CalendarClock
                    size={16}
                    color="var(--ink-muted)"
                    style={{ flexShrink: 0, marginTop: 2 }}
                    aria-hidden="true"
                  />
                  <div>
                    <span className="pool-fact-label">Funding Deadline</span>
                    <strong>{formatDateTime(pool.funding_deadline)}</strong>
                  </div>
                </div>
              </div>
            </div>
          </article>

          <section className="card escrow-stepper-card" aria-label="Escrow Progress">
            <div className="pool-section-header">
              <h2 style={{ fontSize: 18 }}>Escrow Progress</h2>
              <StatusBadge status={pool.status} type="pool" />
            </div>

            <ol className="escrow-stepper">
              {ESCROW_STEPS.map((step, idx) => {
                const isDone = !isExceptionState && activeStepIdx > idx;
                const isActive = !isExceptionState && activeStepIdx === idx;
                return (
                  <li
                    key={step.key}
                    aria-current={isActive ? "step" : undefined}
                    className={`escrow-step ${isDone ? "is-done" : isActive ? "is-active" : ""}`}
                  >
                    <span className="escrow-step-num">
                      {isDone ? "✓ COMPLETED" : isActive ? "● CURRENT" : "PENDING"}
                    </span>
                    <span className="escrow-step-title">{step.title}</span>
                    <span className="escrow-step-sub">{step.sub}</span>
                  </li>
                );
              })}
            </ol>

            {isExceptionState && (
              <div className="escrow-exception-banner" role="status">
                <AlertTriangle size={16} style={{ flexShrink: 0 }} aria-hidden="true" />
                <span>
                  {pool.status === "DISPUTED"
                    ? "Payout is frozen in Novac escrow pending Admin dispute review."
                    : "This pool did not complete; Novac refunds buyers automatically."}
                </span>
              </div>
            )}
          </section>

          <section className="card pool-section-card" aria-label="Verified Supplier">
            <div className="supplier-mini-head">
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <BadgeCheck
                    size={18}
                    color="var(--brand-primary)"
                    style={{ flexShrink: 0 }}
                    aria-hidden="true"
                  />
                  <h2 style={{ fontSize: 18 }}>{supplier.business_name}</h2>
                </div>
                <p className="form-hint" style={{ marginTop: 4 }}>
                  Landmark: {supplier.campus_landmark} ·{" "}
                  {supplier.bank_verified ? "Bank Verified by Novac NIBSS" : "Verification pending"}
                </p>
              </div>
              {supplier.strikes_count >= 1 && (
                <span className="pool-strike-warn">
                  <AlertTriangle size={12} aria-hidden="true" />
                  {supplier.strikes_count} Strike{supplier.strikes_count === 1 ? "" : "s"}
                </span>
              )}
            </div>

            <div className="supplier-metrics-row" style={{ marginTop: 14 }}>
              <div>
                <span className="supplier-metric-val">
                  <Star
                    size={12}
                    fill="var(--brand-gold)"
                    color="var(--brand-gold)"
                    style={{ marginRight: 3, verticalAlign: "-1px" }}
                    aria-hidden="true"
                  />
                  {Number(supplier.avg_rating || 0).toFixed(1)}
                </span>
                <span className="form-hint">{supplier.reviews_count} reviews</span>
              </div>
              <div>
                <span className="supplier-metric-val">{supplier.fulfillment_rate_pct ?? 100}%</span>
                <span className="form-hint">fulfillment</span>
              </div>
              <div>
                <span className="supplier-metric-val">{supplier.unique_students_served ?? 0}</span>
                <span className="form-hint">OAU buyers served</span>
              </div>
            </div>
          </section>

          <section className="card pool-section-card" aria-label="Escrow Ledger Preview">
            <div className="pool-section-header">
              <h2 style={{ fontSize: 18 }}>Live Escrow Ledger</h2>
              <span className="form-hint">References masked for student privacy</span>
            </div>

            {Array.isArray(pool.escrow_ledger) && pool.escrow_ledger.length > 0 ? (
              <ul className="ledger-list">
                {pool.escrow_ledger.map((evt) => {
                  const safeRef = evt.external_ref?.includes("***")
                    ? evt.external_ref
                    : maskExternalRef(evt.external_ref);
                  return (
                    <li key={evt.id} className="ledger-item">
                      <div>
                        <strong className="mono" style={{ fontSize: 12 }}>
                          {evt.event_type}
                        </strong>
                        <div className="form-hint mono">{safeRef}</div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <strong className="mono">{formatNaira(evt.amount_kobo)}</strong>
                        <div className="form-hint">{formatDateTime(evt.created_at)}</div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="form-hint" style={{ marginTop: 10 }}>
                No escrow deposits recorded yet. Be the first student to lock a slot!
              </p>
            )}
          </section>
        </div>

        <aside className="card checkout-card" aria-label="Join and Pay via Novac">
          <div>
            <span className="form-hint">Bulk Slot Price</span>
            <div className="checkout-price-head">
              <span className="pool-slot-price" style={{ fontSize: 26 }}>
                {formatNaira(pool.slot_price_kobo)}
              </span>
              <span className="pool-slot-unit">/ slot</span>
              {pool.solo_price_kobo > pool.slot_price_kobo && (
                <del className="pool-solo-price">
                  <span className="sr-only">Solo price </span>
                  {formatNaira(pool.solo_price_kobo)}
                </del>
              )}
            </div>
          </div>

          {canJoin && (
            <div className="checkout-qty-row">
              <span className="form-label" style={{ margin: 0 }}>
                Quantity (slots)
              </span>
              <div className="checkout-qty-controls">
                <button
                  type="button"
                  className="checkout-qty-btn"
                  aria-label="Decrease slot quantity"
                  disabled={safeQty <= 1 || checkoutBusy}
                  onClick={() => setQuantity((q) => Math.max(1, q - 1))}
                >
                  −
                </button>
                <span className="mono" style={{ minWidth: 22, textAlign: "center", fontWeight: 700 }}>
                  {safeQty}
                </span>
                <button
                  type="button"
                  className="checkout-qty-btn"
                  aria-label="Increase slot quantity"
                  disabled={safeQty >= maxSelectable || checkoutBusy}
                  onClick={() => setQuantity((q) => Math.min(maxSelectable, q + 1))}
                >
                  +
                </button>
              </div>
            </div>
          )}

          <div className="checkout-breakdown">
            <div className="checkout-line">
              <span>
                Slot Principal ({safeQty} × {formatNaira(pool.slot_price_kobo)})
              </span>
              <strong className="mono">{formatNaira(principalKobo)}</strong>
            </div>
            <div className="checkout-line">
              <span>Checkout &amp; Escrow Fee (2%, min ₦100)</span>
              <strong className="mono">{formatNaira(feeKobo)}</strong>
            </div>
            <div className="checkout-line checkout-total">
              <span>Total Payable via Novac</span>
              <span className="mono">{formatNaira(totalPayableKobo)}</span>
            </div>
          </div>

          <div className="checkout-shield-note">
            <ShieldCheck size={16} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <span>
              Your {formatNaira(principalKobo)} principal stays 100% intact in escrow until you
              inspect goods and share your 6-char pickup code.
            </span>
          </div>

          {checkoutError && (
            <div className="form-error" role="alert">
              {checkoutError}
            </div>
          )}

          <button
            type="button"
            className="btn btn-primary"
            disabled={!canJoin || checkoutBusy}
            onClick={handleJoinAndPay}
          >
            <Lock size={16} />
            {checkoutBusy
              ? "Opening Novac Checkout..."
              : canJoin
                ? `Join & Pay ${formatNaira(totalPayableKobo)} via Novac`
                : disabledLabel}
          </button>

          <div className="share-row">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ flex: 1 }}
              onClick={handleCopyWhatsApp}
            >
              {shareCopied ? <Check size={15} /> : <Share2 size={15} />}
              {shareCopied ? "Copied for WhatsApp!" : "Share to WhatsApp"}
            </button>
            <a
              href={`https://wa.me/?text=${encodeURIComponent(shareText)}`}
              target="_blank"
              rel="noopener noreferrer"
              className="btn btn-ghost btn-sm"
            >
              Open WhatsApp
            </a>
          </div>
        </aside>
      </div>
    </div>
  );
}
