import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ShieldCheck, Sparkles } from "lucide-react";
import { apiClient, USE_MOCKS } from "../api/client";
import { formatNaira } from "../api/formatters";
import { BRAND } from "../config/brand";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/StatusBadge";

/**
 * P1 App Shell Preview Page — verifies live mock data, Judge Sandbox role
 * switching, and backend-style allowed_actions reactivity across all 5 routes.
 * Replaced view-by-view in P2, P3, and P4.
 */
export function ShellPreviewPage({ viewName, routeLabel, milestoneHint }) {
  const { user, openAuthModal } = useAuth();
  const [pools, setPools] = useState([]);
  const [orders, setOrders] = useState([]);
  const [banksCount, setBanksCount] = useState(0);

  useEffect(() => {
    let active = true;
    async function loadSummary() {
      const [poolsRes, ordersRes, banksRes] = await Promise.all([
        apiClient.getSupplyPools(),
        user ? apiClient.getMyOrders() : Promise.resolve({ ok: true, data: { items: [] } }),
        apiClient.getBanks(),
      ]);
      if (!active) return;

      if (poolsRes.ok) {
        setPools(poolsRes.data.items || []);
      } else {
        setPools([]);
      }

      if (ordersRes.ok) {
        setOrders(ordersRes.data.items || []);
      } else {
        setOrders([]);
      }

      if (banksRes.ok) {
        setBanksCount(Array.isArray(banksRes.data) ? banksRes.data.length : 0);
      } else {
        setBanksCount(0);
      }
    }
    loadSummary();
    return () => {
      active = false;
    };
  }, [user]);

  return (
    <section>
      <div className="card shell-hero">
        <span className="shell-kicker">
          <Sparkles size={13} aria-hidden="true" />
          P1 App Shell · {routeLabel}
        </span>

        <h1>{viewName}</h1>
        <p style={{ color: "var(--ink-secondary)", maxWidth: "68ch" }}>
          {BRAND.tagline} Mode: <strong className="mono">{USE_MOCKS ? "VITE_USE_MOCKS=true" : "LIVE API"}</strong>.{" "}
          {milestoneHint}
        </p>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
          <button type="button" className="btn btn-primary" onClick={openAuthModal}>
            <ShieldCheck size={16} />
            Test OAU Email &amp; OTP Gate
          </button>
          <Link to="/" className="btn btn-secondary">
            Supply Pools ({pools.length})
          </Link>
          <Link to="/demand" className="btn btn-secondary">
            Demand Board
          </Link>
          <Link to="/orders" className="btn btn-secondary">
            My Passes ({orders.length})
          </Link>
          <Link to="/supplier" className="btn btn-secondary">
            Supplier Hub ({banksCount} NG banks)
          </Link>
        </div>
      </div>

      <div className="shell-grid">
        {pools.slice(0, 3).map((pool) => (
          <article key={pool.id} className="card shell-mini-card">
            <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
              <StatusBadge status={pool.status} type="pool" />
              <span
                className="mono"
                style={{
                  fontSize: 12,
                  color: "var(--brand-accent)",
                  fontWeight: 700,
                  whiteSpace: "nowrap",
                  flexShrink: 0,
                }}
              >
                Save {pool.savings_pct}%
              </span>
            </div>
            <h3 style={{ fontSize: 16 }}>{pool.title}</h3>
            <p style={{ fontSize: 13, color: "var(--ink-muted)" }}>
              Slot: <strong className="mono">{formatNaira(pool.slot_price_kobo)}</strong> · {pool.paid_slots}/
              {pool.max_slots} slots
            </p>
            <div className="form-hint mono" style={{ marginTop: 4 }}>
              can_join={String(pool.allowed_actions.can_join)} · can_mark_ready=
              {String(pool.allowed_actions.can_mark_ready)} · can_simulate_expiry=
              {String(pool.allowed_actions.can_simulate_expiry)}
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
