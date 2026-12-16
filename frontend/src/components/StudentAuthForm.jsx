import { useEffect, useState } from "react";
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

  useEffect(() => {
    if (isDemoQuery) setShowPreviewRoles(true);
  }, [isDemoQuery]);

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
