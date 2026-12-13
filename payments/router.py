"""FastAPI APIRouter for Novac checkout, verification, banks, webhooks, payouts, and refunds.

Zero SQLAlchemy or `backend/` imports allowed here.
Communicates with the domain strictly through `PaymentDomainPort` (`payments/contracts.py`).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from payments.contracts import (
    AuthDependency,
    AuthenticatedActor,
    InitiatePaymentRequest,
    NovacGatewayPort,
    PaymentDomainPort,
    PoolRefundRequest,
    RefundResult,
    VerifyBankAccountRequest,
)
from payments.exceptions import NovacApiError, PaymentError, sanitize_log_value
from payments.rate_limit import SlidingWindowRateLimiter
from payments.webhooks import execute_overbook_refund, process_novac_webhook

logger = logging.getLogger("payments.router")

_REFERENCE_RE = re.compile(r"^[A-Za-z0-9._\-]{6,100}$")
_POOL_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{1,100}$")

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
    webhook_allowed_ip: str | None = None,
    webhook_secret: str | None = None,
) -> APIRouter:
    """Build the `/api/payments` router mounted by the backend application."""
    router = APIRouter(prefix="/api/payments", tags=["payments"])
    limiter = SlidingWindowRateLimiter(max_requests=rate_limit_per_minute, window_seconds=60.0)
    resolved_allowed_ip = (
        webhook_allowed_ip
        if webhook_allowed_ip is not None
        else os.environ.get("NOVAC_WEBHOOK_ALLOWED_IP", "18.233.137.110")
    )
    resolved_webhook_secret = (
        webhook_secret
        if webhook_secret is not None
        else (os.environ.get("NOVAC_WEBHOOK_SECRET", "").strip() or None)
    )

    @router.get("/banks")
    async def list_banks() -> JSONResponse:
        try:
            banks = await novac.list_banks("NG")
        except Exception as exc:
            return _handle_domain_exception(exc)
        return _ok([bank.model_dump() for bank in banks])

    @router.post("/banks/verify")
    async def verify_bank_account(
        req: VerifyBankAccountRequest,
        actor: AuthenticatedActor = Depends(auth_dep),
    ) -> JSONResponse:
        if not await limiter.check(f"bank_verify:{actor.user_id}"):
            return _err(
                "RATE_LIMITED",
                "Too many bank verification attempts. Please wait a minute and try again.",
                status_code=429,
            )

        try:
            verified = await novac.verify_bank_account(req.bank_code, req.account_number, "NGN")
        except Exception as exc:
            return _handle_domain_exception(exc)
        return _ok(verified.model_dump(), no_store=True)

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
            refund_res, refund_recorded = await execute_overbook_refund(
                novac, domain_port, overbook_refund
            )
            if (
                refund_recorded is not None
                and "status" in refund_recorded
                and refund_recorded.get("id") == order_payload.get("id")
            ):
                order_payload = refund_recorded
            elif refund_res.success and "status" in order_payload:
                order_payload = {**order_payload, "status": "REFUNDED"}

        return _ok(order_payload, no_store=True)

    @router.post("/webhooks/novac")
    async def novac_webhook(request: Request) -> JSONResponse:
        return await process_novac_webhook(
            request,
            novac,
            domain_port,
            allowed_ip=resolved_allowed_ip,
            webhook_secret=resolved_webhook_secret,
        )

    @router.post("/pools/{pool_id}/release")
    async def release_pool_payout(
        pool_id: str,
        actor: AuthenticatedActor = Depends(auth_dep),
    ) -> JSONResponse:
        if not await limiter.check(f"payout:{actor.user_id}"):
            return _err(
                "RATE_LIMITED",
                "Too many payout release attempts. Please wait a minute and try again.",
                status_code=429,
            )

        if not _POOL_ID_RE.fullmatch(pool_id):
            return _err("INVALID_POOL_ID", "Supply pool ID format is invalid.", status_code=400)

        try:
            instruction = await domain_port.prepare_pool_payout(pool_id, actor)
        except Exception as exc:
            return _handle_domain_exception(exc)

        try:
            transfer_res = await novac.initiate_transfer(instruction)
        except Exception as exc:
            return _handle_domain_exception(exc)

        try:
            outcome = await domain_port.record_payout_result(pool_id, transfer_res)
        except Exception as exc:
            return _handle_domain_exception(exc)

        return _ok(outcome, no_store=True)

    @router.post("/pools/{pool_id}/refund-all")
    async def refund_all_pool_orders(
        pool_id: str,
        req: PoolRefundRequest,
        actor: AuthenticatedActor = Depends(auth_dep),
    ) -> JSONResponse:
        if not await limiter.check(f"refund_all:{actor.user_id}"):
            return _err(
                "RATE_LIMITED",
                "Too many refund requests. Please wait a minute and try again.",
                status_code=429,
            )

        if actor.role != "ADMIN":
            return _err("FORBIDDEN", "Only admins can trigger pool refunds.", status_code=403)

        if not _POOL_ID_RE.fullmatch(pool_id):
            return _err("INVALID_POOL_ID", "Supply pool ID format is invalid.", status_code=400)

        try:
            instructions = await domain_port.prepare_pool_refunds(pool_id, req.reason, actor)
        except Exception as exc:
            return _handle_domain_exception(exc)

        refunded_count = 0
        failed_count = 0
        pool_status: str | None = None

        for instr in instructions:
            try:
                refund_res = await novac.initiate_refund(instr)
            except NovacApiError as exc:
                refund_res = RefundResult(
                    supply_pool_id=instr.supply_pool_id,
                    order_id=instr.order_id,
                    refund_reference=instr.refund_reference,
                    success=False,
                    simulated_sandbox_fallback=False,
                    provider_status="error",
                    message=exc.message,
                    target_pool_status=instr.target_pool_status,
                    raw_payload={},
                )

            try:
                recorded = await domain_port.record_refund_result(refund_res)
            except Exception as exc:
                return _handle_domain_exception(exc)

            if refund_res.success:
                refunded_count += 1
            else:
                failed_count += 1

            if isinstance(recorded, dict) and recorded.get("pool_status"):
                pool_status = str(recorded["pool_status"])

        return _ok(
            {
                "supply_pool_id": pool_id,
                "refunded_count": refunded_count,
                "failed_count": failed_count,
                "pool_status": pool_status or "EXPIRED_REFUNDED",
            },
            no_store=True,
        )

    return router
