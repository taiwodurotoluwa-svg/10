import { useState } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";
import { apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import "./StudentAuthForm.css";

export function StudentAuthForm({
  idPrefix = "auth",
  verifyButtonLabel = "Verify & Continue",
  showEmailHint = false,
  showSandboxNote = false,
  onSuccess,
}) {
  const { switchSandboxRole, applyVerifiedSession, switchingRole } = useAuth();

  const [step, setStep] = useState("REQUEST");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [matricNo, setMatricNo] = useState("");
  const [otp, setOtp] = useState("");
  const [otpHint, setOtpHint] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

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
        setError(res.error?.message || "Could not send OTP.");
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
        setError(res.error?.message || "Invalid OTP code.");
        return;
      }
      applyVerifiedSession(res.data.access_token, res.data.user);
      onSuccess?.();
    } finally {
      setLoading(false);
    }
  }

  async function handleSandboxPick(role) {
    setError("");
    const res = await switchSandboxRole(role);
    if (res.ok) {
      onSuccess?.();
    } else {
      setError(res.error?.message || "Could not switch sandbox role.");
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
                Non-OAU emails (like gmail.com) are blocked to protect campus pools.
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
            {loading ? "Checking OAU Gate..." : "Send 6-Digit Campus OTP"}
          </button>
        </form>
      ) : (
        <form className="student-auth-form" onSubmit={handleVerifyOtp}>
          {otpHint && (
            <div className="student-auth-otp-hint">
              <span>
                Sandbox OTP Hint: <strong className="mono">{otpHint}</strong>
              </span>
              <span>5m</span>
            </div>
          )}

          <div className="form-field">
            <label className="form-label" htmlFor={`${idPrefix}-otp`}>
              Enter 6-Digit OTP sent to {email}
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

      <div className="student-auth-divider">Or 1-Click Judge Sandbox</div>
      <div className="student-auth-sandbox-grid">
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={switchingRole}
          onClick={() => handleSandboxPick("STUDENT")}
        >
          Student
        </button>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={switchingRole}
          onClick={() => handleSandboxPick("SUPPLIER")}
        >
          Verified Supplier
        </button>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={switchingRole}
          onClick={() => handleSandboxPick("ADMIN")}
        >
          Admin
        </button>
      </div>
      {showSandboxNote && (
        <p className="student-auth-sandbox-note">
          Hackathon judges can jump straight in with any role above without an OAU email.
        </p>
      )}
    </div>
  );
}
