"""Escrow serializers, pickup-code generator, actor-scoped `allowed_actions`, and hardened orchestration."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.models import (
    BannedIdentifier,
    EscrowLedgerEvent,
    SlotOrder,
    Supplier,
    SupplierRating,
    SupplyPool,
    User,
    new_id,
)
from backend.schemas import compute_fee_kobo, iso_utc, mask_external_ref, normalize_ng_phone
from payments.contracts import (
    AuthenticatedActor,
    NovacGatewayPort,
    PaymentDomainPort,
    RefundResult,
    TransferResult,
)
from payments.exceptions import NovacApiError

# Omits ambiguous 0/O/1/I characters (MINOR 8)
_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def generate_pickup_code() -> str:
    """Generate a 6-char readable pickup code (e.g. `OAU-7K4M`)."""
    suffix = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    return f"OAU-{suffix}"


def is_payout_threshold_met(pool: SupplyPool) -> bool:
    """Single-tranche release rule: >=70% confirmed (or 100% if <=2 paid slots) & 0 disputes."""
    if pool.paid_slots <= 0 or pool.disputed_slots > 0:
        return False
    if pool.paid_slots <= 2:
        return pool.confirmed_slots >= pool.paid_slots
    return (pool.confirmed_slots * 100) >= (pool.paid_slots * 70)


def can_rate_order(order: SlotOrder, pool_status: str, already_rated: bool) -> bool:
    """Tightened F12 rating guard: paid & confirmed OR paid on supplier-defaulted pool."""
    if already_rated:
        return False
    if order.status == "CONFIRMED_RECEIVED":
        return True
    if pool_status == "DEFAULTED_REFUNDED" and order.paid_at is not None:
        return True
    return False


async def build_supplier_summary(
    db: AsyncSession, supplier: Supplier, *, include_details: bool = False
) -> dict[str, Any]:
    """Compute live supplier metrics from SQL (units sold, students served, fulfillment %, rating)."""
    rating_res = await db.execute(
        select(
            func.coalesce(func.avg(SupplierRating.stars), 0.0),
            func.count(SupplierRating.id),
        ).where(SupplierRating.supplier_id == supplier.id)
    )
    avg_raw, reviews_count = rating_res.one()
    avg_rating = round(float(avg_raw), 2) if reviews_count else 0.0

    pool_res = await db.execute(
        select(SupplyPool.status, func.count(SupplyPool.id))
        .where(SupplyPool.supplier_id == supplier.id)
        .group_by(SupplyPool.status)
    )
    status_counts = {row[0]: int(row[1]) for row in pool_res.all()}
    fulfilled_count = status_counts.get("SETTLED", 0)
    defaulted_count = status_counts.get("DEFAULTED_REFUNDED", 0)
    denom = fulfilled_count + defaulted_count
    fulfillment_rate_pct = round((fulfilled_count / denom) * 100) if denom > 0 else 100

    sales_res = await db.execute(
        select(
            func.coalesce(func.sum(SlotOrder.quantity), 0),
            func.count(func.distinct(SlotOrder.student_id)),
        )
        .join(SupplyPool, SlotOrder.supply_pool_id == SupplyPool.id)
        .where(
            SupplyPool.supplier_id == supplier.id,
            SlotOrder.status == "CONFIRMED_RECEIVED",
        )
    )
    units_sold, unique_students = sales_res.one()

    summary: dict[str, Any] = {
        "id": supplier.id,
        "supplier_type": supplier.supplier_type,
        "business_name": supplier.business_name,
        "whatsapp_phone": supplier.whatsapp_phone,
        "campus_landmark": supplier.campus_landmark,
        "bank_name": supplier.bank_name,
        "verified_account_name": supplier.verified_account_name,
        "status": supplier.status,
        "bank_verified": bool(supplier.verified_account_name),
        "strikes_count": supplier.strikes_count,
        "avg_rating": avg_rating,
        "reviews_count": int(reviews_count),
        "fulfilled_pools_count": fulfilled_count,
        "defaulted_pools_count": defaulted_count,
        "fulfillment_rate_pct": fulfillment_rate_pct,
        "total_units_sold": int(units_sold or 0),
        "unique_students_served": int(unique_students or 0),
    }

    if include_details:
        top_items_res = await db.execute(
            select(
                SupplyPool.title,
                func.coalesce(func.sum(SlotOrder.quantity), 0).label("qty"),
            )
            .join(SlotOrder, SlotOrder.supply_pool_id == SupplyPool.id)
            .where(
                SupplyPool.supplier_id == supplier.id,
                SlotOrder.status == "CONFIRMED_RECEIVED",
            )
            .group_by(SupplyPool.title)
            .order_by(func.sum(SlotOrder.quantity).desc())
            .limit(3)
        )
        summary["top_items_sold"] = [
            {"item": row[0], "units_sold": int(row[1])} for row in top_items_res.all()
        ]

        rev_res = await db.execute(
            select(SupplierRating)
            .options(selectinload(SupplierRating.student))
            .where(SupplierRating.supplier_id == supplier.id)
            .order_by(SupplierRating.created_at.desc())
            .limit(10)
        )
        reviews_list = []
        for r in rev_res.scalars().all():
            dept = r.student.matric_no.split("/")[0] if (r.student and r.student.matric_no) else "OAU"
            name_part = r.student.full_name.split()[0] if r.student else "Student"
            reviews_list.append(
                {
                    "id": r.id,
                    "student_name": f"{name_part} ({dept})",
                    "stars": r.stars,
                    "comment": r.comment,
                    "created_at": iso_utc(r.created_at),
                }
            )
        summary["reviews"] = reviews_list

    return summary


async def compute_pool_allowed_actions(
    db: AsyncSession, pool: SupplyPool, actor: AuthenticatedActor | None
) -> dict[str, bool]:
    """Actor-scoped UI action booleans (F6, M8, m1)."""
    actions = {
        "can_join": False,
        "can_mark_ready": False,
        "can_verify_pickup_code": False,
        "can_trigger_payout": False,
        "can_report_dispute": False,
        "can_rate_supplier": False,
        "can_simulate_expiry": False,
    }
    if actor is None:
        return actions

    now = datetime.now(timezone.utc)
    deadline = pool.funding_deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)

    is_student_buyer = actor.role == "STUDENT" or bool(actor.matric_no)
    is_owning_supplier = actor.supplier_id is not None and actor.supplier_id == pool.supplier_id
    is_owning_verified_supplier = is_owning_supplier and actor.supplier_status == "VERIFIED"
    is_admin = actor.role == "ADMIN"

    if is_student_buyer:
        # M8: block self-purchase for owning STUDENT_VENDOR
        if (
            not is_owning_supplier
            and pool.status in ("FUNDING", "ESCROWED_LOCKED")
            and pool.paid_slots < pool.max_slots
            and deadline > now
        ):
            actions["can_join"] = True

        ord_res = await db.execute(
            select(SlotOrder)
            .options(selectinload(SlotOrder.rating))
            .where(
                SlotOrder.supply_pool_id == pool.id,
                SlotOrder.student_id == actor.user_id,
            )
        )
        my_orders = ord_res.scalars().all()
        # m1: align dispute action with orders.py (includes DISPUTED pool & checks payout_status)
        if (
            any(o.status == "PAID_IN_ESCROW" for o in my_orders)
            and pool.status in ("ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED")
            and pool.payout_status in ("NONE", "FAILED_RETRYABLE")
        ):
            actions["can_report_dispute"] = True
        if any(can_rate_order(o, pool.status, o.rating is not None) for o in my_orders):
            actions["can_rate_supplier"] = True

    if is_owning_verified_supplier:
        if pool.status == "ESCROWED_LOCKED":
            actions["can_mark_ready"] = True
        if pool.status == "READY_FOR_PICKUP" and pool.failed_pickup_attempts < 10:
            actions["can_verify_pickup_code"] = True
        if (
            pool.status == "READY_FOR_PICKUP"
            and is_payout_threshold_met(pool)
            and pool.payout_status in ("NONE", "FAILED_RETRYABLE")
        ):
            actions["can_trigger_payout"] = True

    if is_admin:
        if pool.status == "FUNDING" and pool.payout_status in ("NONE", "FAILED_RETRYABLE"):
            actions["can_simulate_expiry"] = True
        if (
            pool.status == "READY_FOR_PICKUP"
            and is_payout_threshold_met(pool)
            and pool.payout_status in ("NONE", "FAILED_RETRYABLE")
        ) or (pool.status == "DISPUTED" and pool.payout_status in ("NONE", "FAILED_RETRYABLE")):
            actions["can_trigger_payout"] = True

    return actions


async def serialize_supply_pool(
    db: AsyncSession,
    pool: SupplyPool,
    actor: AuthenticatedActor | None,
    *,
    supplier_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Serialize `SupplyPoolDetail` matching `docs/shared/02-api-contracts.md` v1.0.1."""
    if supplier_cache is not None and pool.supplier_id in supplier_cache:
        supplier_summary = supplier_cache[pool.supplier_id]
    else:
        sup = await db.get(Supplier, pool.supplier_id)
        if sup is None:
            supplier_summary = {"id": pool.supplier_id, "business_name": "Unknown Supplier"}
        else:
            supplier_summary = await build_supplier_summary(db, sup, include_details=False)
        if supplier_cache is not None:
            supplier_cache[pool.supplier_id] = supplier_summary

    ledger_res = await db.execute(
        select(EscrowLedgerEvent)
        .where(EscrowLedgerEvent.supply_pool_id == pool.id)
        .order_by(EscrowLedgerEvent.created_at.desc())
        .limit(25)
    )
    ledger_items = [
        {
            "id": ev.id,
            "event_type": ev.event_type,
            "amount_kobo": ev.amount_kobo,
            # F1 security fix: ALWAYS mask payment reference in public pool ledger!
            "external_ref": mask_external_ref(ev.external_ref),
            "created_at": iso_utc(ev.created_at),
        }
        for ev in ledger_res.scalars().all()
    ]

    savings_kobo = max(0, pool.solo_price_kobo - pool.slot_price_kobo)
    savings_pct = (
        round((savings_kobo / pool.solo_price_kobo) * 100) if pool.solo_price_kobo > 0 else 0
    )
    allowed_actions = await compute_pool_allowed_actions(db, pool, actor)

    return {
        "id": pool.id,
        "title": pool.title,
        "description": pool.description,
        "category": pool.category,
        "normalized_item_key": pool.normalized_item_key,
        "image_url": pool.image_url,
        "pickup_location": pool.pickup_location,
        "pickup_window": pool.pickup_window,
        "solo_price_kobo": pool.solo_price_kobo,
        "slot_price_kobo": pool.slot_price_kobo,
        "fee_kobo": compute_fee_kobo(pool.slot_price_kobo, 1),
        "savings_kobo": savings_kobo,
        "savings_pct": savings_pct,
        "min_slots": pool.min_slots,
        "max_slots": pool.max_slots,
        "paid_slots": pool.paid_slots,
        "confirmed_slots": pool.confirmed_slots,
        "disputed_slots": pool.disputed_slots,
        "status": pool.status,
        "payout_status": pool.payout_status,
        "funding_deadline": iso_utc(pool.funding_deadline),
        "payout_reference": pool.payout_reference,
        "supplier": supplier_summary,
        "allowed_actions": allowed_actions,
        "escrow_ledger": ledger_items,
    }


