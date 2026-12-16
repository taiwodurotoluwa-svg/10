import { useState } from "react";
import { Link } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { AlertTriangle, CheckCircle2, Flag, ShieldAlert, Star } from "lucide-react";
import { apiClient } from "../api/client";
import {
  formatDateTime,
  formatNaira,
  ORDER_STATUS_META,
  POOL_STATUS_META,
} from "../api/formatters";
import { StatusBadge } from "./StatusBadge";
import "./PickupPassCard.css";

export function PickupPassCard({ order, onOrderUpdated, onOpenRate }) {
  const [disputeOpen, setDisputeOpen] = useState(false);
  const [disputeReason, setDisputeReason] = useState("");
  const [disputeBusy, setDisputeBusy] = useState(false);
  const [disputeError, setDisputeError] = useState("");

  const canDispute = Boolean(order.allowed_actions?.can_report_dispute);
  const canRate = Boolean(order.allowed_actions?.can_rate_supplier);
  const alreadyRated =
    Boolean(order._rated) || (!canRate && order.status === "CONFIRMED_RECEIVED");
  const showActiveCode = Boolean(order.pickup_code) && order.status === "PAID_IN_ESCROW";
  const poolLabel = POOL_STATUS_META[order.pool_status]?.label || order.pool_status;
  const orderLabel = ORDER_STATUS_META[order.status]?.label || order.status;

  async function handleDisputeSubmit(e) {
    e.preventDefault();
    setDisputeError("");
    setDisputeBusy(true);
    try {
      const res = await apiClient.reportOrderDispute(order.id, disputeReason);
      if (!res.ok) {
        setDisputeError(res.error?.message || "Could not file dispute.");
        return;
      }
      setDisputeOpen(false);
      setDisputeReason("");
      onOrderUpdated?.();
    } finally {
      setDisputeBusy(false);
    }
  }

  return (
    <article className="card pass-card">
      <div className="pass-card-top">
        <div style={{ minWidth: 0 }}>
          <Link to={`/pools/${order.supply_pool_id}`} className="pass-title-link">
            {order.pool_title}
          </Link>
          <div className="form-hint" style={{ marginTop: 3 }}>
            Supplier: <strong>{order.supplier_name}</strong> · Pool: <strong>{poolLabel}</strong>
          </div>
        </div>
        <StatusBadge status={order.status} type="order" />
      </div>

      {order.pickup_code && (
        <div className={`pass-hero-qr ${showActiveCode ? "" : "is-inactive"}`}>
          <div className="pass-qr-frame">
            <QRCodeSVG
              aria-label={`Pickup QR code ${order.pickup_code}`}
              title={`Pickup QR code ${order.pickup_code}`}
              value={JSON.stringify({
                pool_id: order.supply_pool_id,
                order_id: order.id,
                pickup_code: order.pickup_code,
              })}
              size={104}
              level="M"
              bgColor="#ffffff"
              fgColor="#18221d"
            />
          </div>

          <div className="pass-code-block">
            <span className="pass-code-label">6-Char Pickup Code</span>
            <span className="pass-code-value">{order.pickup_code}</span>
            {showActiveCode ? (
              <span className="form-hint" style={{ color: "var(--ink-secondary)" }}>
                Show this QR or code to the supplier only after checking your items.
              </span>
            ) : (
              <span className="form-hint">
                {order.status === "CONFIRMED_RECEIVED"
                  ? `Confirmed ${formatDateTime(order.confirmed_at)}`
                  : `Status: ${orderLabel}`}
              </span>
            )}
          </div>
        </div>
      )}

      {showActiveCode && (
        <div className="pass-safety-callout" role="note">
          <ShieldAlert size={16} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
          <span>
            Inspect your goods at pickup FIRST — share this code with the supplier only when
            satisfied.
          </span>
        </div>
      )}

      <div className="pass-meta-grid">
        <div className="pass-meta-item">
          <span>Pickup Location</span>
          <strong>{order.pickup_location}</strong>
        </div>
        <div className="pass-meta-item">
          <span>Pickup Window</span>
          <strong>{order.pickup_window}</strong>
        </div>
        <div className="pass-meta-item">
          <span>Total Paid</span>
          <strong className="mono">
            {formatNaira(order.total_paid_kobo)} ({order.quantity} slot
            {order.quantity === 1 ? "" : "s"})
          </strong>
        </div>
        <div className="pass-meta-item">
          <span>Novac Reference</span>
          <strong className="mono">{order.novac_reference}</strong>
        </div>
      </div>

      {order.dispute_reason && (
        <div className="form-error" role="status">
          <strong>Dispute Recorded:</strong> {order.dispute_reason}
        </div>
      )}

      <div className="pass-actions">
        {canDispute && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            style={{ color: "var(--status-danger)", borderColor: "var(--status-danger-border)" }}
            onClick={() => {
              setDisputeOpen((prev) => !prev);
              setDisputeError("");
            }}
          >
            <Flag size={14} />
            {disputeOpen ? "Cancel Dispute" : "Report Issue / Freeze Escrow"}
          </button>
        )}

        {canRate && (
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => onOpenRate?.(order)}
          >
            <Star size={14} />
            Rate Supplier (1–5 ★)
          </button>
        )}

        {alreadyRated && (
          <span className="status-badge status-badge--success" style={{ fontSize: 12 }}>
            <CheckCircle2 size={13} aria-hidden="true" />
            Rating Submitted
          </span>
        )}
      </div>

      {disputeOpen && (
        <form className="pass-dispute-box" onSubmit={handleDisputeSubmit}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13 }}>
            <AlertTriangle size={15} color="var(--status-danger)" aria-hidden="true" />
            <span>Freeze Escrow &amp; Report Supplier Issue</span>
          </div>
          {disputeError && (
            <div className="form-error" role="alert">
              {disputeError}
            </div>
          )}
          <div className="form-field">
            <label className="form-label" htmlFor={`dispute-reason-${order.id}`}>
              Describe the issue (e.g., supplier no-show or damaged goods)
            </label>
            <textarea
              id={`dispute-reason-${order.id}`}
              rows={2}
              minLength={5}
              className="form-input"
              value={disputeReason}
              onChange={(e) => setDisputeReason(e.target.value)}
              placeholder="Supplier did not show up at SUB Car Park during pickup window"
              required
            />
          </div>
          <button type="submit" className="btn btn-accent btn-sm" disabled={disputeBusy}>
            {disputeBusy ? "Freezing Escrow..." : "Freeze Escrow & Submit Dispute"}
          </button>
        </form>
      )}
    </article>
  );
}
