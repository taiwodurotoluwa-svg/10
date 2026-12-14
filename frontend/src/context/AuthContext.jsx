import { createContext, useContext, useEffect, useRef, useState } from "react";
import {
  apiClient,
  clearAuthSession,
  getStoredToken,
  getStoredUser,
  saveAuthSession,
} from "../api/client";
import { canActAsBuyer, isAdminRole, isVerifiedSupplier as checkVerifiedSupplier } from "../utils/roles";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => getStoredToken());
  const [user, setUser] = useState(() => getStoredUser());
  const [authChecked, setAuthChecked] = useState(() => !getStoredToken());
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [switchingRole, setSwitchingRole] = useState(false);
  const authReqSeqRef = useRef(0);

  useEffect(() => {
    const existingToken = getStoredToken();
    if (!existingToken) {
      setAuthChecked(true);
      return;
    }

    const seq = ++authReqSeqRef.current;
    (async () => {
      try {
        const res = await apiClient.getMe();
        if (seq !== authReqSeqRef.current) return;

        if (res.ok) {
          setUser(res.data);
          setToken(getStoredToken());
        } else if (res.status === 401 || res.error?.code === "UNAUTHORIZED") {
          clearAuthSession();
          setUser(null);
          setToken("");
        }
        // Keep stored session on transient 5xx / NETWORK_ERROR so /payment/callback can retry.
      } finally {
        if (seq === authReqSeqRef.current) {
          setAuthChecked(true);
        }
      }
    })();
  }, []);

  async function switchSandboxRole(role) {
    const seq = ++authReqSeqRef.current;
    setSwitchingRole(true);
    try {
      const res = await apiClient.sandboxLogin(role);
      if (seq === authReqSeqRef.current && res.ok) {
        setUser(res.data.user);
        setToken(res.data.access_token);
      }
      return res;
    } finally {
      if (seq === authReqSeqRef.current) {
        setSwitchingRole(false);
      }
    }
  }

  function applyVerifiedSession(accessToken, nextUser) {
    authReqSeqRef.current += 1;
    saveAuthSession(accessToken, nextUser);
    setToken(accessToken);
    setUser(nextUser);
    setAuthModalOpen(false);
  }

  function logout() {
    authReqSeqRef.current += 1;
    clearAuthSession();
    setToken("");
    setUser(null);
    setAuthModalOpen(false);
  }

  const isVerifiedSupplier = checkVerifiedSupplier(user);
  const isAdmin = isAdminRole(user);
  const canBuy = canActAsBuyer(user);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        authChecked,
        isAuthenticated: Boolean(user && token),
        isVerifiedSupplier,
        isAdmin,
        canBuy,
        switchingRole,
        authModalOpen,
        openAuthModal: () => setAuthModalOpen(true),
        closeAuthModal: () => setAuthModalOpen(false),
        switchSandboxRole,
        applyVerifiedSession,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
