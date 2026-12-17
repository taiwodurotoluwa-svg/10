import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { KeyRound, ShieldCheck } from "lucide-react";
import { apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import "./StudentAuthForm.css";

const DEMO_MODE_KEY = "oau_bulkbuy_demo_mode";

function resolveDemoMode(search) {
  try {
    const param = new URLSearchParams(search).get("demo");
    if (param === "1") {
      sessionStorage.setItem(DEMO_MODE_KEY, "1");
      return true;
    }
    if (param === "0") {
      sessionStorage.removeItem(DEMO_MODE_KEY);
      return false;
    }
    return sessionStorage.getItem(DEMO_MODE_KEY) === "1";
  } catch {
    return false;
  }
}

export function StudentAuthForm({
  idPrefix = "auth",
  verifyButtonLabel = "Verify & Continue",
  showEmailHint = false,
  onSuccess,
}) {
  const { switchSandboxRole, applyVerifiedSession, switchingRole } = useAuth();
  const { search } = useLocation();
  const isDemoQuery = resolveDemoMode(search);

  const [step, setStep] = useState("REQUEST");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [matricNo, setMatricNo] = useState("");
  const [otp, setOtp] = useState("");
  const [otpHint, setOtpHint] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPreviewRoles, setShowPreviewRoles] = useState(isDemoQuery);
  const [googleClientId, setGoogleClientId] = useState("");
  const [otpHintEnabled, setOtpHintEnabled] = useState(true);
  const [pendingGoogle, setPendingGoogle] = useState(null);
  const googleBtnRef = useRef(null);

  useEffect(() => {
    if (isDemoQuery) setShowPreviewRoles(true);
  }, [isDemoQuery]);

  useEffect(() => {
    let active = true;
    apiClient.getAuthConfig().then((res) => {
      if (!active || !res.ok) return;
      if (res.data?.google_enabled && res.data?.google_client_id) {
        setGoogleClientId(res.data.google_client_id);
      }
      if (typeof res.data?.otp_hint_enabled === "boolean") {
        setOtpHintEnabled(res.data.otp_hint_enabled);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!googleClientId || step !== "REQUEST" || !googleBtnRef.current) return;
    let cancelled = false;

    const initButton = () => {
      if (cancelled || !window.google?.accounts?.id || !googleBtnRef.current) return;
      window.google.accounts.id.initialize({
        client_id: googleClientId,
        hd: "student.oauife.edu.ng",
        callback: async (response) => {
          if (!response?.credential) return;
          setError("");
          setLoading(true);
          try {
            const res = await apiClient.googleStudentAuth({ credential: response.credential });
            if (!res.ok) {
              setError(res.error?.message || "Could not verify OAU Google account.");
              return;
            }
            if (res.data?.needs_matric) {
              setPendingGoogle({
                credential: response.credential,
                email: res.data.email,
                fullName: res.data.full_name,
              });
              setStep("GOOGLE_MATRIC");
              return;
            }
            applyVerifiedSession(res.data.access_token, res.data.user);
            onSuccess?.();
          } finally {
            setLoading(false);
          }
        },
      });
      googleBtnRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(googleBtnRef.current, {
        theme: "outline",
        size: "large",
        text: "continue_with",
        shape: "rectangular",
        width: Math.min(400, Math.max(240, googleBtnRef.current.offsetWidth || 320)),
      });
    };

    if (window.google?.accounts?.id) {
      initButton();
      return () => {
        cancelled = true;
      };
    }

    const existing = document.getElementById("google-gsi-client");
    if (existing) {
      existing.addEventListener("load", initButton);
      return () => {
        cancelled = true;
        existing.removeEventListener("load", initButton);
      };
    }

    const script = document.createElement("script");
    script.id = "google-gsi-client";
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = initButton;
    document.head.appendChild(script);
    return () => {
      cancelled = true;
    };
  }, [googleClientId, step, applyVerifiedSession, onSuccess]);

  async function handleCompleteGoogleMatric(e) {
    e.preventDefault();
    if (!pendingGoogle) return;
    setError("");
    setLoading(true);
    try {
      const res = await apiClient.googleStudentAuth({
        credential: pendingGoogle.credential,
        matric_no: matricNo,
      });
      if (!res.ok) {
        setError(res.error?.message || "Could not complete OAU Google sign-in.");
        return;
      }
      applyVerifiedSession(res.data.access_token, res.data.user);
      setPendingGoogle(null);
      onSuccess?.();
    } finally {
      setLoading(false);
    }
  }

  async function handleRequestOtp(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await apiClient.requestStudentOtp({
        email,
        matric_no: matricNo,
        full_name: fullName,
      });
      if (!res.ok) {
        setError(res.error?.message || "Could not send verification code.");
        return;
      }
      const hint = res.data?.demo_otp_hint || "";
      setOtpHint(hint);
      setOtp(hint);
      setStep("VERIFY");
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyOtp(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await apiClient.verifyStudentOtp({ email, otp });
      if (!res.ok) {
        setError(res.error?.message || "Invalid verification code.");
        return;
      }
      applyVerifiedSession(res.data.access_token, res.data.user);
      onSuccess?.();
    } finally {
      setLoading(false);
    }
  }

  async function handlePreviewPick(role) {
    setError("");
    const res = await switchSandboxRole(role);
    if (res.ok) {
      onSuccess?.();
    } else {
      setError(res.error?.message || "Could not switch account.");
    }
  }

  return (
    <div>
      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 14 }}>
          {error}
        </div>
      )}

      {step === "REQUEST" ? (
        <form className="student-auth-form" onSubmit={handleRequestOtp}>
          {googleClientId && (
            <div className="student-auth-google-wrap">
              <div ref={googleBtnRef} className="student-auth-google-slot" />
              <span className="student-auth-google-note">
                Sign in with your official @student.oauife.edu.ng Google account
              </span>
              {otpHintEnabled && (
                <div className="student-auth-divider">
                  <span>or use email verification code</span>
                </div>
              )}
            </div>
          )}
          {(!googleClientId || otpHintEnabled) && (
            <>
              <div className="form-field">
                <label className="form-label" htmlFor={`${idPrefix}-fullname`}>
                  Full Name
                </label>
                <input
                  id={`${idPrefix}-fullname`}
                  className="form-input"
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Ada Okafor"
                  required
                />
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor={`${idPrefix}-email`}>
                  OAU Student Email
                </label>
                <input
                  id={`${idPrefix}-email`}
                  type="email"
                  className="form-input"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="ada.okafor@student.oauife.edu.ng"
                  required
                />
                {showEmailHint && (
                  <span className="form-hint">
                    Only verified @student.oauife.edu.ng emails are accepted.
                  </span>
                )}
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor={`${idPrefix}-matric`}>
                  OAU Matric Number
                </label>
                <input
                  id={`${idPrefix}-matric`}
                  className="form-input mono"
                  autoCapitalize="characters"
                  value={matricNo}
                  onChange={(e) => setMatricNo(e.target.value)}
                  placeholder="CSC/2023/045"
                  required
                />
              </div>

              <button type="submit" className="btn btn-primary" disabled={loading}>
                <KeyRound size={16} />
                {loading ? "Sending Verification Code..." : "Continue with OAU Email"}
              </button>
            </>
          )}
        </form>
      ) : step === "GOOGLE_MATRIC" ? (
        <form className="student-auth-form" onSubmit={handleCompleteGoogleMatric}>
          <div className="student-auth-otp-hint">
            <span>
              Verified OAU Google: <strong>{pendingGoogle?.fullName}</strong> ({pendingGoogle?.email})
            </span>
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor={`${idPrefix}-google-matric`}>
              Enter your OAU Matric Number (one-time setup)
            </label>
            <input
              id={`${idPrefix}-google-matric`}
              className="form-input mono"
              autoCapitalize="characters"
              value={matricNo}
              onChange={(e) => setMatricNo(e.target.value)}
              placeholder="CSC/2023/045"
              required
            />
            <span className="form-hint">
              Locked 1-to-1 to your verified OAU Google account after confirmation.
            </span>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setStep("REQUEST");
                setPendingGoogle(null);
                setError("");
              }}
            >
              Back
            </button>
            <button
              type="submit"
              className="btn btn-primary"
              style={{ flex: 1 }}
              disabled={loading}
            >
              <ShieldCheck size={16} />
              {loading ? "Finishing..." : verifyButtonLabel}
            </button>
          </div>
        </form>
      ) : (
        <form className="student-auth-form" onSubmit={handleVerifyOtp}>
          {otpHint && (
            <div className="student-auth-otp-hint">
              <span>
                Test mode code: <strong className="mono">{otpHint}</strong>
              </span>
              <span>5m</span>
            </div>
          )}

          <div className="form-field">
            <label className="form-label" htmlFor={`${idPrefix}-otp`}>
              Enter 6-Digit Code sent to {email}
            </label>
            <input
              id={`${idPrefix}-otp`}
              className="form-input mono"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              value={otp}
              onChange={(e) => setOtp(e.target.value)}
              placeholder="482910"
              maxLength={6}
              required
            />
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setStep("REQUEST");
                setOtp("");
                setOtpHint("");
                setError("");
              }}
            >
              Back
            </button>
            <button
              type="submit"
              className="btn btn-primary"
              style={{ flex: 1 }}
              disabled={loading}
            >
              <ShieldCheck size={16} />
              {loading ? "Verifying..." : verifyButtonLabel}
            </button>
          </div>
        </form>
      )}

      {isDemoQuery && (
        <div className="student-auth-preview-wrap">
          <button
            type="button"
            className="student-auth-preview-toggle"
            aria-expanded={showPreviewRoles}
            onClick={() => setShowPreviewRoles((prev) => !prev)}
          >
            {showPreviewRoles ? "Hide quick account access" : "Quick account access"}
          </button>

          {showPreviewRoles && (
            <div className="student-auth-sandbox-grid">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={switchingRole}
                onClick={() => handlePreviewPick("STUDENT")}
              >
                Student
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={switchingRole}
                onClick={() => handlePreviewPick("SUPPLIER")}
              >
                Supplier
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={switchingRole}
                onClick={() => handlePreviewPick("ADMIN")}
              >
                Admin
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
