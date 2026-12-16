import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, BadgeCheck, MapPin, PlusCircle, Search, Sparkles, Star } from "lucide-react";
import { apiClient } from "../api/client";
import { CANONICAL_CATEGORIES } from "../api/formatters";
import { useAuth } from "../context/AuthContext";
import { PoolCard } from "../components/PoolCard";
import { RequestItemModal } from "../components/RequestItemModal";
import "./MarketplacePage.css";

export function MarketplacePage() {
  const { user, canBuy, isAdmin } = useAuth();
  const [pools, setPools] = useState([]);
  const [categoryCounts, setCategoryCounts] = useState({});
  const [topSuppliers, setTopSuppliers] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [searchQuery, setSearchQuery] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [requestModalOpen, setRequestModalOpen] = useState(false);

  useEffect(() => {
    let active = true;
    async function loadPools() {
      setLoading(true);
      setError("");
      const poolsRes = await apiClient.getSupplyPools({
        category: selectedCategory,
        search: searchQuery.trim(),
        status: openOnly ? "FUNDING" : "",
      });

      if (!active) return;

      if (poolsRes.ok) {
        const rawItems = poolsRes.data.items || [];
        const visibleItems = isAdmin
          ? rawItems
          : rawItems.filter((p) =>
              ["FUNDING", "ESCROWED_LOCKED", "READY_FOR_PICKUP", "SETTLED"].includes(p.status)
            );
        setPools(visibleItems);
        if (!isAdmin && selectedCategory === "All") {
          const visibleCounts = {};
          for (const pool of visibleItems) {
            visibleCounts[pool.category] = (visibleCounts[pool.category] || 0) + 1;
          }
          setCategoryCounts(visibleCounts);
        } else {
          setCategoryCounts(poolsRes.data.category_counts || {});
        }
      } else {
        setPools([]);
        setError(poolsRes.error?.message || "Could not load supply pools.");
      }
      setLoading(false);
    }

    const timer = setTimeout(loadPools, searchQuery ? 180 : 0);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [selectedCategory, searchQuery, openOnly, user, isAdmin]);

  useEffect(() => {
    let active = true;
    (async () => {
      const res = await apiClient.getTopSuppliers();
      if (!active) return;
      setTopSuppliers(res.ok ? res.data.items || [] : []);
    })();
    return () => {
      active = false;
    };
  }, [user]);

  const totalCount = Object.values(categoryCounts).reduce((acc, n) => acc + n, 0);

  return (
    <div>
      <section className="card market-hero" aria-label="Marketplace header">
        <div className="market-hero-top">
          <div>
            <span className="shell-kicker">
              <Sparkles size={13} aria-hidden="true" />
              OAU Campus Bulk Marketplace
            </span>
            <h1 className="market-hero-title" style={{ marginTop: 10 }}>
              Pool wholesale deals with Great Ife students.
            </h1>
            <p className="market-hero-sub">
              Save 20–35% on foodstuff, lab coats, gas, and exam-break shuttles. Every kobo stays
              locked in Novac escrow until you inspect your goods at pickup.
            </p>
          </div>

          <div className="market-hero-actions">
            {canBuy && (
              <button
                type="button"
                className="btn btn-accent"
                onClick={() => setRequestModalOpen(true)}
              >
                <PlusCircle size={16} />
                Request an Item
              </button>
            )}
            <Link to="/demand" className="btn btn-secondary">
              View Demand Board
            </Link>
          </div>
        </div>
      </section>

      <div className="market-toolbar">
        <div className="market-search-row">
          <div className="market-search-box">
            <Search size={16} className="market-search-icon" aria-hidden="true" />
            <input
              type="search"
              className="form-input market-search-input"
              aria-label="Search supply pools"
              placeholder="Search 50kg rice, lab coats, Lagos bus, SUB Car Park..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          <button
            type="button"
            aria-pressed={openOnly}
            className={`btn btn-sm ${openOnly ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setOpenOnly((prev) => !prev)}
          >
            {openOnly ? "Showing: Filling Slots Only" : "Filter: Open Slots Only"}
          </button>
        </div>

        <div className="market-category-strip" role="group" aria-label="Pool categories">
          {CANONICAL_CATEGORIES.map((category) => {
            const count = category === "All" ? totalCount : categoryCounts[category] || 0;
            const active = selectedCategory === category;
            return (
              <button
                key={category}
                type="button"
                aria-pressed={active}
                className={`cat-pill ${active ? "is-active" : ""}`}
                onClick={() => setSelectedCategory(category)}
              >
                <span>{category}</span>
                <span className="cat-pill-count">({count})</span>
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div className="form-error" role="alert" style={{ marginTop: 16 }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="pools-grid" aria-busy="true" aria-label="Loading supply pools">
          {[1, 2, 3].map((n) => (
            <div key={n} className="card" style={{ padding: 16, display: "grid", gap: 12 }}>
              <div className="skeleton" style={{ height: 150 }} />
              <div className="skeleton" style={{ height: 22, width: "75%" }} />
              <div className="skeleton" style={{ height: 18, width: "50%" }} />
              <div className="skeleton" style={{ height: 38 }} />
            </div>
          ))}
        </div>
      ) : pools.length === 0 ? (
        <div className="card market-empty">
          <h3>No matching supply pools yet</h3>
          <p className="form-hint">
            Try clearing your search filter or post an AI-sorted request so verified campus
            suppliers can open a pool for it.
          </p>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", justifyContent: "center" }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setSelectedCategory("All");
                setSearchQuery("");
                setOpenOnly(false);
              }}
            >
              Reset Filters
            </button>
            {canBuy && (
              <button
                type="button"
                className="btn btn-accent btn-sm"
                onClick={() => setRequestModalOpen(true)}
              >
                <PlusCircle size={15} />
                Request This Item
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="pools-grid">
          {pools.map((pool) => (
            <PoolCard key={pool.id} pool={pool} />
          ))}
        </div>
      )}

      {topSuppliers.length > 0 && (
        <section className="suppliers-section" aria-label="Top Verified Campus Suppliers">
          <div className="section-heading-row">
            <h2>Top Verified Campus Suppliers</h2>
            <span className="form-hint">Bank-verified via Novac NIBSS · Student-rated</span>
          </div>

          <div className="suppliers-strip">
            {topSuppliers.map((sup) => (
              <article key={sup.id} className="card supplier-mini-card">
                <div className="supplier-mini-head">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <BadgeCheck
                        size={16}
                        color="var(--brand-primary)"
                        style={{ flexShrink: 0 }}
                        aria-hidden="true"
                      />
                      <h3 style={{ fontSize: 15.5 }}>{sup.business_name}</h3>
                    </div>
                    <div
                      className="form-hint"
                      style={{ display: "flex", alignItems: "center", gap: 5, marginTop: 4 }}
                    >
                      <MapPin size={12} aria-hidden="true" />
                      <span>{sup.campus_landmark}</span>
                    </div>
                  </div>
                  {sup.supplier_type && (
                    <span className="supplier-type-tag">
                      {sup.supplier_type === "STUDENT_VENDOR" ? "Student Vendor" : "Campus Vendor"}
                    </span>
                  )}
                </div>

                <div className="supplier-metrics-row">
                  <div>
                    <span className="supplier-metric-val">
                      <Star
                        size={12}
                        fill="var(--brand-gold)"
                        color="var(--brand-gold)"
                        style={{ marginRight: 3, verticalAlign: "-1px" }}
                        aria-hidden="true"
                      />
                      {Number(sup.avg_rating || 0).toFixed(1)}
                    </span>
                    <span className="form-hint">{sup.reviews_count} reviews</span>
                  </div>
                  <div>
                    <span className="supplier-metric-val">{sup.total_units_sold}</span>
                    <span className="form-hint">units sold</span>
                  </div>
                  <div>
                    <span className="supplier-metric-val">{sup.unique_students_served}</span>
                    <span className="form-hint">students</span>
                  </div>
                </div>

                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                    fontSize: 12,
                  }}
                >
                  <span style={{ color: "var(--brand-primary)", fontWeight: 700 }}>
                    {sup.fulfillment_rate_pct}% fulfillment
                  </span>
                  {sup.strikes_count >= 1 && (
                    <span className="pool-strike-warn">
                      <AlertTriangle size={11} aria-hidden="true" />
                      {sup.strikes_count} Strike{sup.strikes_count === 1 ? "" : "s"}
                    </span>
                  )}
                </div>

                {Array.isArray(sup.top_items_sold) && sup.top_items_sold.length > 0 && (
                  <div className="supplier-top-items">
                    {sup.top_items_sold.slice(0, 3).map((item) => (
                      <span key={item.item} className="supplier-item-chip">
                        {item.item} ({item.units_sold})
                      </span>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      <RequestItemModal
        open={requestModalOpen}
        onClose={() => setRequestModalOpen(false)}
      />
    </div>
  );
}
