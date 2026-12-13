"""In-memory `FakePaymentDomainPort` for testing `payments/` without Postgres/SQLAlchemy."""

from __future__ import annotations

import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from payments.contracts import (
    AuthenticatedActor,
    CheckoutInitData,
    PaymentDomainPort,
    PayoutInstruction,
    RefundInstruction,
    RefundResult,
    TransferResult,
    VerifiedPaymentResult,
)
from payments.exceptions import PaymentError

_PICKUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _mask_ref(ref: str) -> str:
    if len(ref) <= 8:
        return "***"
    return f"{ref[:9]}***{ref[-4:]}"


class FakePaymentDomainPort:
    """Async-locked in-memory domain implementation matching `01-architecture.md` invariants."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._order_seq = 0
        self._ledger_seq = 0
        self.pools: dict[str, dict[str, Any]] = {}
        self.suppliers: dict[str, dict[str, Any]] = {}
        self.orders: dict[str, dict[str, Any]] = {}
        self.orders_by_ref: dict[str, str] = {}
        self.ledger_events: list[dict[str, Any]] = []
        self._ledger_keys: set[str] = set()

        self.seed_default_data()

    def seed_default_data(self) -> None:
        self.suppliers["sup_01"] = {
            "id": "sup_01",
            "user_id": "usr_supplier_01",
            "business_name": "Mama Tobi Wholesale Provisions",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "0123456789",
            "verified_account_name": "ADEYEMI TOBI GRACE",
            "status": "VERIFIED",
        }
        self.pools["pool_rice_01"] = {
            "id": "pool_rice_01",
            "supplier_id": "sup_01",
            "title": "50kg Mama Gold Rice Split (10kg / slot)",
            "pickup_location": "SUB Car Park (OAU Campus)",
            "pickup_window": "Ready within 24-48 hrs after pool fills",
            "slot_price_kobo": 1_250_000,
            "min_slots": 2,
            "max_slots": 3,
            "paid_slots": 0,
            "confirmed_slots": 0,
            "disputed_slots": 0,
            "status": "FUNDING",
            "payout_status": "NONE",
            "payout_reference": None,
            "payout_amount_kobo": 0,
        }

    def _append_ledger(
        self,
        *,
        supply_pool_id: str,
        slot_order_id: str | None,
        event_type: str,
        amount_kobo: int,
        external_ref: str,
        idempotency_key: str,
    ) -> None:
        if idempotency_key in self._ledger_keys:
            return
        self._ledger_keys.add(idempotency_key)
        self._ledger_seq += 1
        self.ledger_events.append(
            {
                "id": f"evt_{self._ledger_seq:03d}",
                "supply_pool_id": supply_pool_id,
                "slot_order_id": slot_order_id,
                "event_type": event_type,
                "amount_kobo": amount_kobo,
                "external_ref": _mask_ref(external_ref),
                "idempotency_key": idempotency_key,
                "created_at": _utc_now().isoformat(),
            }
        )

    def _generate_pickup_code(self, pool_id: str) -> str:
        existing = {
            o["pickup_code"]
            for o in self.orders.values()
            if o["supply_pool_id"] == pool_id and o.get("pickup_code")
        }
        while True:
            suffix = "".join(secrets.choice(_PICKUP_ALPHABET) for _ in range(4))
            code = f"OAU-{suffix}"
            if code not in existing:
                return code

    def _serialize_order(self, order: dict[str, Any]) -> dict[str, Any]:
        pool = self.pools[order["supply_pool_id"]]
        supplier = self.suppliers[pool["supplier_id"]]
        status = order["status"]
        pool_status = pool["status"]
        return {
            "id": order["id"],
            "supply_pool_id": order["supply_pool_id"],
            "pool_title": pool["title"],
            "pool_status": pool_status,
            "pickup_location": pool["pickup_location"],
            "pickup_window": pool["pickup_window"],
            "supplier_id": supplier["id"],
            "supplier_name": supplier["business_name"],
            "quantity": order["quantity"],
            "unit_price_kobo": order["unit_price_kobo"],
            "fee_kobo": order["fee_kobo"],
            "total_paid_kobo": order["total_paid_kobo"],
            "novac_reference": order["novac_reference"],
            "status": status,
            "pickup_code": order["pickup_code"],
            "paid_at": _iso(order["paid_at"]),
            "confirmed_at": _iso(order["confirmed_at"]),
            "allowed_actions": {
                "can_report_dispute": status == "PAID_IN_ESCROW",
                "can_rate_supplier": (
                    status == "CONFIRMED_RECEIVED"
                    or (pool_status == "DEFAULTED_REFUNDED" and order["paid_at"] is not None)
                ),
            },
        }

    async def reserve_slot_for_checkout(
        self, actor: AuthenticatedActor, supply_pool_id: str, quantity: int
    ) -> CheckoutInitData:
        async with self._lock:
            pool = self.pools.get(supply_pool_id)
            if pool is None:
                raise PaymentError("Supply pool not found.", code="NOT_FOUND", status_code=404)
            if pool["status"] not in ("FUNDING", "ESCROWED_LOCKED"):
                raise PaymentError(
                    "Supply pool is no longer accepting payments.",
                    code="POOL_NOT_JOINABLE",
                    status_code=409,
                )

            now = _utc_now()
            active_holds = sum(
                o["quantity"]
                for o in self.orders.values()
                if o["supply_pool_id"] == supply_pool_id
                and o["status"] == "PENDING_PAYMENT"
                and o["hold_expires_at"] > now
            )
            if pool["paid_slots"] + active_holds + quantity > pool["max_slots"]:
                raise PaymentError(
                    "Not enough remaining slots in this pool.",
                    code="POOL_FULL",
                    status_code=409,
                )

            unit_price_kobo = int(pool["slot_price_kobo"])
            principal_kobo = unit_price_kobo * quantity
            fee_kobo = max(10_000, (principal_kobo * 2) // 100)
            total_paid_kobo = principal_kobo + fee_kobo

            self._order_seq += 1
            order_id = f"ord_{self._order_seq:04d}"
            rand_hex = secrets.token_hex(5).upper()
            novac_reference = f"OAU-POOL-{self._order_seq:04d}-{rand_hex}"

            self.orders[order_id] = {
                "id": order_id,
                "supply_pool_id": supply_pool_id,
                "student_id": actor.user_id,
                "quantity": quantity,
                "unit_price_kobo": unit_price_kobo,
                "fee_kobo": fee_kobo,
                "total_paid_kobo": total_paid_kobo,
                "novac_reference": novac_reference,
                "novac_transaction_id": None,
                "status": "PENDING_PAYMENT",
                "pickup_code": None,
                "refund_reference": None,
                "hold_expires_at": now + timedelta(minutes=15),
                "paid_at": None,
                "confirmed_at": None,
                "refunded_at": None,
            }
            self.orders_by_ref[novac_reference] = order_id

            parts = actor.full_name.strip().split(" ", 1)
            first_name = parts[0] if parts and parts[0] else "Student"
            last_name = parts[1] if len(parts) > 1 and parts[1] else "OAU"

            return CheckoutInitData(
                order_id=order_id,
                novac_reference=novac_reference,
                principal_kobo=principal_kobo,
                fee_kobo=fee_kobo,
                total_paid_kobo=total_paid_kobo,
                currency="NGN",
                customer_email=actor.email,
                customer_first_name=first_name,
                customer_last_name=last_name,
                pool_title=pool["title"],
                redirect_url="https://app.example.com/payment/callback",
            )

    async def release_failed_checkout_hold(self, order_id: str, reason: str) -> None:
        async with self._lock:
            order = self.orders.get(order_id)
            if order is not None and order["status"] == "PENDING_PAYMENT":
                order["status"] = "EXPIRED_UNPAID"

    async def mark_payment_verified(
        self,
        result: VerifiedPaymentResult,
        actor: AuthenticatedActor | None = None,
    ) -> tuple[dict[str, Any], RefundInstruction | None]:
        async with self._lock:
            order_id = self.orders_by_ref.get(result.novac_reference)
            if order_id is None:
                raise PaymentError("Order not found.", code="NOT_FOUND", status_code=404)
            order = self.orders[order_id]

            if actor is not None:
                if order["student_id"] != actor.user_id and actor.role != "ADMIN":
                    raise PaymentError(
                        "You are not authorized to access this order.",
                        code="FORBIDDEN",
                        status_code=403,
                    )

            if result.status == "PENDING":
                return self._serialize_order(order), None

            if result.status == "FAILED":
                return self._serialize_order(order), None

            # Mandatory amount assertion BEFORE state transition
            if result.amount_kobo != order["total_paid_kobo"]:
                self._append_ledger(
                    supply_pool_id=order["supply_pool_id"],
                    slot_order_id=order["id"],
                    event_type="AMOUNT_MISMATCH",
                    amount_kobo=result.amount_kobo,
                    external_ref=result.novac_reference,
                    idempotency_key=f"mismatch:{result.novac_reference}:{result.amount_kobo}",
                )
                raise PaymentError(
                    "Verified payment amount does not match order total.",
                    code="NOVAC_API_ERROR",
                    status_code=400,
                )

            # Idempotent atomic transition: only PENDING_PAYMENT transitions once
            if order["status"] != "PENDING_PAYMENT":
                return self._serialize_order(order), None

            pool = self.pools[order["supply_pool_id"]]
            if pool["paid_slots"] + order["quantity"] <= pool["max_slots"]:
                order["status"] = "PAID_IN_ESCROW"
                order["paid_at"] = _utc_now()
                order["novac_transaction_id"] = result.novac_transaction_id
                order["pickup_code"] = self._generate_pickup_code(pool["id"])

                pool["paid_slots"] += order["quantity"]
                if pool["paid_slots"] >= pool["min_slots"] and pool["status"] == "FUNDING":
                    pool["status"] = "ESCROWED_LOCKED"

                self._append_ledger(
                    supply_pool_id=pool["id"],
                    slot_order_id=order["id"],
                    event_type="CREDIT_ESCROW",
                    amount_kobo=order["total_paid_kobo"],
                    external_ref=result.novac_reference,
                    idempotency_key=f"credit:{result.novac_reference}",
                )
                return self._serialize_order(order), None

            # Late overbooked payment -> transition and return immediate refund instruction
            refund_ref = f"RF-{order['id'][:12]}"
            order["status"] = "OVERBOOKED_REFUND_PENDING"
            order["paid_at"] = _utc_now()
            order["novac_transaction_id"] = result.novac_transaction_id
            order["refund_reference"] = refund_ref
            self._append_ledger(
                supply_pool_id=pool["id"],
                slot_order_id=order["id"],
                event_type="OVERBOOK_REFUND",
                amount_kobo=order["total_paid_kobo"],
                external_ref=refund_ref,
                idempotency_key=f"overbook:{order['id']}",
            )
            refund_instr = RefundInstruction(
                supply_pool_id=pool["id"],
                order_id=order["id"],
                refund_reference=refund_ref,
                novac_reference=order["novac_reference"],
                novac_transaction_id=result.novac_transaction_id,
                amount_kobo=order["total_paid_kobo"],
                reason="Pool filled while payment was in flight (automatic overbook refund).",
                target_pool_status=None,
            )
            return self._serialize_order(order), refund_instr

    async def prepare_pool_payout(
        self, supply_pool_id: str, actor: AuthenticatedActor
    ) -> PayoutInstruction:
        async with self._lock:
            pool = self.pools.get(supply_pool_id)
            if pool is None:
                raise PaymentError("Supply pool not found.", code="NOT_FOUND", status_code=404)
            supplier = self.suppliers[pool["supplier_id"]]
            is_admin = actor.role == "ADMIN"
            is_owner = (
                actor.supplier_id == supplier["id"]
                and actor.supplier_status == "VERIFIED"
            )
            if not (is_admin or is_owner):
                raise PaymentError("Forbidden.", code="FORBIDDEN", status_code=403)

            if pool["status"] not in ("READY_FOR_PICKUP", "DISPUTED") or (
                pool["status"] == "DISPUTED" and not is_admin
            ):
                raise PaymentError(
                    "Pool is not in a payout-eligible state.",
                    code="PAYOUT_NOT_ELIGIBLE",
                    status_code=409,
                )
            if pool["payout_status"] not in ("NONE", "FAILED_RETRYABLE"):
                raise PaymentError(
                    "Payout is already in progress or succeeded.",
                    code="PAYOUT_NOT_ELIGIBLE",
                    status_code=409,
                )

            paid_slots = pool["paid_slots"]
            confirmed_slots = pool["confirmed_slots"]
            if not is_admin:
                threshold = 1.0 if paid_slots <= 2 else 0.70
                if paid_slots == 0 or (confirmed_slots / paid_slots) < threshold or pool["disputed_slots"] > 0:
                    raise PaymentError(
                        "Confirmed pickup threshold not yet met.",
                        code="PAYOUT_NOT_ELIGIBLE",
                        status_code=409,
                    )

            amount_kobo = sum(
                o["unit_price_kobo"] * o["quantity"]
                for o in self.orders.values()
                if o["supply_pool_id"] == supply_pool_id
                and (
                    o["status"] == "CONFIRMED_RECEIVED"
                    or (is_admin and o["status"] in ("PAID_IN_ESCROW", "DISPUTED"))
                )
            )
            if amount_kobo <= 0:
                raise PaymentError("No eligible escrow balance to release.", code="PAYOUT_NOT_ELIGIBLE", status_code=409)

            payout_ref = pool["payout_reference"] or f"PO-{supply_pool_id[:12]}"
            pool["payout_status"] = "IN_PROGRESS"
            pool["payout_reference"] = payout_ref
            pool["payout_amount_kobo"] = amount_kobo

            return PayoutInstruction(
                supply_pool_id=supply_pool_id,
                payout_reference=payout_ref,
                amount_kobo=amount_kobo,
                currency="NGN",
                bank_code=supplier["bank_code"],
                bank_name=supplier["bank_name"],
                account_number=supplier["account_number"],
                account_name=supplier["verified_account_name"],
                narration=f"OAU Bulk Buy Settlement {supply_pool_id[:12]}",
            )

    async def record_payout_result(
        self, supply_pool_id: str, result: TransferResult
    ) -> dict[str, Any]:
        async with self._lock:
            pool = self.pools.get(supply_pool_id)
            if pool is None:
                raise PaymentError("Supply pool not found.", code="NOT_FOUND", status_code=404)
            if result.success:
                pool["payout_status"] = "SUCCEEDED"
                pool["status"] = "SETTLED"
                self._append_ledger(
                    supply_pool_id=supply_pool_id,
                    slot_order_id=None,
                    event_type="PAYOUT_SUPPLIER",
                    amount_kobo=pool["payout_amount_kobo"],
                    external_ref=result.payout_reference,
                    idempotency_key=f"payout:{result.payout_reference}",
                )
            else:
                pool["payout_status"] = "FAILED_RETRYABLE"

            return {
                "supply_pool_id": supply_pool_id,
                "payout_reference": result.payout_reference,
                "payout_status": pool["payout_status"],
                "pool_status": pool["status"],
                "simulated_sandbox_fallback": result.simulated_sandbox_fallback,
            }

    async def prepare_pool_refunds(
        self,
        supply_pool_id: str,
        reason: str,
        actor: AuthenticatedActor,
        target_pool_status: Literal["EXPIRED_REFUNDED", "DEFAULTED_REFUNDED"] = "EXPIRED_REFUNDED",
    ) -> list[RefundInstruction]:
        async with self._lock:
            if actor.role != "ADMIN":
                raise PaymentError("Admin access required.", code="FORBIDDEN", status_code=403)
            pool = self.pools.get(supply_pool_id)
            if pool is None:
                raise PaymentError("Supply pool not found.", code="NOT_FOUND", status_code=404)

            instructions: list[RefundInstruction] = []
            for order in self.orders.values():
                if order["supply_pool_id"] != supply_pool_id:
                    continue
                if order["status"] in ("PAID_IN_ESCROW", "DISPUTED", "REFUND_PENDING"):
                    order["status"] = "REFUND_PENDING"
                    order["refund_reference"] = order["refund_reference"] or f"RF-{order['id'][:12]}"
                    instructions.append(
                        RefundInstruction(
                            supply_pool_id=supply_pool_id,
                            order_id=order["id"],
                            refund_reference=order["refund_reference"],
                            novac_reference=order["novac_reference"],
                            novac_transaction_id=order["novac_transaction_id"],
                            amount_kobo=order["total_paid_kobo"],
                            reason=reason,
                            target_pool_status=target_pool_status,
                        )
                    )
            return instructions

    async def record_refund_result(self, result: RefundResult) -> dict[str, Any]:
        async with self._lock:
            order = self.orders.get(result.order_id)
            if order is None:
                raise PaymentError("Order not found.", code="NOT_FOUND", status_code=404)
            pool = self.pools[result.supply_pool_id]

            if result.success:
                order["status"] = "REFUNDED"
                order["refunded_at"] = _utc_now()
                self._append_ledger(
                    supply_pool_id=result.supply_pool_id,
                    slot_order_id=order["id"],
                    event_type="REFUND_BUYER",
                    amount_kobo=order["total_paid_kobo"],
                    external_ref=result.refund_reference,
                    idempotency_key=f"refund:{order['id']}",
                )

            remaining = sum(
                1
                for o in self.orders.values()
                if o["supply_pool_id"] == result.supply_pool_id
                and o["status"] in ("PAID_IN_ESCROW", "DISPUTED", "REFUND_PENDING")
            )
            if remaining == 0 and result.target_pool_status is not None:
                pool["status"] = result.target_pool_status

            return self._serialize_order(order)


assert isinstance(FakePaymentDomainPort(), PaymentDomainPort)
