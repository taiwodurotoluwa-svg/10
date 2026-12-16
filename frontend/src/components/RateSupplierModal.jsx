import { useEffect, useRef, useState } from "react";
import { Star, X } from "lucide-react";
import { apiClient } from "../api/client";
import "./RateSupplierModal.css";

function RateSupplierModalContent({ order, onClose, onRated }) {
  const closeBtnRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const [stars, setStars] = useState(5);
  const [comment, setComment] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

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
    setLoading(true);
    try {
      const res = await apiClient.rateOrderSupplier(order.id, { stars, comment });
      if (!res.ok) {
        setError(res.error?.message || "Could not submit rating.");
        return;
      }
      onRated?.(res.data);
      onClose();
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="rate-modal-title"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-panel">
        <div className="rate-modal-header">
          <div>
            <h2 id="rate-modal-title" style={{ fontSize: 20, fontWeight: 800 }}>
              Rate {order.supplier_name}
            </h2>
            <p className="form-hint" style={{ marginTop: 4 }}>
              Verified buyer review for <strong>{order.pool_title}</strong>
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Close rating modal"
          >
            <X size={18} />
          </button>
        </div>

        {error && (
          <div className="form-error" role="alert" style={{ marginBottom: 12 }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="form-field">
            <span className="form-label">Star Rating</span>
            <div className="rate-stars-row" role="group" aria-label="Choose 1 to 5 stars">
              {[1, 2, 3, 4, 5].map((n) => (
                <button
                  key={n}
                  type="button"
                  aria-label={`${n} star${n === 1 ? "" : "s"}`}
                  aria-pressed={stars === n}
                  className={`rate-star-btn ${stars === n ? "is-active" : ""}`}
                  onClick={() => setStars(n)}
                >
                  <Star
                    size={15}
                    fill={n <= stars ? "var(--brand-gold)" : "none"}
                    color="var(--brand-gold)"
                    aria-hidden="true"
                  />
                  <span className="mono">{n}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="rate-comment">
              Review Comment (optional)
            </label>
            <textarea
              id="rate-comment"
              rows={3}
              className="form-input"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Exact measure, clean packaging, and smooth pickup at SUB!"
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={loading}>
            <Star size={15} />
            {loading ? "Submitting Review..." : `Submit ${stars}-Star Rating`}
          </button>
        </form>
      </div>
    </div>
  );
}

export function RateSupplierModal({ order, onClose, onRated }) {
  if (!order) return null;
  return <RateSupplierModalContent order={order} onClose={onClose} onRated={onRated} />;
}
