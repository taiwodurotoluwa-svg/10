import { useEffect, useRef } from "react";
import { LogOut, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { StudentAuthForm } from "./StudentAuthForm";
import "./AuthModal.css";

function AuthModalContent({ user, closeAuthModal, logout }) {
  const closeBtnRef = useRef(null);
  const onCloseRef = useRef(closeAuthModal);
  onCloseRef.current = closeAuthModal;

  useEffect(() => {
    const previouslyFocused = document.activeElement;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtnRef.current?.focus();

    function onKeyDown(e) {
      if (e.key === "Escape") onCloseRef.current();
    }
    window.addEventListener("keydown", onKeyDown);

    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
      if (previouslyFocused instanceof HTMLElement) {
        previouslyFocused.focus();
      }
    };
  }, []);

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-heading"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) closeAuthModal();
      }}
    >
      <div className="modal-panel">
        <div className="auth-modal-header">
          <div>
            <h2 id="auth-modal-heading" className="auth-modal-title">
              Account &amp; Verification
            </h2>
            <p className="auth-modal-sub">
              Sign in with your <span className="mono">@student.oauife.edu.ng</span> email and
              matric number.
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={closeAuthModal}
            aria-label="Close sign in dialog"
          >
            <X size={18} />
          </button>
        </div>

        {user && (
          <div className="auth-active-session">
            <div className="auth-active-session-info">
              <strong>{user.full_name || "OAU User"}</strong>
              <div className="form-hint">
                {user.role} {user.matric_no ? `· ${user.matric_no}` : ""} · {user.email}
              </div>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={logout}>
              <LogOut size={14} />
              Sign Out
            </button>
          </div>
        )}

        <StudentAuthForm
          idPrefix="modal-auth"
          verifyButtonLabel="Verify & Continue"
          showEmailHint
          onSuccess={closeAuthModal}
        />
      </div>
    </div>
  );
}

export function AuthModal() {
  const { user, authModalOpen, closeAuthModal, logout } = useAuth();
  if (!authModalOpen) return null;
  return <AuthModalContent user={user} closeAuthModal={closeAuthModal} logout={logout} />;
}
