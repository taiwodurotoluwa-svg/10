"""Deterministic in-memory MockNovacClient (`NovacGatewayPort` implementation).

Used by:
- Goodness (`payments/tests/`) for fast, offline router/webhook/escrow unit tests.
- Taiwo (`backend/tests/`) to exercise the real Postgres escrow state machine offline.
"""

from __future__ import annotations

import asyncio
from typing import Literal

from payments.contracts import (
    BankInfo,
    CheckoutInitData,
    CheckoutInitResult,
    PayoutInstruction,
    RefundInstruction,
    RefundResult,
    TransferResult,
    VerifiedBankAccount,
    VerifiedPaymentResult,
)
from payments.exceptions import NovacApiError

_DEFAULT_BANKS: tuple[BankInfo, ...] = (
    BankInfo(bank_name="ACCESS BANK", bank_code="000014"),
    BankInfo(bank_name="GTBank Plc", bank_code="000013"),
    BankInfo(bank_name="FIRST BANK OF NIGERIA", bank_code="000016"),
    BankInfo(bank_name="ZENITH BANK PLC", bank_code="000015"),
    BankInfo(bank_name="UNITED BANK FOR AFRICA", bank_code="000004"),
    BankInfo(bank_name="KUDA MICROFINANCE BANK", bank_code="090267"),
    BankInfo(bank_name="OPAY DIGITAL SERVICES LIMITED", bank_code="100004"),
)


class MockNovacClient:
    """Thread/async-safe deterministic mock matching real Novac sandbox shapes."""

    def __init__(self, *, default_verify_status: Literal["SUCCESS", "FAILED", "PENDING"] = "SUCCESS") -> None:
        self._lock = asyncio.Lock()
        self._default_verify_status: Literal["SUCCESS", "FAILED", "PENDING"] = default_verify_status
        self.checkouts: dict[str, CheckoutInitData] = {}
        self.status_overrides: dict[str, Literal["SUCCESS", "FAILED", "PENDING"]] = {}
        self.amount_overrides_kobo: dict[str, int] = {}
        self.transfers: dict[str, TransferResult] = {}
        self.refunds: dict[str, RefundResult] = {}
        self.bank_accounts: dict[tuple[str, str], str] = {
            ("000014", "0123456789"): "ADEYEMI TOBI GRACE",
            ("000013", "0123456789"): "TECHLAB CAMPUS GEAR",
        }
        self.fail_next_initiate: bool = False
        self.fail_next_transfer: bool = False
        self.fail_refund_orders: set[str] = set()
        self._txn_counter: int = 2_100_000

    async def set_transaction_status(
        self,
        novac_reference: str,
        status: Literal["SUCCESS", "FAILED", "PENDING"],
        *,
        amount_kobo: int | None = None,
    ) -> None:
        async with self._lock:
            self.status_overrides[novac_reference] = status
            if amount_kobo is not None:
                self.amount_overrides_kobo[novac_reference] = amount_kobo

    async def initiate_checkout(self, data: CheckoutInitData) -> CheckoutInitResult:
        async with self._lock:
            if self.fail_next_initiate:
                self.fail_next_initiate = False
                raise NovacApiError("Mock checkout initiation failure.")
            if data.novac_reference in self.checkouts:
                raise NovacApiError("Duplicate transaction reference.")
            self.checkouts[data.novac_reference] = data
            return CheckoutInitResult(
                novac_reference=data.novac_reference,
                payment_redirect_url=(
                    f"https://checkout.novacpayment.com/pay/payments?reference={data.novac_reference}"
                ),
                public_key=None,
                raw_payload={
                    "status": True,
                    "message": "Transaction Initialized successfully",
                    "data": {
                        "transactionReference": data.novac_reference,
                        "statusCode": "01",
                    },
                },
            )

    async def verify_transaction(self, novac_reference: str) -> VerifiedPaymentResult:
        async with self._lock:
            checkout = self.checkouts.get(novac_reference)
            if checkout is None:
                raise NovacApiError(
                    "Invalid reference, transaction not found.", status_code=404
                )
            status = self.status_overrides.get(novac_reference, self._default_verify_status)
            amount_kobo = self.amount_overrides_kobo.get(
                novac_reference, checkout.total_paid_kobo
            )
            self._txn_counter += 1
            return VerifiedPaymentResult(
                novac_reference=novac_reference,
                novac_transaction_id=str(self._txn_counter),
                status=status,
                amount_kobo=amount_kobo,
                raw_payload={
                    "status": True,
                    "message": "Transaction details retrieved successfully",
                    "data": {
                        "transactionReference": novac_reference,
                        "status": status.lower(),
                    },
                },
            )

    async def list_banks(self, country_code: str = "NG") -> list[BankInfo]:
        code = country_code.strip().upper()
        if code != "NG":
            return []
        return list(_DEFAULT_BANKS)

    async def verify_bank_account(
        self, bank_code: str, account_number: str, currency: str = "NGN"
    ) -> VerifiedBankAccount:
        async with self._lock:
            name = self.bank_accounts.get(
                (bank_code.strip(), account_number.strip()),
                "OAU CAMPUS VENDOR DEMO",
            )
            return VerifiedBankAccount(
                bank_code=bank_code.strip(),
                account_number=account_number.strip(),
                verified_account_name=name,
            )

    async def initiate_transfer(self, instruction: PayoutInstruction) -> TransferResult:
        async with self._lock:
            if self.fail_next_transfer:
                self.fail_next_transfer = False
                return TransferResult(
                    payout_reference=instruction.payout_reference,
                    success=False,
                    simulated_sandbox_fallback=False,
                    provider_status="failed",
                    message="Mock transfer rejected.",
                    raw_payload={"success": False, "message": "Mock transfer rejected."},
                )
            if instruction.payout_reference in self.transfers:
                return self.transfers[instruction.payout_reference]

            result = TransferResult(
                payout_reference=instruction.payout_reference,
                success=True,
                simulated_sandbox_fallback=False,
                provider_status="successful",
                message="Transfer successfully logged and Processing",
                raw_payload={
                    "success": True,
                    "data": {
                        "reference": instruction.payout_reference,
                        "status": "pending",
                    },
                },
            )
            self.transfers[instruction.payout_reference] = result
            return result

    async def initiate_refund(self, instruction: RefundInstruction) -> RefundResult:
        async with self._lock:
            if instruction.order_id in self.fail_refund_orders:
                return RefundResult(
                    supply_pool_id=instruction.supply_pool_id,
                    order_id=instruction.order_id,
                    refund_reference=instruction.refund_reference,
                    success=False,
                    simulated_sandbox_fallback=False,
                    provider_status="failed",
                    message="Mock refund failure for order.",
                    target_pool_status=instruction.target_pool_status,
                    raw_payload={"status": False, "message": "Mock refund failure."},
                )
            if instruction.refund_reference in self.refunds:
                return self.refunds[instruction.refund_reference]

            result = RefundResult(
                supply_pool_id=instruction.supply_pool_id,
                order_id=instruction.order_id,
                refund_reference=instruction.refund_reference,
                success=True,
                simulated_sandbox_fallback=False,
                provider_status="pending",
                message="Refund submitted and in progress",
                target_pool_status=instruction.target_pool_status,
                raw_payload={
                    "status": True,
                    "data": {
                        "refundReference": instruction.refund_reference,
                        "status": "pending",
                    },
                },
            )
            self.refunds[instruction.refund_reference] = result
            return result
