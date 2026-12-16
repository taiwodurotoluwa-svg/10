import { NavLink, Link } from "react-router-dom";
import { BadgeCheck, ShieldCheck, UserCheck } from "lucide-react";
import { BRAND } from "../config/brand";
import { useAuth } from "../context/AuthContext";
import { BrandMark } from "./BrandMark";
import "./TopBar.css";

export function TopBar() {
  const { user, openAuthModal, canBuy, isVerifiedSupplier, isAdmin } = useAuth();

  function renderUserLabel() {
    if (!user) return "Sign In";
    if (isAdmin) return "Admin";
    if (isVerifiedSupplier) {
      const firstName = (user.full_name || "Supplier").trim().split(/\s+/)[0];
      return `Supplier · ${firstName}`;
    }
    if (user.matric_no) return user.matric_no;
    return user.full_name || "OAU User";
  }

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Link to="/" className="topbar-brand" aria-label={`${BRAND.name} Home`}>
          <div className="topbar-logo-mark" aria-hidden="true">
            <BrandMark size={20} />
          </div>
          <div className="topbar-brand-text">
            <span className="topbar-brand-name">{BRAND.name}</span>
            <span className="topbar-brand-sub">{BRAND.badgeText}</span>
          </div>
        </Link>

        <nav className="topbar-nav" aria-label="Main navigation">
          <NavLink
            to="/"
            end
            className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
          >
            Supply Pools
          </NavLink>
          <NavLink
            to="/demand"
            className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
          >
            Demand Board
          </NavLink>
          {canBuy && (
            <NavLink
              to="/orders"
              className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
            >
              My Passes
            </NavLink>
          )}
          {!isAdmin && (
            <NavLink
              to="/supplier"
              className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
            >
              {isVerifiedSupplier ? "Supplier Hub" : "Become Supplier"}
            </NavLink>
          )}
          {isAdmin && (
            <NavLink
              to="/admin"
              className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
            >
              Admin
            </NavLink>
          )}
        </nav>

        <div className="topbar-controls">
          <button
            type="button"
            className="user-pill"
            onClick={openAuthModal}
            aria-label="Account and verification"
          >
            <span className="user-pill-verified" aria-hidden="true">
              {isAdmin ? (
                <ShieldCheck size={15} />
              ) : user ? (
                <BadgeCheck size={15} />
              ) : (
                <UserCheck size={15} />
              )}
            </span>
            <span>{renderUserLabel()}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
