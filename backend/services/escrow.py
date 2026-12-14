"""Escrow batch serializers (O(1) Neon queries), pickup-code generator, and hardened orchestration."""

from __future__ import annotations

import secrets
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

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

# P1 #7: ONLY release payout lock on definitive non-execution rejections (NEVER on 408 / 499 / 5xx!)
_DEFINITIVE_PAYOUT_REJECTION_CODES = frozenset({400, 401, 403, 404, 422, 429})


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


async def build_supplier_summaries_batch(
    db: AsyncSession,
    suppliers: list[Supplier],
    *,
    include_details: bool = False,
) -> dict[str, dict[str, Any]]:
    """O(1)-query batch aggregator for suppliers (replaces 6*S N+1 storm on Neon!)."""
    if not suppliers:
        return {}

    sup_ids = [s.id for s in suppliers]

    # 1. Batch rating aggregates
    rating_res = await db.execute(
        select(
            SupplierRating.supplier_id,
            func.coalesce(func.avg(SupplierRating.stars), 0.0),
            func.count(SupplierRating.id),
        )
        .where(SupplierRating.supplier_id.in_(sup_ids))
        .group_by(SupplierRating.supplier_id)
    )
    ratings_map: dict[str, tuple[float, int]] = {
        row[0]: (round(float(row[1]), 2), int(row[2])) for row in rating_res.all()
    }

    # 2. Batch pool status counts
    pool_res = await db.execute(
        select(SupplyPool.supplier_id, SupplyPool.status, func.count(SupplyPool.id))
        .where(SupplyPool.supplier_id.in_(sup_ids))
        .group_by(SupplyPool.supplier_id, SupplyPool.status)
    )
    pool_counts: dict[str, dict[str, int]] = defaultdict(dict)
    for sup_id, status_val, cnt in pool_res.all():
        pool_counts[sup_id][status_val] = int(cnt)

    # 3. Batch confirmed units sold & unique students served
    sales_res = await db.execute(
        select(
            SupplyPool.supplier_id,
            func.coalesce(func.sum(SlotOrder.quantity), 0),
            func.count(func.distinct(SlotOrder.student_id)),
        )
        .join(SupplyPool, SlotOrder.supply_pool_id == SupplyPool.id)
        .where(
            SupplyPool.supplier_id.in_(sup_ids),
            SlotOrder.status == "CONFIRMED_RECEIVED",
        )
        .group_by(SupplyPool.supplier_id)
    )
    sales_map: dict[str, tuple[int, int]] = {
        row[0]: (int(row[1] or 0), int(row[2] or 0)) for row in sales_res.all()
    }

    top_items_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    reviews_map: dict[str, list[dict[str, Any]]] = defaultdict(list)

    if include_details:
        # 4. Batch top items sold
        top_res = await db.execute(
            select(
                SupplyPool.supplier_id,
                SupplyPool.title,
                func.coalesce(func.sum(SlotOrder.quantity), 0).label("qty"),
            )
            .join(SupplyPool, SlotOrder.supply_pool_id == SupplyPool.id)
            .where(
                SupplyPool.supplier_id.in_(sup_ids),
                SlotOrder.status == "CONFIRMED_RECEIVED",
            )
            .group_by(SupplyPool.supplier_id, SupplyPool.title)
            .order_by(func.sum(SlotOrder.quantity).desc())
        )
        for sup_id, title, qty in top_res.all():
            if len(top_items_map[sup_id]) < 3:
                top_items_map[sup_id].append({"item": title, "units_sold": int(qty)})

        # 5. Batch recent reviews with student joinedload
        rev_res = await db.execute(
            select(SupplierRating)
            .options(joinedload(SupplierRating.student))
            .where(SupplierRating.supplier_id.in_(sup_ids))
            .order_by(SupplierRating.created_at.desc())
        )
        for r in rev_res.scalars().all():
            if len(reviews_map[r.supplier_id]) < 10:
                dept = (
                    r.student.matric_no.split("/")[0]
                    if (r.student and r.student.matric_no)
                    else "OAU"
                )
                name_part = r.student.full_name.split()[0] if r.student else "Student"
                reviews_map[r.supplier_id].append(
                    {
                        "id": r.id,
                        "student_name": f"{name_part} ({dept})",
                        "stars": r.stars,
                        "comment": r.comment,
                        "created_at": iso_utc(r.created_at),
                    }
                )

    result: dict[str, dict[str, Any]] = {}
    for sup in suppliers:
        avg_rating, reviews_count = ratings_map.get(sup.id, (0.0, 0))
        st_counts = pool_counts.get(sup.id, {})
        fulfilled_count = st_counts.get("SETTLED", 0)
        defaulted_count = st_counts.get("DEFAULTED_REFUNDED", 0)
        denom = fulfilled_count + defaulted_count
        fulfillment_rate_pct = round((fulfilled_count / denom) * 100) if denom > 0 else 100
        units_sold, unique_students = sales_map.get(sup.id, (0, 0))

        summary: dict[str, Any] = {
            "id": sup.id,
            "supplier_type": sup.supplier_type,
            "business_name": sup.business_name,
            "whatsapp_phone": sup.whatsapp_phone,
            "campus_landmark": sup.campus_landmark,
            "bank_name": sup.bank_name,
            "verified_account_name": sup.verified_account_name,
            "status": sup.status,
            "bank_verified": bool(sup.verified_account_name),
            "strikes_count": sup.strikes_count,
            "avg_rating": avg_rating,
            "reviews_count": reviews_count,
            "fulfilled_pools_count": fulfilled_count,
            "defaulted_pools_count": defaulted_count,
            "fulfillment_rate_pct": fulfillment_rate_pct,
            "total_units_sold": units_sold,
            "unique_students_served": unique_students,
        }
        if include_details:
            summary["top_items_sold"] = top_items_map.get(sup.id, [])
            summary["reviews"] = reviews_map.get(sup.id, [])
        result[sup.id] = summary

    return result


