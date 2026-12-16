import { Component, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { TopBar } from "./components/TopBar";
import { AuthModal } from "./components/AuthModal";
import { LoginPage } from "./pages/LoginPage";
import { MarketplacePage } from "./pages/MarketplacePage";
import { DemandBoardPage } from "./pages/DemandBoardPage";
import { PoolDetailPage } from "./pages/PoolDetailPage";
import { PaymentCallbackPage } from "./pages/PaymentCallbackPage";
import { MyOrdersPage } from "./pages/MyOrdersPage";
import { SupplierHubPage } from "./pages/SupplierHubPage";
import { AdminPanelPage } from "./pages/AdminPanelPage";
import { BRAND } from "./config/brand";

class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="app-loading-screen">
          <div className="card" style={{ padding: 28, maxWidth: 440, textAlign: "center" }}>
            <h1 style={{ fontSize: 22 }}>Something went wrong</h1>
            <p className="form-hint" style={{ marginTop: 8, marginBottom: 16 }}>
              An unexpected error interrupted this screen. Reload to safely restore your session.
            </p>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => window.location.reload()}
            >
              Reload Page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function AppShell() {
  const { authChecked, isAuthenticated, canBuy, isAdmin } = useAuth();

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
          <Route path="/" element={<MarketplacePage />} />
          <Route path="/demand" element={<DemandBoardPage />} />
          <Route path="/pools/:id" element={<PoolDetailPage />} />
          <Route path="/payment/callback" element={<PaymentCallbackPage />} />
          <Route
            path="/orders"
            element={canBuy ? <MyOrdersPage /> : <Navigate to="/" replace />}
          />
          <Route
            path="/supplier"
            element={!isAdmin ? <SupplierHubPage /> : <Navigate to="/admin" replace />}
          />
          <Route
            path="/admin"
            element={isAdmin ? <AdminPanelPage /> : <Navigate to="/" replace />}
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
    <ErrorBoundary>
      <AuthProvider>
        <BrowserRouter>
          <AppShell />
        </BrowserRouter>
      </AuthProvider>
    </ErrorBoundary>
  );
}
