import { useState } from "react";
import { NavLink, Link } from "react-router-dom";
import { BadgeCheck, ShieldCheck, UserCheck } from "lucide-react";
import { BRAND } from "../config/brand";
import { useAuth } from "../context/AuthContext";
import "./TopBar.css";

const SANDBOX_ROLES = [
  { key: "STUDENT", label: "Student" },
  { key: "SUPPLIER", label: "Verified Supplier" },
  { key: "ADMIN", label: "Admin" },
];

export function TopBar() {
  const { user, switchingRole, switchSandboxRole, openAuthModal, isVerifiedSupplier, isAdmin } =
    useAuth();
  const [switchError, setSwitchError] = useState("");

  const activeSandboxRole = isAdmin
    ? "ADMIN"
    : isVerifiedSupplier
      ? "SUPPLIER"
      : user?.role === "STUDENT"
        ? "STUDENT"
        : "";

  function renderUserLabel() {
    if (!user) return "Sign In";
    if (isAdmin) return "Admin · Escrow Ops";
    if (isVerifiedSupplier) {
      const firstName = (user.full_name || "Supplier").trim().split(/\s+/)[0];
      return `Verified Supplier · ${firstName}`;
    }
    if (user.matric_no) return `Verified OAU · ${user.matric_no}`;
    return user.full_name || "OAU User";
  }

  async function handleSandboxSwitch(role) {
    setSwitchError("");
    const res = await switchSandboxRole(role);
    if (!res.ok) {
      setSwitchError(res.error?.message || "Could not switch demo role.");
    }
  }

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Link to="/" className="topbar-brand" aria-label={`${BRAND.name} Home`}>
          <div className="topbar-logo-mark" aria-hidden="true">
            10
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
          <NavLink
            to="/orders"
            className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
          >
            My Passes
          </NavLink>
          <NavLink
            to="/supplier"
            className={({ isActive }) => `topbar-link ${isActive ? "is-active" : ""}`}
          >
            {isVerifiedSupplier ? "Supplier Hub" : "Become Supplier"}
          </NavLink>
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
          <div className="sandbox-switcher" role="group" aria-label="Judge Sandbox Role Switcher">
            <span className="sandbox-label">Demo as</span>
            {SANDBOX_ROLES.map((item) => {
              const selected = activeSandboxRole === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  aria-pressed={selected}
                  disabled={switchingRole}
                  onClick={() => handleSandboxSwitch(item.key)}
                  className={`sandbox-pill ${selected ? "is-selected" : ""}`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>

          <button type="button" className="user-pill" onClick={openAuthModal}>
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

      {switchError && (
        <div className="topbar-error-banner" role="alert">
          {switchError}
        </div>
      )}
    </header>
  );
}
