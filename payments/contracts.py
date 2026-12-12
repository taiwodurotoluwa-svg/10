"""Frozen Payment Domain Contracts & Protocol (schema_version: 1.0.0).

Shared seam between:
- Part 2 (`backend/` — Taiwo): implements `PaymentDomainPort` in `backend/services/payment_bridge.py`
- Part 3 (`payments/` — Goodness): implements `NovacClient`, `MockNovacClient`, and `create_payments_router(...)`

HARD RULES:
1. This file must NEVER import `sqlalchemy` or anything from `backend/`.
2. All money fields are integer kobo (`*_kobo`, e.g., NGN 12,500 == 1_250_000).
3. Any changes MUST be logged in `docs/requests.md` and agreed by Taiwo & Goodness.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable
from pydantic import BaseModel, Field


# --- API Request / Response DTOs ---


class InitiatePaymentRequest(BaseModel):
    supply_pool_id: str = Field(..., min_length=1)
    quantity: int = Field(default=1, ge=1, le=20)


class VerifyBankAccountRequest(BaseModel):
    bank_code: str = Field(..., min_length=2, max_length=20)
    account_number: str = Field(..., min_length=10, max_length=10, pattern=r"^\d{10}$")


class BankInfo(BaseModel):
    bank_name: str
    bank_code: str


class VerifiedBankAccount(BaseModel):
    bank_code: str
    account_number: str
    verified_account_name: str


class PoolRefundRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


# --- Internal Seam DTOs (Backend <-> Payments) ---


class AuthenticatedActor(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: Literal["STUDENT", "SUPPLIER", "ADMIN"]
    supplier_id: str | None = None


class CheckoutInitData(BaseModel):
    """Returned by backend after atomically reserving a 15-min slot hold."""

    order_id: str
    novac_reference: str = Field(..., min_length=16, max_length=50)
    principal_kobo: int = Field(..., gt=0)
    fee_kobo: int = Field(..., ge=0)
    total_paid_kobo: int = Field(..., gt=0)
    currency: str = "NGN"
    customer_email: str
    customer_first_name: str
    customer_last_name: str
    pool_title: str
    redirect_url: str


class CheckoutInitResult(BaseModel):
    """Returned by NovacClient.initiate_checkout."""

    novac_reference: str
    payment_redirect_url: str
    public_key: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class VerifiedPaymentResult(BaseModel):
    """Returned by NovacClient.verify_transaction (server-to-server truth)."""

    novac_reference: str
    novac_transaction_id: str
    status: Literal["SUCCESS", "FAILED", "PENDING"]
    amount_kobo: int = Field(..., ge=0)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class PayoutInstruction(BaseModel):
    """Returned by backend AFTER atomically pre-writing unique payout_reference."""

    supply_pool_id: str
    payout_reference: str = Field(..., min_length=10, max_length=50)
    amount_kobo: int = Field(..., gt=0)
    currency: str = "NGN"
    bank_code: str
    bank_name: str
    account_number: str
    account_name: str
    narration: str


class TransferResult(BaseModel):
    payout_reference: str
    success: bool
    simulated_sandbox_fallback: bool = False
    provider_status: str = ""
    message: str = ""
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class RefundInstruction(BaseModel):
    order_id: str
    refund_reference: str = Field(..., min_length=10, max_length=50)
    novac_reference: str
    novac_transaction_id: str | None = None
    amount_kobo: int = Field(..., gt=0)
    reason: str


class RefundResult(BaseModel):
    order_id: str
    refund_reference: str
    success: bool
    simulated_sandbox_fallback: bool = False
    provider_status: str = ""
    message: str = ""
    raw_payload: dict[str, Any] = Field(default_factory=dict)


# --- Dependency Inversion Ports ---


@runtime_checkable
class NovacGatewayPort(Protocol):
    """Implemented by Goodness in `payments/novac_client.py` and `payments/mock_novac.py`."""

    async def initiate_checkout(self, data: CheckoutInitData) -> CheckoutInitResult: ...

    async def verify_transaction(self, novac_reference: str) -> VerifiedPaymentResult: ...

    async def list_banks(self, country_code: str = "NG") -> list[BankInfo]: ...

    async def verify_bank_account(
        self, bank_code: str, account_number: str, currency: str = "NGN"
    ) -> VerifiedBankAccount: ...

    async def initiate_transfer(self, instruction: PayoutInstruction) -> TransferResult: ...

    async def initiate_refund(self, instruction: RefundInstruction) -> RefundResult: ...


@runtime_checkable
class PaymentDomainPort(Protocol):
    """Implemented by Taiwo in `backend/services/payment_bridge.py`.

    Goodness tests `payments/router.py` against an in-memory FakePaymentDomainPort.
    """

    async def reserve_slot_for_checkout(
        self, actor: AuthenticatedActor, supply_pool_id: str, quantity: int
    ) -> CheckoutInitData: ...

    async def mark_payment_verified(
        self, result: VerifiedPaymentResult
    ) -> tuple[dict[str, Any], RefundInstruction | None]:
        """Atomically mark order PAID_IN_ESCROW (or OVERBOOKED_REFUND_PENDING).

        Returns `(order_payload_dict, overbook_refund_instruction_or_none)`.
        If an overbook refund instruction is returned, router immediately fires Novac refund.
        """
        ...

    async def prepare_pool_payout(
        self, supply_pool_id: str, actor: AuthenticatedActor
    ) -> PayoutInstruction: ...

    async def record_payout_result(
        self, supply_pool_id: str, result: TransferResult
    ) -> dict[str, Any]: ...

    async def prepare_pool_refunds(
        self, supply_pool_id: str, reason: str, actor: AuthenticatedActor
    ) -> list[RefundInstruction]: ...

    async def record_refund_result(
        self, supply_pool_id: str, result: RefundResult
    ) -> dict[str, Any]: ...