async def serialize_slot_order(
    db: AsyncSession,
    order: SlotOrder,
    *,
    include_pickup_code: bool = True,
) -> dict[str, Any]:
    """Serialize `SlotOrderDetail` matching `docs/shared/02-api-contracts.md` v1.0.1."""
    pool = await db.get(SupplyPool, order.supply_pool_id)
    supplier = await db.get(Supplier, pool.supplier_id) if pool else None

    rating_res = await db.execute(
        select(SupplierRating.id).where(SupplierRating.slot_order_id == order.id)
    )
    already_rated = rating_res.scalar_one_or_none() is not None
    pool_status = pool.status if pool else "UNKNOWN"
    pool_payout_status = pool.payout_status if pool else "NONE"

    # m1: aligned with orders.py dispute check
    can_dispute = (
        order.status == "PAID_IN_ESCROW"
        and pool_status in ("ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED")
        and pool_payout_status in ("NONE", "FAILED_RETRYABLE")
    )
    can_rate = can_rate_order(order, pool_status, already_rated)

    return {
        "id": order.id,
        "supply_pool_id": order.supply_pool_id,
        "pool_title": pool.title if pool else "",
        "pool_status": pool_status,
        "pickup_location": pool.pickup_location if pool else "",
        "pickup_window": pool.pickup_window if pool else "",
        "supplier_id": supplier.id if supplier else "",
        "supplier_name": supplier.business_name if supplier else "",
        "quantity": order.quantity,
        "unit_price_kobo": order.unit_price_kobo,
        "fee_kobo": order.fee_kobo,
        "total_paid_kobo": order.total_paid_kobo,
        "novac_reference": order.novac_reference,
        "status": order.status,
        "pickup_code": order.pickup_code if include_pickup_code else None,
        "paid_at": iso_utc(order.paid_at),
        "confirmed_at": iso_utc(order.confirmed_at),
        "allowed_actions": {
            "can_report_dispute": can_dispute,
            "can_rate_supplier": can_rate,
        },
    }