async def build_supplier_summary(
    db: AsyncSession, supplier: Supplier, *, include_details: bool = False
) -> dict[str, Any]:
    batch = await build_supplier_summaries_batch(db, [supplier], include_details=include_details)
    return batch[supplier.id]


def _compute_pool_allowed_actions_from_data(
    pool: SupplyPool,
    actor: AuthenticatedActor | None,
    *,
    supplier_status: str,
    my_orders: list[SlotOrder],
) -> dict[str, bool]:
    """Pure synchronous action-flag calculator (zero DB queries — eliminates N+1!)."""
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
        # M8 + P1 #8 + P0 #3: block self-buy, banned suppliers, and pools undergoing refund/payout
        if (
            not is_owning_supplier
            and supplier_status == "VERIFIED"
            and pool.status in ("FUNDING", "ESCROWED_LOCKED")
            and pool.payout_status == "NONE"
            and pool.paid_slots < pool.max_slots
            and deadline > now
        ):
            actions["can_join"] = True

        if (
            any(o.status == "PAID_IN_ESCROW" for o in my_orders)
            and pool.status in ("ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED")
            and pool.payout_status in ("NONE", "FAILED_RETRYABLE")
        ):
            actions["can_report_dispute"] = True
        if any(can_rate_order(o, pool.status, o.rating is not None) for o in my_orders):
            actions["can_rate_supplier"] = True

    if is_owning_verified_supplier:
        if pool.status == "ESCROWED_LOCKED" and pool.disputed_slots == 0:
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
        if pool.status == "FUNDING" and pool.payout_status in ("NONE", "FAILED_RETRYABLE", "REFUND_IN_PROGRESS"):
            actions["can_simulate_expiry"] = True
        if (
            pool.status == "READY_FOR_PICKUP"
            and is_payout_threshold_met(pool)
            and pool.payout_status in ("NONE", "FAILED_RETRYABLE")
        ) or (pool.status == "DISPUTED" and pool.payout_status in ("NONE", "FAILED_RETRYABLE")):
            actions["can_trigger_payout"] = True

    return actions


