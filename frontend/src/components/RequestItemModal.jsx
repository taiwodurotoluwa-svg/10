import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { ArrowRight, Flame, Sparkles, X } from "lucide-react";
import { apiClient } from "../api/client";
import { formatNaira } from "../api/formatters";
import "./RequestItemModal.css";

function RequestItemModalContent({ onClose, onSubmitted }) {
  const closeBtnRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const location = useLocation();

  const [rawItemText, setRawItemText] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [targetPriceNaira, setTargetPriceNaira] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  useEffect(() => {
    const previouslyFocused = document.activeElement;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtnRef.current?.focus();

    function onKeyDown(e) {
      if (e.key === "Escape") onCloseRef.current();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
      if (previouslyFocused instanceof HTMLElement) {
        previouslyFocused.focus();
      }
    };
  }, []);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setResult(null);

    const parsedNaira = Number(String(targetPriceNaira).replace(/,/g, "").trim());
    if (!Number.isFinite(parsedNaira) || parsedNaira < 100) {
      setError("Enter a valid target budget in Naira (minimum ₦100).");
      return;
    }

    setLoading(true);
    try {
      const res = await apiClient.submitDemandRequest({
        raw_item_text: rawItemText,
        quantity: Number(quantity) || 1,
        target_price_kobo: Math.round(parsedNaira * 100),
      });
      if (!res.ok) {
        setError(res.error?.message || "Could not submit your item request.");
        return;
      }
      setResult(res.data);
      onSubmitted?.(res.data);
    } finally {
      setLoading(false);
    }
  }

  const matchedPools = result?.matched_supply_pools || [];
  const hasMatch = matchedPools.length > 0;

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="req-modal-title"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-panel">
        <div className="req-modal-header">
          <div>
            <h2 id="req-modal-title" className="req-modal-title">
              Request a Campus Bulk Item
            </h2>
            <p className="req-modal-sub">
              Our AI Auto-Sorter clusters student demand and checks for open supply pools instantly.
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Close request modal"
          >
            <X size={18} />
          </button>
        </div>

        <div className="req-presets" aria-label="Sample OAU requests">
          <button
            type="button"
            className="req-preset-chip"
            onClick={() => {
              setRawItemText("I want 10kg Mama Gold rice around 13k");
              setQuantity("1");
              setTargetPriceNaira("13000");
              setResult(null);
              setError("");
            }}
          >
            Try match: 10kg Mama Gold rice (₦13k)
          </button>
          <button
            type="button"
            className="req-preset-chip"
            onClick={() => {
              setRawItemText("Need 12.5kg cooking gas bulk refill near campus gate");
              setQuantity("1");
              setTargetPriceNaira("13500");
              setResult(null);
              setError("");
            }}
          >
            Try cluster: 12.5kg Cooking Gas (₦13.5k)
          </button>
        </div>

        {error && (
          <div className="form-error" role="alert" style={{ marginBottom: 12 }}>
            {error}
          </div>
        )}

        <form className="req-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label className="form-label" htmlFor="req-item-text">
              What do you want to buy in bulk?
            </label>
            <input
              id="req-item-text"
              className="form-input"
              value={rawItemText}
              onChange={(e) => setRawItemText(e.target.value)}
              placeholder="e.g., 10kg Mama Gold rice or carton of Indomie"
              required
            />
          </div>

          <div className="req-row-2">
            <div className="form-field">
              <label className="form-label" htmlFor="req-qty">
                Quantity (slots)
              </label>
              <input
                id="req-qty"
                type="number"
                min={1}
                max={20}
                inputMode="numeric"
                className="form-input mono"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                required
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="req-budget">
                Target Budget (₦ per slot)
              </label>
              <input
                id="req-budget"
                type="number"
                min={100}
                step={1}
                inputMode="numeric"
                className="form-input mono"
                value={targetPriceNaira}
                onChange={(e) => setTargetPriceNaira(e.target.value)}
                placeholder="13000"
                required
              />
            </div>
          </div>

          <button type="submit" className="btn btn-primary" disabled={loading}>
            <Sparkles size={16} />
            {loading ? "AI Sorting & Matching..." : "Sort & Post Request"}
          </button>
        </form>

        {result && (
          <div className={`ai-result-banner ${hasMatch ? "is-match" : ""}`} role="status">
            <div className="ai-result-tags">
              <span className="ai-cat-tag">{result.category}</span>
              <span className="ai-source-tag">
                {result.ai_source === "GEMINI" ? "AI: GEMINI" : "AI: FALLBACK"}
              </span>
            </div>

            {hasMatch ? (
              <>
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 800 }}>
                  <Flame size={17} color="var(--brand-accent)" aria-hidden="true" />
                  <span>Already available in an active Supply Pool — Join Now!</span>
                </div>
                {matchedPools.map((m) => (
                  <div key={m.id} className="ai-match-card">
                    <div>
                      <strong style={{ fontSize: 14 }}>{m.title}</strong>
                      <div className="form-hint mono">
                        {formatNaira(m.slot_price_kobo)} / slot · Save {m.savings_pct}%
                      </div>
                    </div>
                    <Link to={`/pools/${m.id}`} className="btn btn-accent btn-sm" onClick={onClose}>
                      Join Pool
                      <ArrowRight size={14} />
                    </Link>
                  </div>
                ))}
              </>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div>
                  <strong style={{ display: "block", fontSize: 14.5 }}>
                    Added to Demand Pool: {result.demand_pool?.display_title}
                  </strong>
                  <span className="form-hint" style={{ color: "var(--ink-secondary)" }}>
                    {result.demand_pool?.request_count} OAU student
                    {result.demand_pool?.request_count === 1 ? "" : "s"} now want this · Verified
                    suppliers can claim &amp; launch it.
                  </span>
                </div>
                {location.pathname !== "/demand" && (
                  <Link
                    to="/demand"
                    className="btn btn-secondary btn-sm"
                    style={{ width: "fit-content" }}
                    onClick={onClose}
                  >
                    View on Demand Board
                    <ArrowRight size={14} />
                  </Link>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function RequestItemModal({ open, onClose, onSubmitted }) {
  if (!open) return null;
  return <RequestItemModalContent onClose={onClose} onSubmitted={onSubmitted} />;
}
