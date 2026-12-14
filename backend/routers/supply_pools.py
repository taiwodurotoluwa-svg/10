"""Supply Pools Showcase, Publishing (AI-Sorted), Mark Ready & 6-Char Pickup Confirmation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.deps import get_db, get_optional_actor, require_verified_supplier
from backend.errors import AppError, ok_response
from backend.models import DemandPool, SlotOrder, SupplyPool, User
from backend.schemas import (
    CANONICAL_CATEGORIES,
    DEFAULT_CATEGORY_IMAGES,
    ConfirmPickupRequest,
    CreateSupplyPoolRequest,
)
from backend.services.ai_sorter import sort_campus_item
from backend.services.escrow import is_payout_threshold_met, serialize_supply_pool
from payments.contracts import AuthenticatedActor

router = APIRouter(prefix="/api/supply-pools", tags=["supply-pools"])


@router.get("")
async def list_supply_pools(
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    actor: AuthenticatedActor | None = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
):
    # Compute category counts across visible pools
    counts_res = await db.execute(
        select(SupplyPool.category, func.count(SupplyPool.id)).group_by(SupplyPool.category)
    )
    category_counts = {cat: 0 for cat in CANONICAL_CATEGORIES}
    for cat_name, cnt in counts_res.all():
        category_counts[cat_name] = int(cnt)

    stmt = select(SupplyPool)
    if category and category.lower() != "all":
        stmt = stmt.where(SupplyPool.category == category)
    if status and status.upper() != "ALL":
        stmt = stmt.where(SupplyPool.status == status.upper())
    if search and search.strip():
        q = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(SupplyPool.title).like(q) | func.lower(SupplyPool.description).like(q)
        )
    stmt = stmt.order_by(SupplyPool.created_at.desc())

    res = await db.execute(stmt)
    pools = res.scalars().all()
    supplier_cache: dict[str, dict] = {}
    items = [
        await serialize_supply_pool(db, pool, actor, supplier_cache=supplier_cache)
        for pool in pools
    ]
    return ok_response({"items": items, "category_counts": category_counts})


@router.get("/{pool_id}")
async def get_supply_pool(
    pool_id: str,
    actor: AuthenticatedActor | None = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
):
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

    # M9: Atomic conditional lazy expiry (cannot overwrite concurrent payment!)
    now = datetime.now(timezone.utc)
    deadline = pool.funding_deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    if pool.status == "FUNDING" and deadline <= now and pool.paid_slots == 0:
        upd = await db.execute(
            update(SupplyPool)
            .where(
                SupplyPool.id == pool.id,
                SupplyPool.status == "FUNDING",
                SupplyPool.paid_slots == 0,
            )
            .values(status="EXPIRED_REFUNDED")
        )
        if int(upd.rowcount or 0) == 1:
            await db.commit()
            await db.refresh(pool)

    payload = await serialize_supply_pool(db, pool, actor)
    return ok_response(payload)


@router.post("")
async def create_supply_pool(
    req: CreateSupplyPoolRequest,
    actor: AuthenticatedActor = Depends(require_verified_supplier),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if req.slot_price_kobo >= req.solo_price_kobo:
        raise AppError(
            "BAD_REQUEST",
            "Bulk slot price must be lower than solo retail price.",
            status_code=400,
        )
    if req.min_slots > req.max_slots:
        raise AppError(
            "BAD_REQUEST",
            "Minimum slots cannot exceed maximum slots.",
            status_code=400,
        )

    assert actor.supplier_id is not None
    sorted_item = await sort_campus_item(f"{req.title} {req.description}", settings)
    image_url = req.image_url.strip() or DEFAULT_CATEGORY_IMAGES.get(
        sorted_item.category, DEFAULT_CATEGORY_IMAGES["Essentials"]
    )

    # If claiming an open Demand Pool, adopt its normalized_item_key so matching stays 100% aligned
    demand_pool: DemandPool | None = None
    item_key = sorted_item.normalized_item_key
    category = sorted_item.category
    if req.demand_pool_id:
        demand_pool = await db.get(DemandPool, req.demand_pool_id)
        if demand_pool is None:
            raise AppError("NOT_FOUND", "Demand pool not found.", status_code=404)
        item_key = demand_pool.normalized_item_key
        category = demand_pool.category

    pool = SupplyPool(
        supplier_id=actor.supplier_id,
        title=req.title.strip(),
        description=req.description.strip(),
        category=category,
        normalized_item_key=item_key,
        image_url=image_url,
        pickup_location=req.pickup_location.strip(),
        pickup_window=req.pickup_window.strip(),
        solo_price_kobo=req.solo_price_kobo,
        slot_price_kobo=req.slot_price_kobo,
        min_slots=req.min_slots,
        max_slots=req.max_slots,
        paid_slots=0,
        confirmed_slots=0,
        disputed_slots=0,
        status="FUNDING",
        payout_status="NONE",
        funding_deadline=datetime.now(timezone.utc) + timedelta(hours=req.funding_deadline_hours),
    )
    db.add(pool)
    await db.flush()

    if demand_pool is not None and demand_pool.status == "OPEN":
        demand_pool.status = "CONVERTED_TO_SUPPLY"
        demand_pool.converted_supply_pool_id = pool.id

    await db.commit()
    await db.refresh(pool)

    payload = await serialize_supply_pool(db, pool, actor)
    payload["ai_source"] = sorted_item.ai_source
    return ok_response(payload, status_code=201)


@router.post("/{pool_id}/mark-ready")
async def mark_pool_ready_for_pickup(
    pool_id: str,
    actor: AuthenticatedActor = Depends(require_verified_supplier),
    db: AsyncSession = Depends(get_db),
):
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    if pool.supplier_id != actor.supplier_id:
        raise AppError("FORBIDDEN", "You do not own this supply pool.", status_code=403)
    if pool.status != "ESCROWED_LOCKED":
        raise AppError(
            "POOL_NOT_JOINABLE",
            f"Pool must be in ESCROWED_LOCKED status to mark ready (currently {pool.status}).",
            status_code=409,
        )

    pool.status = "READY_FOR_PICKUP"
    await db.commit()
    await db.refresh(pool)
    return ok_response(await serialize_supply_pool(db, pool, actor))


@router.post("/{pool_id}/confirm-pickup")
async def confirm_buyer_pickup(
    pool_id: str,
    req: ConfirmPickupRequest,
    actor: AuthenticatedActor = Depends(require_verified_supplier),
    db: AsyncSession = Depends(get_db),
):
    """Verify buyer's 6-char pickup code; locks pool code entry after 10 wrong attempts (F5)."""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    if pool.supplier_id != actor.supplier_id:
        raise AppError("FORBIDDEN", "You do not own this supply pool.", status_code=403)
    if pool.status != "READY_FOR_PICKUP":
        raise AppError(
            "POOL_NOT_JOINABLE",
            f"Pickup confirmation requires READY_FOR_PICKUP status (currently {pool.status}).",
            status_code=409,
        )
    if pool.failed_pickup_attempts >= 10:
        raise AppError(
            "PICKUP_CODE_LOCKED",
            "Too many wrong pickup codes entered for this pool. Contact Admin to unlock.",
            status_code=423,
        )

    code = req.pickup_code.strip().upper()
    ord_res = await db.execute(
        select(SlotOrder).where(
            SlotOrder.supply_pool_id == pool.id,
            SlotOrder.pickup_code == code,
            SlotOrder.status == "PAID_IN_ESCROW",
        )
    )
    order = ord_res.scalar_one_or_none()

    if order is None:
        # F5: increment failed attempts on `supply_pools` (impossible to increment on missing order!)
        await db.execute(
            update(SupplyPool)
            .where(SupplyPool.id == pool.id)
            .values(failed_pickup_attempts=SupplyPool.failed_pickup_attempts + 1)
        )
        await db.commit()
        await db.refresh(pool)
        if pool.failed_pickup_attempts >= 10:
            raise AppError(
                "PICKUP_CODE_LOCKED",
                "Too many wrong pickup codes entered for this pool. Contact Admin to unlock.",
                status_code=423,
            )
        raise AppError(
            "INVALID_PICKUP_CODE",
            "Invalid or already-used pickup code for this pool.",
            status_code=400,
        )

    now = datetime.now(timezone.utc)
    upd_ord = await db.execute(
        update(SlotOrder)
        .where(SlotOrder.id == order.id, SlotOrder.status == "PAID_IN_ESCROW")
        .values(status="CONFIRMED_RECEIVED", confirmed_at=now)
    )
    if int(upd_ord.rowcount or 0) == 0:
        raise AppError("INVALID_PICKUP_CODE", "Pickup code has already been confirmed.", status_code=409)

    # F14: increment confirmed_slots by order.quantity (not +1!)
    await db.execute(
        update(SupplyPool)
        .where(SupplyPool.id == pool.id)
        .values(confirmed_slots=SupplyPool.confirmed_slots + order.quantity)
    )
    await db.commit()
    await db.refresh(pool)

    student = await db.get(User, order.student_id)
    return ok_response(
        {
            "slot_order_id": order.id,
            "student_name": student.full_name if student else "OAU Student",
            "student_matric_no": student.matric_no if student else None,
            "quantity": order.quantity,
            "confirmed_slots": pool.confirmed_slots,
            "paid_slots": pool.paid_slots,
            "payout_eligible": is_payout_threshold_met(pool),
            "pool_status": pool.status,
        }
    )