async def serialize_supply_pools_batch(
    db: AsyncSession,
    pools: list[SupplyPool],
    actor: AuthenticatedActor | None,
    *,
    supplier_cache: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """O(1)-query batch serializer for `SupplyPoolDetail[]` (drops 65+ Neon queries -> ~7!)."""
    if not pools:
        return []

    pool_ids = [p.id for p in pools]
    missing_sup_ids = list(
        {
            p.supplier_id
            for p in pools
            if supplier_cache is None or p.supplier_id not in supplier_cache
        }
    )

    sup_summaries: dict[str, dict[str, Any]] = dict(supplier_cache or {})
    if missing_sup_ids:
        sup_res = await db.execute(select(Supplier).where(Supplier.id.in_(missing_sup_ids)))
        fetched = await build_supplier_summaries_batch(db, list(sup_res.scalars().all()))
        sup_summaries.update(fetched)
        if supplier_cache is not None:
            supplier_cache.update(fetched)

    # Batch ledger events (top 25 per pool in Python)
    ledger_res = await db.execute(
        select(EscrowLedgerEvent)
        .where(EscrowLedgerEvent.supply_pool_id.in_(pool_ids))
        .order_by(EscrowLedgerEvent.created_at.desc())
    )
    ledger_by_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in ledger_res.scalars().all():
        if len(ledger_by_pool[ev.supply_pool_id]) < 25:
            ledger_by_pool[ev.supply_pool_id].append(
                {
                    "id": ev.id,
                    "event_type": ev.event_type,
                    "amount_kobo": ev.amount_kobo,
                    "external_ref": mask_external_ref(ev.external_ref),
                    "created_at": iso_utc(ev.created_at),
                }
            )

    # Batch student orders if authenticated as student/buyer
    orders_by_pool: dict[str, list[SlotOrder]] = defaultdict(list)
    if actor is not None and (actor.role == "STUDENT" or bool(actor.matric_no)):
        ord_res = await db.execute(
            select(SlotOrder)
            .options(joinedload(SlotOrder.rating))
            .where(
                SlotOrder.student_id == actor.user_id,
                SlotOrder.supply_pool_id.in_(pool_ids),
            )
        )
        for o in ord_res.scalars().all():
            orders_by_pool[o.supply_pool_id].append(o)

    serialized: list[dict[str, Any]] = []
    for pool in pools:
        sup_summary = sup_summaries.get(
            pool.supplier_id,
            {"id": pool.supplier_id, "business_name": "Unknown Supplier", "status": "PENDING_APPROVAL"},
        )
        savings_kobo = max(0, pool.solo_price_kobo - pool.slot_price_kobo)
        savings_pct = (
            round((savings_kobo / pool.solo_price_kobo) * 100) if pool.solo_price_kobo > 0 else 0
        )
        allowed_actions = _compute_pool_allowed_actions_from_data(
            pool,
            actor,
            supplier_status=str(sup_summary.get("status", "PENDING_APPROVAL")),
            my_orders=orders_by_pool.get(pool.id, []),
        )
        serialized.append(
            {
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
                "supplier": sup_summary,
                "allowed_actions": allowed_actions,
                "escrow_ledger": ledger_by_pool.get(pool.id, []),
            }
        )

    return serialized


async def serialize_supply_pool(
    db: AsyncSession,
    pool: SupplyPool,
    actor: AuthenticatedActor | None,
    *,
    supplier_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    items = await serialize_supply_pools_batch(db, [pool], actor, supplier_cache=supplier_cache)
    return items[0]


async def serialize_slot_order(
    db: AsyncSession,
    order: SlotOrder,
    *,
    include_pickup_code: bool = True,
    preloaded: bool = False,
) -> dict[str, Any]:
    """Serialize `SlotOrderDetail`; zero extra queries when `preloaded=True` (Perf 2)."""
    if preloaded:
        pool = order.supply_pool
        supplier = pool.supplier if pool else None
        already_rated = order.rating is not None
    else:
        pool = await db.get(SupplyPool, order.supply_pool_id)
        supplier = await db.get(Supplier, pool.supplier_id) if pool else None
        rating_res = await db.execute(
            select(SupplierRating.id).where(SupplierRating.slot_order_id == order.id)
        )
        already_rated = rating_res.scalar_one_or_none() is not None

    pool_status = pool.status if pool else "UNKNOWN"
    pool_payout_status = pool.payout_status if pool else "NONE"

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
    """Ban supplier, set `user.is_banned=True` (instant JWT revocation — P1 #8), & blacklist IDs."""
    supplier.status = "BANNED"
    user = await db.get(User, supplier.user_id)

    bank_key = f"{supplier.bank_code.strip()}:{supplier.account_number.strip()}"
    await add_banned_identifier(db, "BANK_ACCOUNT", bank_key, reason)
    await add_banned_identifier(db, "PHONE", normalize_ng_phone(supplier.whatsapp_phone), reason)
    if user is not None:
        user.is_banned = True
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
    """Race-safe ON CONFLICT DO NOTHING ledger insert returning True iff newly inserted."""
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
    """Shared payout orchestration: release lock ONLY on definitive non-execution 4xx (NOT 408/5xx — P1 #7)."""
    instruction = await domain_port.prepare_pool_payout(pool_id, actor)
    try:
        transfer_res = await novac.initiate_transfer(instruction)
    except NovacApiError as exc:
        if exc.status_code in _DEFINITIVE_PAYOUT_REJECTION_CODES:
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
