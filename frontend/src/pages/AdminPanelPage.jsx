import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  RotateCcw,
  Unlock,
} from "lucide-react";
import { apiClient } from "../api/client";
import { formatDateTime, formatNaira } from "../api/formatters";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/StatusBadge";
import "./OpsHub.css";

export function AdminPanelPage() {
  const { user } = useAuth();
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [busyIds, setBusyIds] = useState({});
  const [confirmState, setConfirmState] = useState(null);
  const [confirmNote, setConfirmNote] = useState("");
  const reqSeqRef = useRef(0);

  const loadOverview = useCallback(async ({ silent = false } = {}) => {
    const seq = ++reqSeqRef.current;
    if (!silent) setLoading(true);
    setError("");
    const res = await apiClient.getAdminOverview();
    if (seq !== reqSeqRef.current) return;

    if (res.ok) {
      setOverview(res.data);
    } else {
      if (!silent) setOverview(null);
      setError(res.error?.message || "Could not load Admin overview.");
    }
    if (!silent) setLoading(false);
  }, []);

  useEffect(() => {
    loadOverview();
    return () => {
      reqSeqRef.current += 1;
    };
  }, [loadOverview, user?.id]);

  async function runAction(id, fn, successMsg) {
    if (busyIds[id]) return;
    setError("");
    setToast("");
    setBusyIds((prev) => ({ ...prev, [id]: true }));
    try {
      const res = await fn();
      if (!res.ok) {
        setError(res.error?.message || "Admin action failed.");
        return;
      }
      setConfirmState(null);
      setConfirmNote("");
      setToast(typeof successMsg === "function" ? successMsg(res.data) : successMsg);
      loadOverview({ silent: true });
    } finally {
      setBusyIds((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
    }
  }

  const pendingSuppliers = overview?.pending_suppliers || [];
  const activePools = overview?.active_pools || [];
  const disputedPools = overview?.disputed_pools || [];
  const ledgerEvents = overview?.recent_ledger_events || [];

  return (
    <div>
      <header className="ops-hero" aria-label="Admin Moderation Header">
        <div>
          <h1 style={{ fontSize: "clamp(22px, 2.6vw, 28px)" }}>Admin Panel</h1>
          <p className="form-hint" style={{ marginTop: 5, maxWidth: "58ch", fontSize: 14.5 }}>
            Review supplier applications, process expired pools, and resolve pickup disputes.
          </p>
        </div>
      </header>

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
          <div className="skeleton" style={{ height: 140 }} />
        </div>
      ) : (
        <>
          <section className="card ops-section" aria-label="Pending Supplier Approvals">
            <h2 style={{ fontSize: 19 }}>Pending Supplier Approvals ({pendingSuppliers.length})</h2>
            {pendingSuppliers.length === 0 ? (
              <p className="form-hint" style={{ marginTop: 10 }}>
                No pending supplier applications right now.
              </p>
            ) : (
              <div className="ops-cards-stack">
                {pendingSuppliers.map((sup) => {
                  const isBusy = Boolean(busyIds[sup.id]);
                  const confirmingBan =
                    confirmState?.type === "BAN" && confirmState?.id === sup.id;

                  return (
                    <article key={sup.id} className="ops-item-card">
                      <div className="ops-item-head">
                        <div>
                          <strong style={{ fontSize: 16 }}>{sup.business_name}</strong>
                          <div className="form-hint" style={{ marginTop: 3 }}>
                            {sup.supplier_type} · Landmark: {sup.campus_landmark} · WhatsApp:{" "}
                            <span className="mono">{sup.whatsapp_phone}</span>
                          </div>
                          <div className="ops-bank-verified" style={{ marginTop: 8 }}>
                            <CheckCircle2 size={14} style={{ flexShrink: 0 }} aria-hidden="true" />
                            <span>
                              NIBSS Verified: {sup.verified_account_name} ({sup.bank_name} ·{" "}
                              {sup.account_number})
                            </span>
                          </div>
                          {sup.name_match && (
                            <div
                              className="form-hint"
                              style={{
                                marginTop: 6,
                                fontWeight: 600,
                                color:
                                  sup.name_match.status === "EXACT"
                                    ? "var(--brand-primary)"
                                    : sup.name_match.status === "PARTIAL"
                                    ? "var(--status-warning, #b45309)"
                                    : "var(--status-danger)",
                              }}
                            >
                              {sup.name_match.status === "EXACT"
                                ? `Name Match: EXACT (${sup.name_match.score_pct}%) with account holder ${sup.owner_full_name || ""}`
                                : sup.name_match.status === "PARTIAL"
                                ? `Name Match: PARTIAL (${sup.name_match.score_pct}%) — account: ${sup.owner_full_name || "Unknown"}`
                                : `Name Match: MISMATCH — account: ${sup.owner_full_name || "Unknown"} vs NIBSS`}
                              {sup.owner_auth_provider === "GOOGLE" ? " · Verified via OAU Google SSO" : ""}
                            </div>
                          )}
                        </div>

                        <div className="ops-controls-row">
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={isBusy}
                            onClick={() =>
                              runAction(
                                sup.id,
                                () => apiClient.approveSupplier(sup.id),
                                `Approved ${sup.business_name} as Verified Supplier.`
                              )
                            }
                          >
                            <CheckCircle2 size={14} />
                            Approve
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            style={{
                              color: "var(--status-danger)",
                              borderColor: "var(--status-danger-border)",
                            }}
                            disabled={isBusy}
                            onClick={() => {
                              setConfirmState(
                                confirmingBan ? null : { type: "BAN", id: sup.id }
                              );
                              setConfirmNote("Failed NIBSS / campus compliance check");
                            }}
                          >
                            <Ban size={14} />
                            {confirmingBan ? "Cancel Ban" : "Ban & Blacklist"}
                          </button>
                        </div>
                      </div>

                      {confirmingBan && (
                        <form
                          className="ops-confirm-box"
                          onSubmit={(e) => {
                            e.preventDefault();
                            runAction(
                              sup.id,
                              () => apiClient.banSupplier(sup.id, confirmNote),
                              `Banned and blacklisted ${sup.business_name}.`
                            );
                          }}
                        >
                          <label className="form-label" htmlFor={`ban-reason-${sup.id}`}>
                            Confirm Ban &amp; Blacklist Reason (blocks bank, phone, email, matric)
                          </label>
                          <input
                            id={`ban-reason-${sup.id}`}
                            className="form-input"
                            value={confirmNote}
                            onChange={(e) => setConfirmNote(e.target.value)}
                            required
                          />
                          <button type="submit" className="btn btn-accent btn-sm" disabled={isBusy}>
                            Confirm Ban &amp; Blacklist
                          </button>
                        </form>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section className="card ops-section" aria-label="Disputed Pools">
            <h2 style={{ fontSize: 19 }}>Disputed Pools ({disputedPools.length})</h2>
            {disputedPools.length === 0 ? (
              <p className="form-hint" style={{ marginTop: 10 }}>
                No frozen disputed pools.
              </p>
            ) : (
              <div className="ops-cards-stack">
                {disputedPools.map((pool) => {
                  const isBusy = Boolean(busyIds[pool.id]);
                  const confirmingStrike =
                    confirmState?.type === "STRIKE" && confirmState?.id === pool.id;

                  return (
                    <article key={pool.id} className="ops-item-card">
                      <div className="ops-item-head">
                        <div>
                          <Link to={`/pools/${pool.id}`} style={{ fontWeight: 800, fontSize: 16 }}>
                            {pool.title}
                          </Link>
                          <div className="form-hint" style={{ marginTop: 3 }}>
                            Supplier: <strong>{pool.supplier?.business_name}</strong> (
                            {pool.supplier?.strikes_count ?? 0} strike
                            {pool.supplier?.strikes_count === 1 ? "" : "s"}) · Paid {pool.paid_slots} ·
                            Disputed {pool.disputed_slots}
                          </div>
                        </div>
                        <StatusBadge status={pool.status} type="pool" />
                      </div>

                      <div className="ops-controls-row">
                        <button
                          type="button"
                          className="btn btn-accent btn-sm"
                          disabled={isBusy}
                          onClick={() => {
                            setConfirmState(
                              confirmingStrike ? null : { type: "STRIKE", id: pool.id }
                            );
                            setConfirmNote("Admin confirmed supplier default during pickup window");
                          }}
                        >
                          <AlertTriangle size={14} />
                          {confirmingStrike ? "Cancel Refund" : "Refund Buyers & Strike Supplier"}
                        </button>

                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={isBusy}
                          onClick={() =>
                            runAction(
                              pool.id,
                              () =>
                                apiClient.resolvePoolDispute(pool.id, {
                                  resolution: "RELEASE_TO_SUPPLIER",
                                  note: "Admin verified goods were delivered satisfactorily",
                                }),
                              "Dispute resolved in supplier favor — Novac payout triggered."
                            )
                          }
                        >
                          <CheckCircle2 size={14} />
                          Resolve &amp; Release Payout
                        </button>
                      </div>

                      {confirmingStrike && (
                        <form
                          className="ops-confirm-box"
                          onSubmit={(e) => {
                            e.preventDefault();
                            runAction(
                              pool.id,
                              () =>
                                apiClient.resolvePoolDispute(pool.id, {
                                  resolution: "REFUND_AND_STRIKE",
                                  note: confirmNote,
                                }),
                              (d) =>
                                `Refunded buyers & issued strike (Supplier strikes: ${d.supplier_strikes_count}).`
                            );
                          }}
                        >
                          <label className="form-label" htmlFor={`strike-note-${pool.id}`}>
                            Resolution Note (refunds buyers via Novac and adds 1 supplier strike)
                          </label>
                          <input
                            id={`strike-note-${pool.id}`}
                            className="form-input"
                            value={confirmNote}
                            onChange={(e) => setConfirmNote(e.target.value)}
                            required
                          />
                          <button type="submit" className="btn btn-accent btn-sm" disabled={isBusy}>
                            Confirm Refund &amp; Strike
                          </button>
                        </form>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section className="card ops-section" aria-label="Active Pool Escrow Controls">
            <h2 style={{ fontSize: 19 }}>
              Active Pools &amp; Escrow Controls ({activePools.length})
            </h2>
            {activePools.length === 0 ? (
              <p className="form-hint" style={{ marginTop: 10 }}>
                No active pools right now.
              </p>
            ) : (
              <div className="ops-cards-stack">
                {activePools.map((pool) => {
                  const isBusy = Boolean(busyIds[pool.id]);
                  const isPickupLocked = pool.failed_pickup_attempts >= 10;

                  return (
                    <article key={pool.id} className="ops-item-card">
                      <div className="ops-item-head">
                        <div>
                          <Link to={`/pools/${pool.id}`} style={{ fontWeight: 800, fontSize: 16 }}>
                            {pool.title}
                          </Link>
                          <div className="form-hint mono" style={{ marginTop: 3 }}>
                            {formatNaira(pool.slot_price_kobo)} · Paid {pool.paid_slots}/
                            {pool.max_slots} · Confirmed {pool.confirmed_slots}/{pool.paid_slots}
                          </div>
                        </div>
                        <StatusBadge status={pool.status} type="pool" />
                      </div>

                      <div className="ops-controls-row">
                        {pool.allowed_actions?.can_simulate_expiry && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={isBusy}
                            onClick={() =>
                              runAction(
                                pool.id,
                                () => apiClient.processPoolExpiry(pool.id),
                                (d) =>
                                  `Expired pool & triggered Novac auto-refund (${d.refunded_count} refunded).`
                              )
                            }
                          >
                            <RotateCcw size={14} />
                            Process Expired Pool → Refund Buyers
                          </button>
                        )}

                        {pool.allowed_actions?.can_trigger_payout && (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={isBusy}
                            onClick={() =>
                              runAction(
                                pool.id,
                                () => apiClient.releasePoolPayout(pool.id),
                                (d) => `Released Novac payout (${d.payout_reference}).`
                              )
                            }
                          >
                            <CheckCircle2 size={14} />
                            Release Novac Payout
                          </button>
                        )}

                        {isPickupLocked && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={isBusy}
                            onClick={() =>
                              runAction(
                                pool.id,
                                () => apiClient.resetPickupLock(pool.id),
                                "Reset 10-attempt pickup code lock."
                              )
                            }
                          >
                            <Unlock size={14} />
                            Reset Pickup Lock
                          </button>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section className="card ops-section" aria-label="Recent Escrow Ledger Audit">
            <h2 style={{ fontSize: 19 }}>Recent Escrow Ledger Events</h2>
            {ledgerEvents.length === 0 ? (
              <p className="form-hint" style={{ marginTop: 10 }}>
                No escrow ledger events recorded yet.
              </p>
            ) : (
              <ul className="ledger-list" style={{ marginTop: 12 }}>
                {ledgerEvents.map((evt) => (
                  <li key={evt.id} className="ledger-item">
                    <div>
                      <strong className="mono" style={{ fontSize: 12 }}>
                        {evt.event_type}
                      </strong>
                      <div className="form-hint mono">
                        {evt.external_ref} · Pool {evt.supply_pool_id}
                      </div>
                    </div>
                    <div style={{ textAlign: "right" }}>
                      <strong className="mono">{formatNaira(evt.amount_kobo)}</strong>
                      <div className="form-hint">{formatDateTime(evt.created_at)}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
