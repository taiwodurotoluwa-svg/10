"""SQLAlchemy implementation of `payments.contracts.PaymentDomainPort` (Post-Audit B2-B4, M2, M7-M8, m2 hardened)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.config import Settings
from backend.errors import AppError
from backend.models import SlotOrder, Supplier, SupplyPool, new_id
from backend.schemas import compute_fee_kobo, split_full_name
from backend.services.escrow import (
    generate_pickup_code,
    is_payout_threshold_met,
    record_ledger_event_idempotent,
    serialize_slot_order,
)
from payments.contracts import (
    AuthenticatedActor,
    CheckoutInitData,
    PayoutInstruction,
    RefundInstruction,
    RefundResult,
    TransferResult,
    VerifiedPaymentResult,
)


def _make_novac_reference(pool_id: str) -> str:
    """Generate unique 16-50 char checkout reference before calling Novac."""
    pool_tag = pool_id.replace("-", "")[:6].upper()
    rand_hex = secrets.token_hex(5).upper()
    return f"OAU-{pool_tag}-{rand_hex}"


def _make_payout_reference(pool_id: str) -> str:
    """Deterministic single-tranche payout reference (10-50 chars)."""
    return f"PO-{pool_id.replace('-', '')[:12].upper()}"


def _make_refund_reference(order_id: str) -> str:
    """Deterministic per-order refund reference (10-50 chars)."""
    return f"RF-{order_id.replace('-', '')[:12].upper()}"


class SQLAlchemyPaymentBridge:
    """Implements `PaymentDomainPort` with atomic SQL guards and zero circular imports."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings

    async def reserve_slot_for_checkout(
        self, actor: AuthenticatedActor, supply_pool_id: str, quantity: int
    ) -> CheckoutInitData:
        if quantity < 1:
            raise AppError("BAD_REQUEST", "Quantity must be at least 1.", status_code=400)

        now = datetime.now(timezone.utc)
        async with self._session_factory() as db:
            # First expire any stale holds on this pool so capacity stays accurate
            await db.execute(
                update(SlotOrder)
                .where(
                    SlotOrder.supply_pool_id == supply_pool_id,
                    SlotOrder.status == "PENDING_PAYMENT",
                    SlotOrder.hold_expires_at <= now,
                )
                .values(status="EXPIRED_UNPAID")
            )

            pool_stmt = select(SupplyPool).where(SupplyPool.id == supply_pool_id)
            if db.bind and db.bind.dialect.name == "postgresql":
                pool_stmt = pool_stmt.with_for_update()
            pool_res = await db.execute(pool_stmt)
            pool = pool_res.scalar_one_or_none()
            if pool is None:
                raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

            # M8: Prevent STUDENT_VENDOR self-purchase & rating farming
            if actor.supplier_id is not None and actor.supplier_id == pool.supplier_id:
                raise AppError(
                    "FORBIDDEN",
                    "Suppliers cannot purchase slots in their own supply pool.",
                    status_code=403,
                )

            deadline = pool.funding_deadline
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            if pool.status not in ("FUNDING", "ESCROWED_LOCKED") or deadline <= now:
                raise AppError(
                    "POOL_NOT_JOINABLE",
                    "This supply pool is no longer accepting new payments.",
                    status_code=409,
                )

            pending_res = await db.execute(
                select(func.coalesce(func.sum(SlotOrder.quantity), 0)).where(
                    SlotOrder.supply_pool_id == pool.id,
                    SlotOrder.status == "PENDING_PAYMENT",
                    SlotOrder.hold_expires_at > now,
                )
            )
            active_pending_qty = int(pending_res.scalar_one() or 0)

            if pool.paid_slots + active_pending_qty + quantity > pool.max_slots:
                raise AppError(
                    "POOL_FULL",
                    "Not enough slots remaining in this pool (others may be completing checkout).",
                    status_code=409,
                )

            principal_kobo = pool.slot_price_kobo * quantity
            fee_kobo = compute_fee_kobo(pool.slot_price_kobo, quantity)
            total_paid_kobo = principal_kobo + fee_kobo
            order_id = new_id()
            novac_ref = _make_novac_reference(pool.id)

            order = SlotOrder(
                id=order_id,
                supply_pool_id=pool.id,
                student_id=actor.user_id,
                quantity=quantity,
                unit_price_kobo=pool.slot_price_kobo,
                fee_kobo=fee_kobo,
                total_paid_kobo=total_paid_kobo,
                novac_reference=novac_ref,
                status="PENDING_PAYMENT",
                hold_expires_at=now + timedelta(minutes=15),
            )
            db.add(order)
            await db.commit()

            first_name, last_name = split_full_name(actor.full_name)
            clean_redirect = f"{self._settings.FRONTEND_URL.rstrip('/')}/payment/callback"
            return CheckoutInitData(
                order_id=order_id,
                novac_reference=novac_ref,
                principal_kobo=principal_kobo,
                fee_kobo=fee_kobo,
                total_paid_kobo=total_paid_kobo,
                currency="NGN",
                customer_email=actor.email,
                customer_first_name=first_name,
                customer_last_name=last_name,
                pool_title=pool.title,
                redirect_url=clean_redirect,
            )

    async def release_failed_checkout_hold(self, order_id: str, reason: str) -> None:
        """F2 fix: release 15-min hold immediately if Novac initiate_checkout fails."""
        async with self._session_factory() as db:
            await db.execute(
                update(SlotOrder)
                .where(
                    SlotOrder.id == order_id,
                    SlotOrder.status == "PENDING_PAYMENT",
                )
                .values(status="EXPIRED_UNPAID")
            )
            await db.commit()

    async def mark_payment_verified(
        self,
        result: VerifiedPaymentResult,
        actor: AuthenticatedActor | None = None,
    ) -> tuple[dict[str, Any], RefundInstruction | None]:
        """F1 + F4 + B2 + M7 atomic payment confirmation & late-payment auto-refund."""
        now = datetime.now(timezone.utc)
        async with self._session_factory() as db:
            ord_res = await db.execute(
                select(SlotOrder).where(SlotOrder.novac_reference == result.novac_reference)
            )
            order = ord_res.scalar_one_or_none()
            if order is None:
                raise AppError("NOT_FOUND", "Payment order reference not found.", status_code=404)

            # F1: Ownership check on authenticated /verify/{ref} calls (webhooks pass actor=None)
            if actor is not None and order.student_id != actor.user_id and actor.role != "ADMIN":
                raise AppError(
                    "FORBIDDEN",
                    "You do not have permission to view or verify this payment order.",
                    status_code=403,
                )

            if result.status == "PENDING":
                payload = await serialize_slot_order(
                    db, order, include_pickup_code=(actor is not None)
                )
                return payload, None

            if result.status == "FAILED":
                if order.status == "PENDING_PAYMENT":
                    await db.execute(
                        update(SlotOrder)
                        .where(
                            SlotOrder.id == order.id,
                            SlotOrder.status == "PENDING_PAYMENT",
                        )
                        .values(status="EXPIRED_UNPAID")
                    )
                    await db.commit()
                    await db.refresh(order)
                payload = await serialize_slot_order(
                    db, order, include_pickup_code=(actor is not None)
                )
                return payload, None

            # result.status == "SUCCESS"
            # F4: Mandatory amount equality assertion before touching escrow!
            if result.amount_kobo != order.total_paid_kobo:
                await record_ledger_event_idempotent(
                    db,
                    supply_pool_id=order.supply_pool_id,
                    slot_order_id=order.id,
                    event_type="AMOUNT_MISMATCH",
                    amount_kobo=result.amount_kobo,
                    external_ref=order.novac_reference,
                    idempotency_key=f"mismatch:{order.novac_reference}:{result.amount_kobo}",
                    metadata={
                        "expected_kobo": order.total_paid_kobo,
                        "received_kobo": result.amount_kobo,
                    },
                )
                await db.commit()
                raise AppError(
                    "NOVAC_API_ERROR",
                    "Verified payment amount does not match expected order total.",
                    status_code=400,
                )

            # B2 + M7: Claim PENDING_PAYMENT OR EXPIRED_UNPAID (so late bank/USSD payments
            # after the 15-min hold either get a slot or trigger automatic Novac refund!).
            # Normalize empty txn_id to None and isolate pickup-code collisions via savepoint.
            clean_txn_id = (result.novac_transaction_id or "").strip() or None
            rowcount = 0
            claimed = False
            for _ in range(5):
                candidate_code = generate_pickup_code()
                try:
                    async with db.begin_nested():
                        upd_res = await db.execute(
                            update(SlotOrder)
                            .where(
                                SlotOrder.novac_reference == result.novac_reference,
                                SlotOrder.status.in_(("PENDING_PAYMENT", "EXPIRED_UNPAID")),
                            )
                            .values(
                                status="PAID_IN_ESCROW",
                                paid_at=now,
                                novac_transaction_id=clean_txn_id,
                                pickup_code=candidate_code,
                            )
                        )
                        rowcount = int(upd_res.rowcount or 0)
                    claimed = True
                    break
                except IntegrityError:
                    continue

            if not claimed:
                raise AppError(
                    "INTERNAL_ERROR",
                    "Failed to finalize verified payment due to uniqueness conflict.",
                    status_code=500,
                )

            if rowcount == 0:
                # Already processed by concurrent webhook/callback — idempotent no-op!
                await db.refresh(order)
                payload = await serialize_slot_order(
                    db, order, include_pickup_code=(actor is not None)
                )
                return payload, None

            # Blocker 2: Atomic conditional increment on SupplyPool (overbook protection!)
            pool_upd = await db.execute(
                update(SupplyPool)
                .where(
                    SupplyPool.id == order.supply_pool_id,
                    SupplyPool.status.in_(("FUNDING", "ESCROWED_LOCKED")),
                    (SupplyPool.paid_slots + order.quantity) <= SupplyPool.max_slots,
                )
                .values(
                    paid_slots=SupplyPool.paid_slots + order.quantity,
                    status=case(
                        (
                            (SupplyPool.paid_slots + order.quantity >= SupplyPool.min_slots)
                            & (SupplyPool.status == "FUNDING"),
                            "ESCROWED_LOCKED",
                        ),
                        else_=SupplyPool.status,
                    ),
                )
            )

            if int(pool_upd.rowcount or 0) == 1:
                principal_kobo = order.unit_price_kobo * order.quantity
                await record_ledger_event_idempotent(
                    db,
                    supply_pool_id=order.supply_pool_id,
                    slot_order_id=order.id,
                    event_type="CREDIT_ESCROW",
                    amount_kobo=principal_kobo,
                    external_ref=order.novac_reference,
                    idempotency_key=f"credit:{order.novac_reference}",
                    metadata={"quantity": order.quantity, "fee_kobo": order.fee_kobo},
                )
                await db.commit()
                await db.refresh(order)
                payload = await serialize_slot_order(
                    db, order, include_pickup_code=(actor is not None)
                )
                return payload, None

            # Pool filled or expired before late payment settled -> automatic Novac refund!
            refund_ref = _make_refund_reference(order.id)
            await db.execute(
                update(SlotOrder)
                .where(SlotOrder.id == order.id)
                .values(
                    status="OVERBOOKED_REFUND_PENDING",
                    pickup_code=None,
                    refund_reference=refund_ref,
                )
            )
            await db.commit()
            await db.refresh(order)

            refund_instr = RefundInstruction(
                supply_pool_id=order.supply_pool_id,
                order_id=order.id,
                refund_reference=refund_ref,
                novac_reference=order.novac_reference,
                novac_transaction_id=order.novac_transaction_id,
                amount_kobo=order.total_paid_kobo,
                reason="Pool filled or closed before late checkout payment settled; auto-refunding.",
                target_pool_status=None,
            )
            payload = await serialize_slot_order(db, order, include_pickup_code=False)
            return payload, refund_instr

    async def prepare_pool_payout(
        self, supply_pool_id: str, actor: AuthenticatedActor
    ) -> PayoutInstruction:
        """B3 + B4 + F3: Single-tranche retry-safe full-principal payout lock."""
        async with self._session_factory() as db:
            pool = await db.get(SupplyPool, supply_pool_id)
            if pool is None:
                raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

            supplier = await db.get(Supplier, pool.supplier_id)
            if supplier is None:
                raise AppError("NOT_FOUND", "Pool supplier record not found.", status_code=404)

            is_admin = actor.role == "ADMIN"
            is_owning_verified_supplier = (
                actor.supplier_id is not None
                and actor.supplier_id == pool.supplier_id
                and actor.supplier_status == "VERIFIED"
            )

            if pool.status == "READY_FOR_PICKUP":
                if not (is_admin or is_owning_verified_supplier):
                    raise AppError(
                        "FORBIDDEN",
                        "Only the owning verified supplier or Admin can release payout.",
                        status_code=403,
                    )
                if not is_payout_threshold_met(pool):
                    raise AppError(
                        "PAYOUT_NOT_ELIGIBLE",
                        "Pickup confirmation threshold not met or active disputes exist.",
                        status_code=409,
                    )
                # B3: Single-tranche settlement releases full pool principal once >=70% confirmed & 0 disputes
                eligible_statuses = ("PAID_IN_ESCROW", "CONFIRMED_RECEIVED")
            elif pool.status == "DISPUTED":
                if not is_admin:
                    raise AppError(
                        "FORBIDDEN",
                        "Payout is frozen due to an active dispute; only Admin may resolve.",
                        status_code=403,
                    )
                eligible_statuses = ("PAID_IN_ESCROW", "CONFIRMED_RECEIVED", "DISPUTED")
            else:
                raise AppError(
                    "PAYOUT_NOT_ELIGIBLE",
                    f"Pool in status {pool.status} is not eligible for payout.",
                    status_code=409,
                )

            amt_res = await db.execute(
                select(func.coalesce(func.sum(SlotOrder.unit_price_kobo * SlotOrder.quantity), 0))
                .where(
                    SlotOrder.supply_pool_id == pool.id,
                    SlotOrder.status.in_(eligible_statuses),
                )
            )
            payout_amount_kobo = int(amt_res.scalar_one() or 0)
            if payout_amount_kobo <= 0:
                raise AppError(
                    "PAYOUT_NOT_ELIGIBLE",
                    "No escrowed principal balance available to release.",
                    status_code=409,
                )

            candidate_ref = _make_payout_reference(pool.id)

            # B4: Lock strictly on checked pool.status (+ disputed_slots == 0 for READY_FOR_PICKUP)
            lock_where = [
                SupplyPool.id == pool.id,
                SupplyPool.status == pool.status,
                SupplyPool.payout_status.in_(("NONE", "FAILED_RETRYABLE")),
            ]
            if pool.status == "READY_FOR_PICKUP":
                lock_where.append(SupplyPool.disputed_slots == 0)

            lock_res = await db.execute(
                update(SupplyPool)
                .where(*lock_where)
                .values(
                    payout_status="IN_PROGRESS",
                    payout_reference=func.coalesce(SupplyPool.payout_reference, candidate_ref),
                    payout_amount_kobo=payout_amount_kobo,
                )
            )
            if int(lock_res.rowcount or 0) == 0:
                raise AppError(
                    "PAYOUT_NOT_ELIGIBLE",
                    "Payout is already in progress, disputed, or already settled.",
                    status_code=409,
                )
            await db.commit()
            await db.refresh(pool)

            return PayoutInstruction(
                supply_pool_id=pool.id,
                payout_reference=pool.payout_reference or candidate_ref,
                amount_kobo=payout_amount_kobo,
                currency="NGN",
                bank_code=supplier.bank_code,
                bank_name=supplier.bank_name,
                account_number=supplier.account_number,
                account_name=supplier.verified_account_name,
                narration=f"OAU BulkBuy escrow payout: {pool.title[:60]}",
            )

    async def record_payout_result(
        self, supply_pool_id: str, result: TransferResult
    ) -> dict[str, Any]:
        """B3 + F3 + m2: Finalize SETTLED/SUCCEEDED + sync confirmed_slots, or mark FAILED_RETRYABLE."""
        now = datetime.now(timezone.utc)
        async with self._session_factory() as db:
            pool = await db.get(SupplyPool, supply_pool_id)
            if pool is None:
                raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

            if result.success:
                pool.status = "SETTLED"
                pool.payout_status = "SUCCEEDED"
                pool.disputed_slots = 0
                pool.confirmed_slots = pool.paid_slots
                await db.execute(
                    update(SlotOrder)
                    .where(
                        SlotOrder.supply_pool_id == pool.id,
                        SlotOrder.status.in_(("PAID_IN_ESCROW", "DISPUTED")),
                    )
                    .values(status="CONFIRMED_RECEIVED", confirmed_at=now)
                )
                await record_ledger_event_idempotent(
                    db,
                    supply_pool_id=pool.id,
                    slot_order_id=None,
                    event_type="PAYOUT_SUPPLIER",
                    amount_kobo=pool.payout_amount_kobo,
                    external_ref=result.payout_reference,
                    idempotency_key=f"payout:{result.payout_reference}",
                    metadata={
                        "provider_status": result.provider_status,
                        "simulated_sandbox_fallback": result.simulated_sandbox_fallback,
                    },
                )
            else:
                pool.payout_status = "FAILED_RETRYABLE"

            await db.commit()
            return {
                "supply_pool_id": pool.id,
                "payout_reference": result.payout_reference,
                "payout_status": pool.payout_status,
                "pool_status": pool.status,
                "payout_amount_kobo": pool.payout_amount_kobo,
                "simulated_sandbox_fallback": result.simulated_sandbox_fallback,
                "message": result.message,
            }

    async def prepare_pool_refunds(
        self,
        supply_pool_id: str,
        reason: str,
        actor: AuthenticatedActor,
        target_pool_status: Literal["EXPIRED_REFUNDED", "DEFAULTED_REFUNDED"] = "EXPIRED_REFUNDED",
    ) -> list[RefundInstruction]:
        """B4 + F9 + m2: Block refund during active payout; converge pending & overbooked refunds."""
        if actor.role != "ADMIN":
            raise AppError("FORBIDDEN", "Only Admin can trigger batch pool refunds.", status_code=403)

        async with self._session_factory() as db:
            pool = await db.get(SupplyPool, supply_pool_id)
            if pool is None:
                raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

            # B4: Reject pool refunds if payout is IN_PROGRESS or SUCCEEDED (prevents double-spend!)
            if pool.status == "SETTLED" or pool.payout_status in ("IN_PROGRESS", "SUCCEEDED"):
                # m2: Still allow retrying orphaned OVERBOOKED_REFUND_PENDING orders independently
                overbook_res = await db.execute(
                    select(SlotOrder).where(
                        SlotOrder.supply_pool_id == pool.id,
                        SlotOrder.status == "OVERBOOKED_REFUND_PENDING",
                    )
                )
                overbooked = overbook_res.scalars().all()
                if not overbooked:
                    raise AppError(
                        "PAYOUT_NOT_ELIGIBLE",
                        "Cannot refund a pool while payout is in progress or already settled.",
                        status_code=409,
                    )
                return [
                    RefundInstruction(
                        supply_pool_id=pool.id,
                        order_id=o.id,
                        refund_reference=o.refund_reference or _make_refund_reference(o.id),
                        novac_reference=o.novac_reference,
                        novac_transaction_id=o.novac_transaction_id,
                        amount_kobo=o.total_paid_kobo,
                        reason=reason,
                        target_pool_status=None,
                    )
                    for o in overbooked
                ]

            ord_res = await db.execute(
                select(SlotOrder).where(
                    SlotOrder.supply_pool_id == pool.id,
                    SlotOrder.status.in_(
                        ("PAID_IN_ESCROW", "DISPUTED", "REFUND_PENDING", "OVERBOOKED_REFUND_PENDING")
                    ),
                )
            )
            orders = ord_res.scalars().all()

            if not orders:
                pool.status = target_pool_status
                pool.disputed_slots = 0
                await db.commit()
                return []

            instructions: list[RefundInstruction] = []
            for order in orders:
                if not order.refund_reference:
                    order.refund_reference = _make_refund_reference(order.id)
                is_overbook = order.status == "OVERBOOKED_REFUND_PENDING"
                if order.status in ("PAID_IN_ESCROW", "DISPUTED"):
                    order.status = "REFUND_PENDING"
                instructions.append(
                    RefundInstruction(
                        supply_pool_id=pool.id,
                        order_id=order.id,
                        refund_reference=order.refund_reference,
                        novac_reference=order.novac_reference,
                        novac_transaction_id=order.novac_transaction_id,
                        amount_kobo=order.total_paid_kobo,
                        reason=reason,
                        target_pool_status=None if is_overbook else target_pool_status,
                    )
                )

            await db.commit()
            return instructions

    async def record_refund_result(self, result: RefundResult) -> dict[str, Any]:
        """F2 + F9 + M2: Idempotent per-order refund recording and batch convergence."""
        now = datetime.now(timezone.utc)
        async with self._session_factory() as db:
            order = await db.get(SlotOrder, result.order_id)
            if order is None:
                raise AppError("NOT_FOUND", "Order not found for refund recording.", status_code=404)

            pool = await db.get(SupplyPool, order.supply_pool_id)

            # M2: Do not overwrite refunded_at or re-classify an already-REFUNDED order
            if result.success and order.status != "REFUNDED":
                was_overbook = order.status == "OVERBOOKED_REFUND_PENDING"
                order.status = "REFUNDED"
                order.refunded_at = now
                order.pickup_code = None
                await record_ledger_event_idempotent(
                    db,
                    supply_pool_id=order.supply_pool_id,
                    slot_order_id=order.id,
                    event_type="OVERBOOK_REFUND" if was_overbook else "REFUND_BUYER",
                    amount_kobo=order.total_paid_kobo,
                    external_ref=result.refund_reference,
                    idempotency_key=f"refund:{result.refund_reference}",
                    metadata={
                        "provider_status": result.provider_status,
                        "simulated_sandbox_fallback": result.simulated_sandbox_fallback,
                    },
                )
            await db.flush()

            if pool is not None and result.target_pool_status is not None:
                rem_res = await db.execute(
                    select(func.count(SlotOrder.id)).where(
                        SlotOrder.supply_pool_id == pool.id,
                        SlotOrder.status.in_(("PAID_IN_ESCROW", "DISPUTED", "REFUND_PENDING")),
                    )
                )
                remaining = int(rem_res.scalar_one() or 0)
                if remaining == 0:
                    pool.status = result.target_pool_status
                    pool.disputed_slots = 0

            await db.commit()
            await db.refresh(order)
            return await serialize_slot_order(db, order, include_pickup_code=False)
