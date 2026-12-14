import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AlertTriangle, ArrowRight, CheckCircle2, Loader2, RefreshCw, RotateCcw } from "lucide-react";
import { apiClient, readPendingNovacRef } from "../api/client";
import { formatNaira } from "../api/formatters";
import "./PaymentCallbackPage.css";

export function PaymentCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const urlRef =
    searchParams.get("reference") ||
    searchParams.get("transactionReference") ||
    searchParams.get("trxref") ||
    "";

  // Freeze resolved reference so clearPendingNovacRef() never clears it mid-flow.
  const [reference, setReference] = useState(() => urlRef || readPendingNovacRef());
  useEffect(() => {
    if (urlRef) setReference(urlRef);
  }, [urlRef]);

  const [status, setStatus] = useState(reference ? "VERIFYING" : "FAILED");
  const [order, setOrder] = useState(null);
  const [error, setError] = useState(
    reference ? "" : "No Novac payment reference was found in the redirect URL."
  );
  const [countdown, setCountdown] = useState(5);
  const [autoRedirect, setAutoRedirect] = useState(true);
  const reqSeqRef = useRef(0);

  const runVerify = useCallback(async () => {
    if (!reference) {
      setStatus("FAILED");
      setError("No Novac payment reference was found in the redirect URL.");
      return;
    }
    const seq = ++reqSeqRef.current;
    setStatus("VERIFYING");
    setError("");

    const res = await apiClient.verifyPayment(reference);
    if (seq !== reqSeqRef.current) return;

    if (!res.ok) {
      setOrder(null);
      setError(res.error?.message || "Could not verify payment with Novac.");
      setStatus("FAILED");
      return;
    }

    const orderStatus = res.data?.status;
    setOrder(res.data);

    if (orderStatus === "PAID_IN_ESCROW" || orderStatus === "CONFIRMED_RECEIVED") {
      setStatus("SUCCESS");
      setCountdown(5);
      setAutoRedirect(true);
    } else if (
      orderStatus === "OVERBOOKED_REFUND_PENDING" ||
      orderStatus === "REFUND_PENDING" ||
      orderStatus === "REFUNDED"
    ) {
      setError(
        "This pool filled right before your payment settled. An automatic Novac refund has been initiated."
      );
      setStatus("REFUNDING");
    } else {
      setError("Payment has not settled yet with Novac. Tap Retry Verification in a few seconds.");
      setStatus("FAILED");
    }
  }, [reference]);

  useEffect(() => {
    runVerify();
    return () => {
      reqSeqRef.current += 1;
    };
  }, [runVerify]);

  useEffect(() => {
    if (status !== "SUCCESS" || !autoRedirect) return undefined;
    if (countdown <= 0) {
      navigate("/orders", { replace: true });
      return undefined;
    }
    const timer = setTimeout(() => setCountdown((c) => c - 1), 1000);
    return () => clearTimeout(timer);
  }, [status, autoRedirect, countdown, navigate]);

  return (
    <div className="callback-wrap">
      <div className="card callback-card">
        {status === "VERIFYING" && (
          <>
            <div className="callback-icon-ring is-verifying" aria-hidden="true">
              <Loader2 size={28} className="callback-spin" />
            </div>
            <h1>Verifying your Novac payment...</h1>
            <p className="form-hint">
              Checking server-to-server settlement for reference{" "}
              <strong className="mono">{reference}</strong>. Please do not close this tab.
            </p>
          </>
        )}

        {status === "SUCCESS" && order && (
          <>
            <div className="callback-icon-ring is-success" aria-hidden="true">
              <CheckCircle2 size={30} />
            </div>
            <h1>Payment Locked in Novac Escrow!</h1>
            <p className="form-hint">
              {autoRedirect ? (
                <>
                  Your slot is confirmed. Redirecting to My Pickup Passes in{" "}
                  <strong className="mono">{countdown}s</strong>...{" "}
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ padding: "2px 6px", fontSize: 12 }}
                    onClick={() => setAutoRedirect(false)}
                  >
                    Stay on receipt
                  </button>
                </>
              ) : (
                "Your slot is confirmed in Novac escrow."
              )}
            </p>

            {order.pickup_code && (
              <div className="callback-code-box">
                <span className="form-hint">Your 6-Char Pickup Code</span>
                <span className="callback-pickup-code">{order.pickup_code}</span>
                <span className="form-hint" style={{ color: "var(--status-warning)", fontWeight: 600 }}>
                  Inspect your goods at pickup FIRST before sharing this code.
                </span>
              </div>
            )}

            <div className="callback-receipt">
              <div className="callback-line">
                <span>Pool</span>
                <strong>{order.pool_title}</strong>
              </div>
              <div className="callback-line">
                <span>Quantity</span>
                <strong className="mono">{order.quantity} slot(s)</strong>
              </div>
              <div className="callback-line">
                <span>Total Paid</span>
                <strong className="mono">{formatNaira(order.total_paid_kobo)}</strong>
              </div>
              <div className="callback-line">
                <span>Novac Reference</span>
                <span className="mono">{order.novac_reference}</span>
              </div>
              <div className="callback-line">
                <span>Pickup Hub</span>
                <span>{order.pickup_location}</span>
              </div>
            </div>

            <div className="callback-actions">
              <Link to="/orders" className="btn btn-primary">
                View My Pickup Passes
                <ArrowRight size={16} />
              </Link>
              <Link to="/" className="btn btn-secondary">
                Back to Marketplace
              </Link>
            </div>
          </>
        )}

        {status === "REFUNDING" && order && (
          <>
            <div className="callback-icon-ring is-refunding" aria-hidden="true">
              <RotateCcw size={28} />
            </div>
            <h1>Pool Filled — Auto-Refund Initiated</h1>
            <div className="form-error" role="status" style={{ width: "100%", textAlign: "left" }}>
              {error}
            </div>

            <div className="callback-receipt">
              <div className="callback-line">
                <span>Pool</span>
                <strong>{order.pool_title}</strong>
              </div>
              <div className="callback-line">
                <span>Amount</span>
                <strong className="mono">{formatNaira(order.total_paid_kobo)}</strong>
              </div>
              <div className="callback-line">
                <span>Novac Reference</span>
                <span className="mono">{order.novac_reference}</span>
              </div>
              <div className="callback-line">
                <span>Order Status</span>
                <strong className="mono">{order.status}</strong>
              </div>
            </div>

            <div className="callback-actions">
              <Link to="/orders" className="btn btn-primary">
                View My Orders
                <ArrowRight size={16} />
              </Link>
              <Link to="/" className="btn btn-secondary">
                Back to Marketplace
              </Link>
            </div>
          </>
        )}

        {status === "FAILED" && (
          <>
            <div className="callback-icon-ring is-error" aria-hidden="true">
              <AlertTriangle size={28} />
            </div>
            <h1>Payment Verification Pending</h1>
            <div className="form-error" role="alert" style={{ width: "100%", textAlign: "left" }}>
              {error}
            </div>
            {reference && (
              <p className="form-hint">
                Reference: <strong className="mono">{reference}</strong>
              </p>
            )}
            <div className="callback-actions">
              {reference && (
                <button type="button" className="btn btn-primary" onClick={runVerify}>
                  <RefreshCw size={15} />
                  Retry Verification
                </button>
              )}
              <Link to="/" className="btn btn-secondary">
                Back to Supply Pools
              </Link>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
