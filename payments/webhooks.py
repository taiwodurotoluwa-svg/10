"""Proxy-safe Novac webhook handler ("Webhook as Trigger, Verify as Truth").

Zero SQLAlchemy or `backend/` imports allowed here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from payments.contracts import (
    NovacGatewayPort,
    PaymentDomainPort,
    RefundInstruction,
    RefundResult,
)
from payments.exceptions import NovacApiError, PaymentError, sanitize_log_value

logger = logging.getLogger("payments.webhooks")

_REFERENCE_RE = re.compile(r"^[A-Za-z0-9._\-]{6,100}$")
_SIGNATURE_HEADERS = ("x-novac-signature", "x-signature", "verif-hash")


def extract_client_ip(request: Request) -> str:
    """Extract the right-most proxy-appended client IP (immune to left-side XFF spoofing)."""
    xff = request.headers.get("x-forwarded-for") or ""
    if xff.strip():
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            raw_ip = parts[-1]
            return raw_ip.removeprefix("::ffff:")

    client_host = request.client.host if request.client and request.client.host else ""
    return client_host.removeprefix("::ffff:")


def verify_webhook_signature(
    raw_body: bytes, signature_header: str | None, secret: str
) -> bool:
    """Constant-time HMAC-SHA256 / HMAC-SHA512 verification over raw request bytes."""
    if not signature_header or not secret:
        return False

    candidate = signature_header.strip()
    lowered = candidate.lower()
    if lowered.startswith("sha256="):
        candidate = candidate.split("=", 1)[1].strip()
        algorithms = (hashlib.sha256,)
    elif lowered.startswith("sha512="):
        candidate = candidate.split("=", 1)[1].strip()
        algorithms = (hashlib.sha512,)
    else:
        algorithms = (hashlib.sha256, hashlib.sha512)

    secret_bytes = secret.encode("utf-8")
    candidate_lower = candidate.lower()
    for alg in algorithms:
        expected = hmac.new(secret_bytes, raw_body, alg).hexdigest().lower()
        if hmac.compare_digest(expected, candidate_lower):
            return True
    return False


def extract_webhook_reference(payload: dict[str, Any]) -> tuple[str, str | None]:
    """Extract `(notify_kind, reference)` from Novac collection or payout webhook payloads."""
    notify = str(payload.get("notify") or "transaction").strip().lower()
    data = payload.get("data")
    if not isinstance(data, dict):
        return notify, None

    if notify == "payout":
        ref = str(data.get("reference") or "").strip()
        return notify, (ref or None)

    ref = str(data.get("transactionReference") or data.get("reference") or "").strip()
    return notify, (ref or None)


async def execute_overbook_refund(
    novac: NovacGatewayPort,
    domain_port: PaymentDomainPort,
    overbook_refund: RefundInstruction,
) -> tuple[RefundResult, dict[str, Any] | None]:
    """Immediately execute an overbook refund against Novac and record its result."""
    try:
        refund_res = await novac.initiate_refund(overbook_refund)
    except NovacApiError as exc:
        refund_res = RefundResult(
            supply_pool_id=overbook_refund.supply_pool_id,
            order_id=overbook_refund.order_id,
            refund_reference=overbook_refund.refund_reference,
            success=False,
            simulated_sandbox_fallback=False,
            provider_status="error",
            message=exc.message,
            target_pool_status=overbook_refund.target_pool_status,
            raw_payload={},
        )

    try:
        recorded = await domain_port.record_refund_result(refund_res)
    except Exception:
        logger.exception(
            "Failed to record overbook refund outcome for order_id=%s",
            sanitize_log_value(overbook_refund.order_id),
        )
        return refund_res, None
    return refund_res, recorded if isinstance(recorded, dict) else None


async def process_novac_webhook(
    request: Request,
    novac: NovacGatewayPort,
    domain_port: PaymentDomainPort,
    *,
    allowed_ip: str = "18.233.137.110",
    webhook_secret: str | None = None,
) -> JSONResponse:
    """Handle Novac webhooks as untrusted triggers and always verify server-to-server."""
    raw_body = await request.body()

    client_ip = extract_client_ip(request)
    if allowed_ip and client_ip != allowed_ip:
        logger.warning(
            "Novac webhook received from non-allowlisted IP=%s (expected=%s); proceeding to server verify",
            sanitize_log_value(client_ip),
            sanitize_log_value(allowed_ip),
        )

    if webhook_secret:
        sig_header: str | None = None
        for header_name in _SIGNATURE_HEADERS:
            val = request.headers.get(header_name)
            if val:
                sig_header = val
                break
        if not verify_webhook_signature(raw_body, sig_header, webhook_secret):
            logger.warning("Rejected Novac webhook with missing or invalid signature.")
            return JSONResponse(
                status_code=401,
                content={
                    "ok": False,
                    "error": {
                        "code": "INVALID_SIGNATURE",
                        "message": "Invalid webhook signature.",
                    },
                },
            )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse(
            status_code=400,
            content={
                "ok": False,
                "error": {
                    "code": "INVALID_PAYLOAD",
                    "message": "Malformed webhook payload.",
                },
            },
        )

    if not isinstance(payload, dict):
        return JSONResponse(
            status_code=400,
            content={
                "ok": False,
                "error": {
                    "code": "INVALID_PAYLOAD",
                    "message": "Webhook payload must be a JSON object.",
                },
            },
        )

    event_kind, ref = extract_webhook_reference(payload)
    if event_kind == "payout":
        logger.info(
            "Received Novac payout webhook event ref=%s",
            sanitize_log_value(ref or "unknown"),
        )
        return JSONResponse(status_code=200, content={"received": True})

    if not ref or not _REFERENCE_RE.fullmatch(ref):
        logger.warning("Ignoring Novac webhook without a valid transactionReference.")
        return JSONResponse(status_code=200, content={"received": True})

    try:
        verified = await novac.verify_transaction(ref)
    except NovacApiError as exc:
        logger.warning(
            "Server verify for webhook ref=%s failed status_code=%s msg=%s",
            sanitize_log_value(ref),
            exc.status_code,
            sanitize_log_value(exc.message),
        )
        if exc.status_code >= 500:
            return JSONResponse(
                status_code=502,
                content={
                    "ok": False,
                    "error": {"code": "NOVAC_API_ERROR", "message": exc.message},
                },
            )
        return JSONResponse(status_code=200, content={"received": True})

    try:
        _, overbook_refund = await domain_port.mark_payment_verified(verified, actor=None)
    except PaymentError as exc:
        logger.warning(
            "Domain verification rejected webhook ref=%s code=%s msg=%s",
            sanitize_log_value(ref),
            sanitize_log_value(exc.code),
            sanitize_log_value(exc.message),
        )
        return JSONResponse(status_code=200, content={"received": True})

    if overbook_refund is not None:
        await execute_overbook_refund(novac, domain_port, overbook_refund)

    return JSONResponse(status_code=200, content={"received": True})
