import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  CircleDot,
  Clock,
  Lock,
  PackageCheck,
  RotateCcw,
} from "lucide-react";
import { ORDER_STATUS_META, POOL_STATUS_META } from "../api/formatters";

const ICONS = {
  "circle-dot": CircleDot,
  lock: Lock,
  "package-check": PackageCheck,
  "check-circle": CheckCircle2,
  "alert-triangle": AlertTriangle,
  "rotate-ccw": RotateCcw,
  ban: Ban,
  clock: Clock,
};

export function StatusBadge({ status, type = "pool" }) {
  const table = type === "order" ? ORDER_STATUS_META : POOL_STATUS_META;
  const meta = table[status] || {
    label: status,
    tone: "funding",
    icon: "circle-dot",
  };
  const Icon = ICONS[meta.icon] || CircleDot;

  return (
    <span className={`status-badge status-badge--${meta.tone}`}>
      <Icon size={13} aria-hidden="true" />
      <span>{meta.label}</span>
    </span>
  );
}
