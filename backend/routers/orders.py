"""Student Orders, Pickup Passes, Dispute Freeze & Verified-Buyer-Only Supplier Ratings."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from backend.deps import get_current_actor, get_db
from backend.errors import AppError, ok_response
from backend.models import SlotOrder, SupplierRating, SupplyPool
from backend.schemas import DisputeOrderRequest, RateSupplierRequest
from backend.services.escrow import (
    can_rate_order,
    record_ledger_event_idempotent,
    serialize_slot_order,
)
from payments.contracts import AuthenticatedActor

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("/me")
async def list_my_orders(
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
):
    """Perf 2: Single joined query replaces 3*O N+1 storm (33 queries -> 2!)."""
    res = await db.execute(
        select(SlotOrder)
        .options(
            joinedload(SlotOrder.supply_pool).joinedload(SupplyPool.supplier),
            joinedload(SlotOrder.rating),
        )
        .where(SlotOrder.student_id == actor.user_id)
        .order_by(SlotOrder.created_at.desc())
    )
    orders = res.scalars().all()
    items = [
        await serialize_slot_order(db, order, include_pickup_code=True, preloaded=True)
        for order in orders
    ]
    return ok_response({"items": items})


@router.post("/{order_id}/dispute")
async def report_order_dispute(
    order_id: str,
    req: DisputeOrderRequest,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
):
    """Buyer reports no-show / bad goods BEFORE sharing pickup code -> freezes pool payout."""
    order = await db.get(SlotOrder, order_id)
    if order is None:
        raise AppError("NOT_FOUND", "Order not found.", status_code=404)
    if order.student_id != actor.user_id:
        raise AppError("FORBIDDEN", "You can only dispute your own order.", status_code=403)
    if order.status != "PAID_IN_ESCROW":
        raise AppError(
            "FORBIDDEN",
            f"Order in status {order.status} cannot be disputed.",
            status_code=409,
        )

    pool = await db.get(SupplyPool, order.supply_pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    # B4: Reject dispute if payout is already IN_PROGRESS or SUCCEEDED
    if pool.status not in ("ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED") or (
        pool.payout_status not in ("NONE", "FAILED_RETRYABLE")
    ):
        raise AppError(
            "FORBIDDEN",
            f"Pool in status {pool.status} (payout {pool.payout_status}) cannot be disputed.",
            status_code=409,
        )

    upd = await db.execute(
        update(SlotOrder)
        .where(SlotOrder.id == order.id, SlotOrder.status == "PAID_IN_ESCROW")
        .values(status="DISPUTED", dispute_reason=req.reason.strip())
    )
    if int(upd.rowcount or 0) == 0:
        raise AppError("FORBIDDEN", "Order is no longer eligible for dispute.", status_code=409)

    # B4 + F14: Atomic conditional pool freeze (cannot revert SETTLED or IN_PROGRESS payout!)
    pool_upd = await db.execute(
        update(SupplyPool)
        .where(
            SupplyPool.id == pool.id,
            SupplyPool.status.in_(("ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED")),
            SupplyPool.payout_status.in_(("NONE", "FAILED_RETRYABLE")),
        )
        .values(
            status="DISPUTED",
            disputed_slots=SupplyPool.disputed_slots + order.quantity,
        )
    )
    if int(pool_upd.rowcount or 0) == 0:
        await db.rollback()
        raise AppError(
            "FORBIDDEN",
            "Pool payout is already in progress or settled.",
            status_code=409,
        )
    await record_ledger_event_idempotent(
        db,
        supply_pool_id=pool.id,
        slot_order_id=order.id,
        event_type="DISPUTE_FREEZE",
        amount_kobo=order.unit_price_kobo * order.quantity,
        external_ref=f"DISP-{order.id.replace('-', '')[:8].upper()}",
        idempotency_key=f"dispute:{order.id}",
        metadata={"reason": req.reason.strip(), "student_id": actor.user_id},
    )
    await db.commit()
    await db.refresh(order)

    return ok_response(await serialize_slot_order(db, order, include_pickup_code=True))


@router.post("/{order_id}/rate")
async def rate_supplier_for_order(
    order_id: str,
    req: RateSupplierRequest,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
):
    """Verified-buyer-only supplier rating (F12 tightened rule: paid_at IS NOT NULL)."""
    order = await db.get(SlotOrder, order_id)
    if order is None:
        raise AppError("NOT_FOUND", "Order not found.", status_code=404)
    if order.student_id != actor.user_id:
        raise AppError("FORBIDDEN", "You can only rate suppliers for your own order.", status_code=403)

    pool = await db.get(SupplyPool, order.supply_pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

    existing_res = await db.execute(
        select(SupplierRating.id).where(SupplierRating.slot_order_id == order.id)
    )
    already_rated = existing_res.scalar_one_or_none() is not None

    if not can_rate_order(order, pool.status, already_rated):
        raise AppError(
            "RATING_NOT_ALLOWED",
            "You can only rate once after confirming pickup (or on a paid defaulted pool).",
            status_code=409,
        )

    rating = SupplierRating(
        supply_pool_id=pool.id,
        slot_order_id=order.id,
        supplier_id=pool.supplier_id,
        student_id=actor.user_id,
        stars=req.stars,
        comment=req.comment.strip(),
    )
    db.add(rating)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            "RATING_NOT_ALLOWED",
            "A rating has already been submitted for this order.",
            status_code=409,
        ) from exc
    await db.refresh(rating)

    avg_res = await db.execute(
        select(func.coalesce(func.avg(SupplierRating.stars), 0.0)).where(
            SupplierRating.supplier_id == pool.supplier_id
        )
    )
    supplier_avg = round(float(avg_res.scalar_one() or 0.0), 2)

    return ok_response(
        {
            "id": rating.id,
            "stars": rating.stars,
            "comment": rating.comment,
            "supplier_avg_rating": supplier_avg,
        },
        status_code=201,
    )
