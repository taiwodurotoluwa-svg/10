import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  BadgeCheck,
  Bus,
  Clock,
  FlaskConical,
  Home,
  MapPin,
  Package,
  ShoppingBasket,
  Star,
} from "lucide-react";
import { formatNaira } from "../api/formatters";
import { StatusBadge } from "./StatusBadge";
import "./PoolCard.css";

const CATEGORY_ICONS = {
  "Foodstuffs & Groceries": ShoppingBasket,
  "Academics & Lab Gear": FlaskConical,
  "Hostel & Utilities": Home,
  "Exam-Break Transport": Bus,
  Essentials: Package,
};

export function PoolCard({ pool }) {
  const [failedImgUrl, setFailedImgUrl] = useState(null);
  const imgFailed = Boolean(pool.image_url) && failedImgUrl === pool.image_url;

  const FallbackIcon = CATEGORY_ICONS[pool.category] || Package;
  const maxSlots = Math.max(1, Number(pool.max_slots) || 1);
  const paidSlots = Math.max(0, Number(pool.paid_slots) || 0);
  const progressPct = Math.min(100, Math.round((paidSlots / maxSlots) * 100));
  const slotsLeft = Math.max(0, maxSlots - paidSlots);

  const fillClass =
    pool.status === "DISPUTED" ||
    pool.status === "EXPIRED_REFUNDED" ||
    pool.status === "DEFAULTED_REFUNDED"
      ? "is-danger"
      : pool.status === "ESCROWED_LOCKED" || pool.status === "READY_FOR_PICKUP"
        ? "is-locked"
        : "";

  const supplier = pool.supplier || {};
  const canJoin = Boolean(pool.allowed_actions?.can_join);

  return (
    <article className="card pool-card">
      <div className="pool-card-media">
        {pool.image_url && !imgFailed ? (
          <img
            src={pool.image_url}
            alt={pool.title}
            className="pool-card-img"
            loading="lazy"
            onError={() => setFailedImgUrl(pool.image_url)}
          />
        ) : (
          <div className="pool-card-fallback">
            <FallbackIcon size={32} aria-hidden="true" />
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

      <div className="pool-card-body">
        <div>
          <div className="pool-card-category">{pool.category}</div>
          <h3 className="pool-card-title">{pool.title}</h3>
        </div>

        <div className="pool-price-row">
          <span className="pool-slot-price">{formatNaira(pool.slot_price_kobo)}</span>
          <span className="pool-slot-unit">/ slot</span>
          {pool.solo_price_kobo > pool.slot_price_kobo && (
            <del className="pool-solo-price">
              <span className="sr-only">Solo price </span>
              {formatNaira(pool.solo_price_kobo)}
            </del>
          )}
        </div>

        <div className="pool-progress-wrap">
          <div className="pool-progress-meta">
            <span>
              <strong className="mono">{paidSlots}</strong> / {maxSlots} slots filled
            </span>
            <span className="mono" style={{ fontWeight: 600 }}>
              {slotsLeft > 0 ? `${slotsLeft} left` : "Full"}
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

        <div className="pool-meta-list">
          <div className="pool-meta-item" title={pool.pickup_location}>
            <MapPin size={14} aria-hidden="true" style={{ flexShrink: 0, color: "var(--brand-primary)" }} />
            <span>{pool.pickup_location}</span>
          </div>
          <div className="pool-meta-item" title={pool.pickup_window}>
            <Clock size={14} aria-hidden="true" style={{ flexShrink: 0, color: "var(--ink-muted)" }} />
            <span>{pool.pickup_window}</span>
          </div>
        </div>

        <div className="pool-supplier-row">
          <span className="pool-supplier-name">
            <BadgeCheck
              size={15}
              color="var(--brand-primary)"
              style={{ flexShrink: 0 }}
              aria-hidden="true"
            />
            <span>{supplier.business_name}</span>
          </span>

          <div className="pool-supplier-stats">
            {supplier.strikes_count >= 1 && (
              <span className="pool-strike-warn">
                <AlertTriangle size={11} aria-hidden="true" />
                {supplier.strikes_count} Strike{supplier.strikes_count === 1 ? "" : "s"}
              </span>
            )}
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
              <Star size={12} fill="var(--brand-gold)" color="var(--brand-gold)" aria-hidden="true" />
              <strong>{Number(supplier.avg_rating || 0).toFixed(1)}</strong>
            </span>
            <span>· {supplier.fulfillment_rate_pct ?? 100}% fulfilled</span>
          </div>
        </div>

        <Link
          to={`/pools/${pool.id}`}
          className={`btn pool-card-cta ${canJoin ? "btn-primary" : "btn-secondary"}`}
        >
          {canJoin
            ? pool.savings_pct > 0
              ? `Join & Save ${pool.savings_pct}%`
              : "Join Pool"
            : "View Pool & Escrow"}
        </Link>
      </div>
    </article>
  );
}
