import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { QrCode, ShoppingBag } from "lucide-react";
import { apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { PickupPassCard } from "../components/PickupPassCard";
import { RateSupplierModal } from "../components/RateSupplierModal";
import "./MyOrdersPage.css";

const ORDER_TABS = [
  { key: "ALL", label: "All Orders" },
  { key: "ACTIVE", label: "Active Passes" },
  { key: "DONE", label: "Confirmed & Settled" },
  { key: "ISSUES", label: "Disputed / Refunded" },
];

export function MyOrdersPage() {
  const { user, canBuy } = useAuth();
  const [orders, setOrders] = useState([]);
  const [activeTab, setActiveTab] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ratingTarget, setRatingTarget] = useState(null);
  const [toast, setToast] = useState("");
  const reqSeqRef = useRef(0);

  const loadOrders = useCallback(async () => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    setError("");
    const res = await apiClient.getMyOrders();
    if (seq !== reqSeqRef.current) return;

    if (res.ok) {
      setOrders(res.data.items || []);
    } else {
      setOrders([]);
      setError(res.error?.message || "Could not load your orders.");
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    loadOrders();
    return () => {
      reqSeqRef.current += 1;
    };
  }, [loadOrders, user]);

  const filteredOrders = orders.filter((order) => {
    if (activeTab === "ACTIVE") {
      return order.status === "PAID_IN_ESCROW" || order.status === "PENDING_PAYMENT";
    }
    if (activeTab === "DONE") {
      return order.status === "CONFIRMED_RECEIVED";
    }
    if (activeTab === "ISSUES") {
      return (
        order.status === "DISPUTED" ||
        order.status === "REFUND_PENDING" ||
        order.status === "OVERBOOKED_REFUND_PENDING" ||
        order.status === "REFUNDED"
      );
    }
    return true;
  });

  return (
    <div>
      <section className="card orders-hero" aria-label="My Orders and Pickup Passes">
        <div>
          <span className="shell-kicker">
            <QrCode size={13} aria-hidden="true" />
            Buyer Pickup Passes
          </span>
          <h1 style={{ marginTop: 10, fontSize: "clamp(23px, 2.8vw, 30px)" }}>
            My Orders &amp; Pickup Passes
          </h1>
          <p className="form-hint" style={{ marginTop: 6, maxWidth: "62ch", fontSize: 14.5 }}>
            Show your QR pass or 6-character code at the campus pickup hub only after inspecting your
            goods. Verified pickups unlock 1–5★ supplier ratings.
          </p>
        </div>

        <Link to="/" className="btn btn-secondary">
          <ShoppingBag size={15} />
          Browse Supply Pools
        </Link>
      </section>

      {toast && (
        <div className="toast-banner" role="status">
          {toast}
        </div>
      )}

      <div className="market-toolbar">
        <div className="market-category-strip" role="group" aria-label="Filter orders by status">
          {ORDER_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              aria-pressed={activeTab === tab.key}
              className={`cat-pill ${activeTab === tab.key ? "is-active" : ""}`}
              onClick={() => setActiveTab(tab.key)}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="form-error" role="alert" style={{ marginTop: 16 }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="orders-grid" aria-busy="true" aria-label="Loading orders">
          {[1, 2].map((n) => (
            <div key={n} className="card" style={{ padding: 20, display: "grid", gap: 12 }}>
              <div className="skeleton" style={{ height: 22, width: "65%" }} />
              <div className="skeleton" style={{ height: 120 }} />
              <div className="skeleton" style={{ height: 50 }} />
            </div>
          ))}
        </div>
      ) : filteredOrders.length === 0 ? (
        <div className="card market-empty">
          <h3>
            {!canBuy
              ? "No buyer orders for this role"
              : orders.length === 0
                ? "You haven't joined any supply pools yet"
                : "No orders in this filter"}
          </h3>
          <p className="form-hint">
            {!canBuy
              ? "Sign in with a student account to view buyer orders and pickup passes."
              : "Join an open bulk pool on the Supply Marketplace to receive your escrowed Pickup Pass."}
          </p>
          <Link to="/" className="btn btn-primary btn-sm">
            Explore Open Supply Pools
          </Link>
        </div>
      ) : (
        <div className="orders-grid">
          {filteredOrders.map((order) => (
            <PickupPassCard
              key={order.id}
              order={order}
              onOrderUpdated={() => {
                setToast("Dispute recorded — pool payout is now frozen in Novac escrow.");
                loadOrders();
              }}
              onOpenRate={(ord) => setRatingTarget(ord)}
            />
          ))}
        </div>
      )}

      <RateSupplierModal
        order={ratingTarget}
        onClose={() => setRatingTarget(null)}
        onRated={(res) => {
          setToast(
            `Thanks! Submitted ${res.stars}★ rating (Supplier avg: ${res.supplier_avg_rating}★).`
          );
          loadOrders();
        }}
      />
    </div>
  );
}