def _dialect_insert(db: AsyncSession, model: Any) -> Any:
    if db.bind and db.bind.dialect.name == "postgresql":
        return pg_insert(model)
    return sqlite_insert(model)


async def add_banned_identifier(
    db: AsyncSession, identifier_type: str, identifier_value: str, reason: str
) -> bool:
    """Race-safe ON CONFLICT DO NOTHING blacklist insert (M2)."""
    cleaned = (identifier_value or "").strip().lower()
    if not cleaned:
        return False
    stmt = (
        _dialect_insert(db, BannedIdentifier)
        .values(
            id=new_id(),
            identifier_type=identifier_type,
            identifier_value=cleaned,
            reason=reason,
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_nothing(index_elements=["identifier_type", "identifier_value"])
    )
    res = await db.execute(stmt)
    return int(res.rowcount or 0) == 1


async def ban_supplier_and_blacklist(
    db: AsyncSession, supplier: Supplier, reason: str
) -> None:
    """Permanently ban supplier & blacklist bank account, normalized phone (M5), email, and matric."""
    supplier.status = "BANNED"
    user = await db.get(User, supplier.user_id)

    bank_key = f"{supplier.bank_code.strip()}:{supplier.account_number.strip()}"
    await add_banned_identifier(db, "BANK_ACCOUNT", bank_key, reason)
    await add_banned_identifier(db, "PHONE", normalize_ng_phone(supplier.whatsapp_phone), reason)
    if user is not None:
        await add_banned_identifier(db, "EMAIL", user.email, reason)
        if user.matric_no:
            await add_banned_identifier(db, "MATRIC", user.matric_no, reason)


async def record_ledger_event_idempotent(
    db: AsyncSession,
    *,
    supply_pool_id: str,
    slot_order_id: str | None,
    event_type: str,
    amount_kobo: int,
    external_ref: str,
    idempotency_key: str,
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Race-safe ON CONFLICT DO NOTHING ledger insert returning True iff newly inserted (M1, M2)."""
    stmt = (
        _dialect_insert(db, EscrowLedgerEvent)
        .values(
            id=new_id(),
            supply_pool_id=supply_pool_id,
            slot_order_id=slot_order_id,
            event_type=event_type,
            amount_kobo=amount_kobo,
            external_ref=external_ref,
            idempotency_key=idempotency_key,
            metadata_json=metadata or {},
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    res = await db.execute(stmt)
    return int(res.rowcount or 0) == 1


async def orchestrate_pool_payout(
    novac: NovacGatewayPort,
    domain_port: PaymentDomainPort,
    pool_id: str,
    actor: AuthenticatedActor,
) -> dict[str, Any]:
    """Shared payout orchestration with B5 4xx lock release and 5xx/timeout lock preservation."""
    instruction = await domain_port.prepare_pool_payout(pool_id, actor)
    try:
        transfer_res = await novac.initiate_transfer(instruction)
    except NovacApiError as exc:
        # B5: Definitive 4xx rejection releases lock to FAILED_RETRYABLE;
        # ambiguous timeouts / 5xx keep IN_PROGRESS lock to prevent double payout.
        if 400 <= exc.status_code < 500:
            await domain_port.record_payout_result(
                pool_id,
                TransferResult(
                    payout_reference=instruction.payout_reference,
                    success=False,
                    simulated_sandbox_fallback=False,
                    provider_status="rejected",
                    message=exc.message,
                    raw_payload={},
                ),
            )
        raise
    return await domain_port.record_payout_result(pool_id, transfer_res)


async def orchestrate_pool_refunds(
    novac: NovacGatewayPort,
    domain_port: PaymentDomainPort,
    pool_id: str,
    reason: str,
    actor: AuthenticatedActor,
    *,
    target_pool_status: Literal["EXPIRED_REFUNDED", "DEFAULTED_REFUNDED"] = "EXPIRED_REFUNDED",
) -> dict[str, Any]:
    """Shared batch refund orchestration with partial-failure convergence (F9)."""
    instructions = await domain_port.prepare_pool_refunds(
        pool_id, reason, actor, target_pool_status=target_pool_status
    )

    refunded_count = 0
    failed_count = 0
    final_pool_status: str = target_pool_status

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

        recorded = await domain_port.record_refund_result(refund_res)
        if refund_res.success:
            refunded_count += 1
        else:
            failed_count += 1
        if isinstance(recorded, dict) and recorded.get("pool_status"):
            final_pool_status = str(recorded["pool_status"])

    return {
        "supply_pool_id": pool_id,
        "refunded_count": refunded_count,
        "failed_count": failed_count,
        "pool_status": final_pool_status,
    }
