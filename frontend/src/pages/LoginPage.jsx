import { BadgeCheck, Lock, QrCode } from "lucide-react";
import { BRAND } from "../config/brand";
import { BrandMark } from "../components/BrandMark";
import { StudentAuthForm } from "../components/StudentAuthForm";
import "./LoginPage.css";

export function LoginPage() {
  return (
    <div className="login-page">
      <div className="login-shell">
        <section className="login-hero" aria-label="Platform overview">
          <div>
            <div className="login-brand-row">
              <div className="login-logo-mark" aria-hidden="true">
                <BrandMark size={24} />
              </div>
              <div>
                <div className="login-brand-name">{BRAND.name}</div>
                <div className="login-brand-sub">
                  {BRAND.badgeText} · {BRAND.campusShort}
                </div>
              </div>
            </div>

            <h1 className="login-hero-title">
              Buy bulk with fellow OAU students. Save 20–35% safely.
            </h1>
            <p className="login-hero-copy">{BRAND.tagline}</p>
          </div>

          <ul className="login-trust-list">
            <li className="login-trust-item">
              <BadgeCheck size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div>
                <strong>OAU Campus Gate</strong>
                <span>Verified via @student.oauife.edu.ng email &amp; matric number.</span>
              </div>
            </li>
            <li className="login-trust-item">
              <Lock size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div>
                <strong>Novac Escrow Protection</strong>
                <span>Funds stay locked until pickup is confirmed or auto-refunded.</span>
              </div>
            </li>
            <li className="login-trust-item">
              <QrCode size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div>
                <strong>Inspect-First Pickup Pass</strong>
                <span>Check your goods at the campus hub before sharing your 6-char code.</span>
              </div>
            </li>
          </ul>
        </section>

        <section className="login-card" aria-label="Sign in">
          <h2 className="login-card-title">Sign in to continue</h2>
          <p className="login-card-sub">
            Use your <span className="mono">@student.oauife.edu.ng</span> email to join campus
            pools, track orders, and access pickup passes.
          </p>

          <StudentAuthForm
            idPrefix="login-auth"
            verifyButtonLabel="Verify & Enter Marketplace"
          />
        </section>
      </div>
    </div>
  );
}
