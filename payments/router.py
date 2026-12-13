"""FastAPI APIRouter for Novac checkout, verification, banks, webhooks, payouts, and refunds.

Zero SQLAlchemy or `backend/` imports allowed here.
Communicates with the domain strictly through `PaymentDomainPort` (`payments/contracts.py`).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from payments.contracts import (
    AuthDependency,
    AuthenticatedActor,
    InitiatePaymentRequest,
    NovacGatewayPort,
    PaymentDomainPort,
    RefundResult,
)
from payments.exceptions import NovacApiError, PaymentError, sanitize_log_value
from payments.rate_limit import SlidingWindowRateLimiter

logger = logging.getLogger("payments.router")

_REFERENCE_RE = re.compile(r"^[A-Za-z0-9._\-]{6,100}$")

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
}


def _ok(data: Any, *, status_code: int = 200, no_store: bool = False) -> JSONResponse:
    headers = _NO_STORE_HEADERS if no_store else None
    return JSONResponse(status_code=status_code, content={"ok": True, "data": data}, headers=headers)


def _err(code: str, message: str, *, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "ok": False,
            "error": {
                "code": code,
                "message": sanitize_log_value(message),
            },
        },
        headers=_NO_STORE_HEADERS,
    )


def _handle_domain_exception(exc: Exception) -> JSONResponse:
    if isinstance(exc, PaymentError):
        return _err(exc.code, exc.message, status_code=exc.status_code)

    if isinstance(exc, HTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail:
            return _err(
                str(detail["code"]),
                str(detail.get("message") or "Request failed."),
                status_code=exc.status_code,
            )
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "POOL_FULL",
            429: "RATE_LIMITED",
        }
        code = code_map.get(exc.status_code, "PAYMENT_ERROR")
        msg = str(detail) if isinstance(detail, str) else "Request failed."
        return _err(code, msg, status_code=exc.status_code)

    logger.exception("Unexpected error in payments router")
    return _err("INTERNAL_ERROR", "An unexpected payment error occurred.", status_code=500)


def create_payments_router(
    novac: NovacGatewayPort,
    domain_port: PaymentDomainPort,
    auth_dep: AuthDependency,
    *,
    rate_limit_per_minute: int = 30,
) -> APIRouter:
    """Build the `/api/payments` router mounted by the backend application."""
    router = APIRouter(prefix="/api/payments", tags=["payments"])
    limiter = SlidingWindowRateLimiter(max_requests=rate_limit_per_minute, window_seconds=60.0)

    @router.post("/initiate")
    async def initiate_payment(
        req: InitiatePaymentRequest,
        actor: AuthenticatedActor = Depends(auth_dep),
    ) -> JSONResponse:
        if not await limiter.check(f"initiate:{actor.user_id}"):
            return _err(
                "RATE_LIMITED",
                "Too many payment initiation attempts. Please wait a minute and try again.",
                status_code=429,
            )

        # Contract role gate: student or student-vendor with matric_no
        if actor.role != "STUDENT" and not actor.matric_no:
            return _err(
                "FORBIDDEN",
                "Only verified OAU students can join supply pool slots.",
                status_code=403,
            )

        try:
            init_data = await domain_port.reserve_slot_for_checkout(
                actor, req.supply_pool_id, req.quantity
            )
        except Exception as exc:
            return _handle_domain_exception(exc)

        try:
            init_result = await novac.initiate_checkout(init_data)
        except Exception as exc:
            safe_reason = sanitize_log_value(str(exc)) or "Novac checkout initiation failed."
            try:
                await domain_port.release_failed_checkout_hold(init_data.order_id, safe_reason)
            except Exception:
                logger.exception(
                    "Failed to release checkout hold for order_id=%s",
                    sanitize_log_value(init_data.order_id),
                )
            if isinstance(exc, PaymentError):
                return _err(exc.code, exc.message, status_code=exc.status_code)
            return _err(
                "NOVAC_API_ERROR",
                "Unable to initiate payment checkout with provider.",
                status_code=502,
            )

        return _ok(
            {
                "order_id": init_data.order_id,
                "novac_reference": init_result.novac_reference,
                "payment_redirect_url": init_result.payment_redirect_url,
                "principal_kobo": init_data.principal_kobo,
                "fee_kobo": init_data.fee_kobo,
                "total_paid_kobo": init_data.total_paid_kobo,
            },
            no_store=True,
        )

    @router.get("/verify/{reference}")
    async def verify_payment(
        reference: str,
        actor: AuthenticatedActor = Depends(auth_dep),
    ) -> JSONResponse:
        if not await limiter.check(f"verify:{actor.user_id}"):
            return _err(
                "RATE_LIMITED",
                "Too many payment verification requests. Please wait a minute and try again.",
                status_code=429,
            )

        if not _REFERENCE_RE.fullmatch(reference):
            return _err(
                "INVALID_REFERENCE",
                "Payment reference format is invalid.",
                status_code=400,
            )

        try:
            verified = await novac.verify_transaction(reference)
            order_payload, overbook_refund = await domain_port.mark_payment_verified(
                verified, actor=actor
            )
        except Exception as exc:
            return _handle_domain_exception(exc)

        if overbook_refund is not None:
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
                refund_recorded = await domain_port.record_refund_result(refund_res)
                if (
                    isinstance(refund_recorded, dict)
                    and "status" in refund_recorded
                    and refund_recorded.get("id") == order_payload.get("id")
                ):
                    order_payload = refund_recorded
                elif refund_res.success and "status" in order_payload:
                    order_payload = {**order_payload, "status": "REFUNDED"}
            except Exception:
                logger.exception(
                    "Failed to record overbook refund outcome for order_id=%s",
                    sanitize_log_value(overbook_refund.order_id),
                )

        return _ok(order_payload, no_store=True)

    return router
