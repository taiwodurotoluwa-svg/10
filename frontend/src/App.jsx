import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { TopBar } from "./components/TopBar";
import { AuthModal } from "./components/AuthModal";
import { LoginPage } from "./pages/LoginPage";
import { ShellPreviewPage } from "./pages/ShellPreviewPage";
import { BRAND } from "./config/brand";

function AppShell() {
  const { authChecked, isAuthenticated, isAdmin } = useAuth();

  useEffect(() => {
    document.title = `${BRAND.name} — ${BRAND.badgeText}`;
  }, []);

  if (!authChecked) {
    return (
      <div className="app-loading-screen">
        <div className="card" style={{ padding: 24, textAlign: "center" }}>
          <p className="form-hint">Restoring your {BRAND.name} session...</p>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <LoginPage />;
  }

  return (
    <div className="app-shell">
      <TopBar />

      <main className="app-main">
        <Routes>
          <Route
            path="/"
            element={
              <ShellPreviewPage
                viewName="Supply Marketplace"
                routeLabel="View 1 · /"
                milestoneHint="Next in P2: Full Supply Pool cards, 5 canonical category pills, savings pills, and Top Verified Campus Suppliers strip."
              />
            }
          />
          <Route
            path="/demand"
            element={
              <ShellPreviewPage
                viewName="Student Demand Board"
                routeLabel="View 2 · /demand"
                milestoneHint="Next in P2: AI-clustered student wishlists, Request Item Modal, and Supplier Claim & Convert button."
              />
            }
          />
          <Route
            path="/pools/:id"
            element={
              <ShellPreviewPage
                viewName="Supply Pool Detail & Novac Checkout"
                routeLabel="View 3a · /pools/:id"
                milestoneHint="Next in P3: Escrow Progress Stepper, itemized fee breakdown, WhatsApp share, and Join & Pay via Novac."
              />
            }
          />
          <Route
            path="/payment/callback"
            element={
              <ShellPreviewPage
                viewName="Novac Payment Verification"
                routeLabel="View 3b · /payment/callback"
                milestoneHint="Next in P3: Reads ?reference=... or sessionStorage fallback, calls server verify with persisted JWT, and routes to /orders."
              />
            }
          />
          <Route
            path="/orders"
            element={
              <ShellPreviewPage
                viewName="My Orders & Pickup Passes"
                routeLabel="View 4 · /orders"
                milestoneHint="Next in P4: QR SVG Pickup Pass, 6-char pickup code, Report Issue freeze, and 1–5 star Rate Supplier modal."
              />
            }
          />
          <Route
            path="/supplier"
            element={
              <ShellPreviewPage
                viewName="Supplier Operations Hub"
                routeLabel="View 5a · /supplier"
                milestoneHint="Next in P4: Novac Bank List & Account Verify onboarding, private stats, Publish Pool, and 6-char Pickup Code Verifier."
              />
            }
          />
          <Route
            path="/admin"
            element={
              isAdmin ? (
                <ShellPreviewPage
                  viewName="Escrow & Moderation Admin"
                  routeLabel="View 5b · /admin"
                  milestoneHint="Next in P4: Pending supplier approvals/bans, Simulate Deadline Expiry auto-refund, and dispute resolution."
                />
              ) : (
                <Navigate to="/" replace />
              )
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>

      <footer className="app-footer">
        <div className="app-footer-inner">
          <span>
            <strong>{BRAND.name}</strong> · {BRAND.campusShort} · Powered by Novac Escrow
          </span>
          <span>Inspect goods first before sharing your 6-char pickup code.</span>
        </div>
      </footer>

      <AuthModal />
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppShell />
      </BrowserRouter>
    </AuthProvider>
  );
}
