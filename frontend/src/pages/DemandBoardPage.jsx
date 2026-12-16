import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, PlusCircle, Sparkles, Store, Users } from "lucide-react";
import { apiClient } from "../api/client";
import { CANONICAL_CATEGORIES, formatNaira } from "../api/formatters";
import { useAuth } from "../context/AuthContext";
import { RequestItemModal } from "../components/RequestItemModal";
import "./DemandBoardPage.css";

export function DemandBoardPage() {
  const { user, canBuy, isVerifiedSupplier } = useAuth();
  const navigate = useNavigate();

  const [demandPools, setDemandPools] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [openOnly, setOpenOnly] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const reqSeqRef = useRef(0);

  const loadDemandPools = useCallback(async () => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    setError("");
    const res = await apiClient.getDemandPools({
      category: selectedCategory,
      status: openOnly ? "OPEN" : "",
    });
    if (seq !== reqSeqRef.current) return;

    if (res.ok) {
      setDemandPools(res.data.items || []);
    } else {
      setDemandPools([]);
      setError(res.error?.message || "Could not load demand pools.");
    }
    setLoading(false);
  }, [selectedCategory, openOnly]);

  useEffect(() => {
    loadDemandPools();
    return () => {
      reqSeqRef.current += 1;
    };
  }, [loadDemandPools, user]);

  function handleClaimDemand(demandPool) {
    navigate(`/supplier?claim=${encodeURIComponent(demandPool.id)}`, {
      state: { claimDemand: demandPool },
    });
  }

  return (
    <div>
      <section className="card demand-hero" aria-label="Demand Board Header">
        <div>
          <span className="shell-kicker">
            <Sparkles size={13} aria-hidden="true" />
            AI-Clustered Student Demand
          </span>
          <h1 className="demand-hero-title">What OAU students want to buy next</h1>
          <p className="demand-hero-sub">
            Post what you need and our AI groups matching campus requests together. If a bulk pool
            already exists, you&apos;ll match instantly; otherwise verified suppliers can claim and
            launch it.
          </p>
        </div>

        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <button
            type="button"
            aria-pressed={!openOnly}
            className={`btn btn-sm ${!openOnly ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setOpenOnly((prev) => !prev)}
          >
            {openOnly ? "Showing: Open Only" : "Showing: Open & Converted"}
          </button>

          {canBuy ? (
            <button type="button" className="btn btn-accent" onClick={() => setModalOpen(true)}>
              <PlusCircle size={16} />
              Request an Item
            </button>
          ) : (
            <span className="form-hint">Student account required to request items.</span>
          )}
        </div>
      </section>

      <div className="market-toolbar">
        <div className="market-category-strip" role="group" aria-label="Demand categories">
          {CANONICAL_CATEGORIES.map((category) => {
            const active = selectedCategory === category;
            return (
              <button
                key={category}
                type="button"
                aria-pressed={active}
                className={`cat-pill ${active ? "is-active" : ""}`}
                onClick={() => setSelectedCategory(category)}
              >
                {category}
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
        <div className="demand-grid" aria-busy="true" aria-label="Loading demand pools">
          {[1, 2, 3].map((n) => (
            <div key={n} className="card" style={{ padding: 18, display: "grid", gap: 12 }}>
              <div className="skeleton" style={{ height: 18, width: "55%" }} />
              <div className="skeleton" style={{ height: 24, width: "85%" }} />
              <div className="skeleton" style={{ height: 56 }} />
              <div className="skeleton" style={{ height: 38 }} />
            </div>
          ))}
        </div>
      ) : demandPools.length === 0 ? (
        <div className="card market-empty">
          <h3>No open demand pools in this category</h3>
          <p className="form-hint">Be the first student to request a bulk deal here.</p>
          {canBuy && (
            <button type="button" className="btn btn-accent btn-sm" onClick={() => setModalOpen(true)}>
              <PlusCircle size={15} />
              Request an Item
            </button>
          )}
        </div>
      ) : (
        <div className="demand-grid">
          {demandPools.map((pool) => (
            <article key={pool.id} className="card demand-card">
              <div className="demand-card-top">
                <span className="demand-cat-badge">{pool.category}</span>
                <span
                  className={`demand-open-pill ${
                    pool.status === "CONVERTED_TO_SUPPLY" ? "is-converted" : ""
                  }`}
                >
                  {pool.status === "CONVERTED_TO_SUPPLY" ? "Converted to Pool" : "Open Demand"}
                </span>
              </div>

              <h3 style={{ fontSize: 18 }}>{pool.display_title}</h3>

              <div className="demand-stats-box">
                <div>
                  <span className="demand-stat-num">
                    <Users
                      size={14}
                      style={{ marginRight: 5, verticalAlign: "-1px", color: "var(--brand-primary)" }}
                      aria-hidden="true"
                    />
                    {pool.request_count}
                  </span>
                  <span className="form-hint">OAU students want this</span>
                </div>
                <div>
                  <span className="demand-stat-num">{formatNaira(pool.avg_target_price_kobo)}</span>
                  <span className="form-hint">Avg target budget</span>
                </div>
              </div>

              {Array.isArray(pool.sample_requests) && pool.sample_requests.length > 0 && (
                <ul className="demand-quotes" aria-label="Sample student requests">
                  {pool.sample_requests.slice(0, 2).map((quote, idx) => (
                    <li key={`${pool.id}-q-${idx}`} className="demand-quote-item">
                      &ldquo;{quote}&rdquo;
                    </li>
                  ))}
                </ul>
              )}

              {pool.converted_supply_pool_id ? (
                <Link
                  to={`/pools/${pool.converted_supply_pool_id}`}
                  className="btn btn-primary demand-card-cta"
                >
                  View Supply Pool
                  <ArrowRight size={15} />
                </Link>
              ) : isVerifiedSupplier ? (
                <button
                  type="button"
                  className="btn btn-primary demand-card-cta"
                  onClick={() => handleClaimDemand(pool)}
                >
                  <Store size={15} />
                  Claim &amp; Convert to Supply Pool
                </button>
              ) : (
                <div className="form-hint" style={{ marginTop: "auto", paddingTop: 6 }}>
                  Waiting for a verified OAU supplier to claim this cluster.
                </div>
              )}
            </article>
          ))}
        </div>
      )}

      <RequestItemModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSubmitted={() => {
          loadDemandPools();
        }}
      />
    </div>
  );
}
