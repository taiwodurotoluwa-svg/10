"""Supply Pools Showcase — O(1) Batch Serialization, Atomic Transitions (R2, P1 #6/#11) & Safe Search."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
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
from backend.services.escrow import (
    is_payout_threshold_met,
    serialize_supply_pool,
    serialize_supply_pools_batch,
)
from payments.contracts import AuthenticatedActor

router = APIRouter(prefix="/api/supply-pools", tags=["supply-pools"])


def _escape_like(term: str) -> str:
    """P3 #7: Escape SQL LIKE wildcards (`\\`, `%`, `_`)."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("")
async def list_supply_pools(
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedActor | None = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
):
    """Perf 3: Constant O(1) queries via `serialize_supply_pools_batch` + pagination."""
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
        escaped = f"%{_escape_like(search.strip().lower())}%"
        stmt = stmt.where(
            func.lower(SupplyPool.title).like(escaped, escape="\\")
            | func.lower(SupplyPool.description).like(escaped, escape="\\")
        )
    stmt = stmt.order_by(SupplyPool.created_at.desc()).offset(offset).limit(limit)

    res = await db.execute(stmt)
    pools = list(res.scalars().all())
    items = await serialize_supply_pools_batch(db, pools, actor)
    return ok_response({"items": items, "category_counts": category_counts})


@router.get("/{pool_id}")
async def get_supply_pool(
    pool_id: str,
    actor: AuthenticatedActor | None = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
):
    """P3 #6: Strictly read-only HTTP GET (expiry runs via POST /api/admin/pools/{id}/process-expiry)."""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)

    payload = await serialize_supply_pool(db, pool, actor)
    return ok_response(payload)


@router.post("")
async def create_supply_pool(
    req: CreateSupplyPoolRequest,
    request: Request,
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
    # Skip Gemini entirely when claiming an already-classified DemandPool (saves up to 2.5s!)
    ai_source = "FALLBACK"
    if req.demand_pool_id:
        demand_pool = await db.get(DemandPool, req.demand_pool_id)
        if demand_pool is None:
            raise AppError("NOT_FOUND", "Demand pool not found.", status_code=404)
        if demand_pool.status != "OPEN":
            raise AppError(
                "POOL_NOT_JOINABLE",
                "This demand pool has already been claimed by another supplier.",
                status_code=409,
            )
        item_key = demand_pool.normalized_item_key
        category = demand_pool.category
    else:
        # Release read transaction before outbound Gemini HTTP I/O; classify title first so
        # pickup landmarks in description (e.g. "SUB Car Park") never pollute category!
        await db.rollback()
        ai_http_client = getattr(request.app.state, "ai_http_client", None)
        sorted_item = await sort_campus_item(req.title, settings, http_client=ai_http_client)
        if (
            sorted_item.category == "Essentials"
            and not sorted_item.matched_catalog
            and sorted_item.ai_source != "GEMINI"
        ):
            sorted_item = await sort_campus_item(
                f"{req.title} {req.description}", settings, http_client=ai_http_client
            )
        item_key = sorted_item.normalized_item_key
        category = sorted_item.category
        ai_source = sorted_item.ai_source

    image_url = req.image_url.strip() or DEFAULT_CATEGORY_IMAGES.get(
        category, DEFAULT_CATEGORY_IMAGES["Essentials"]
    )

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

    # P1 #11: Atomic conditional claim so two suppliers cannot race-claim the same DemandPool!
    if req.demand_pool_id:
        claim_res = await db.execute(
            update(DemandPool)
            .where(DemandPool.id == req.demand_pool_id, DemandPool.status == "OPEN")
            .values(status="CONVERTED_TO_SUPPLY", converted_supply_pool_id=pool.id)
        )
        if int(claim_res.rowcount or 0) == 0:
            await db.rollback()
            raise AppError(
                "POOL_NOT_JOINABLE",
                "This demand pool was just claimed by another supplier.",
                status_code=409,
            )

    await db.commit()
    await db.refresh(pool)

    payload = await serialize_supply_pool(db, pool, actor)
    payload["ai_source"] = ai_source
    return ok_response(payload, status_code=201)


@router.post("/{pool_id}/mark-ready")
async def mark_pool_ready_for_pickup(
    pool_id: str,
    actor: AuthenticatedActor = Depends(require_verified_supplier),
    db: AsyncSession = Depends(get_db),
):
    """P1 #6 / R2: Atomic conditional UPDATE so mark-ready can NEVER overwrite a concurrent DISPUTED freeze!"""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    if pool.supplier_id != actor.supplier_id:
        raise AppError("FORBIDDEN", "You do not own this supply pool.", status_code=403)

    upd = await db.execute(
        update(SupplyPool)
        .where(
            SupplyPool.id == pool.id,
            SupplyPool.status == "ESCROWED_LOCKED",
            SupplyPool.disputed_slots == 0,
        )
        .values(status="READY_FOR_PICKUP")
    )
    if int(upd.rowcount or 0) == 0:
        raise AppError(
            "POOL_NOT_JOINABLE",
            "Pool must be in ESCROWED_LOCKED status with zero disputes to mark ready.",
            status_code=409,
        )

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
    """R2 + P1 #11 + F5: Atomic pickup-code confirmation with race-safe 10-attempt lockout."""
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
        upd_fail = await db.execute(
            update(SupplyPool)
            .where(SupplyPool.id == pool.id, SupplyPool.failed_pickup_attempts < 10)
            .values(failed_pickup_attempts=SupplyPool.failed_pickup_attempts + 1)
        )
        await db.commit()
        await db.refresh(pool)
        if int(upd_fail.rowcount or 0) == 0 or pool.failed_pickup_attempts >= 10:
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

    # R2: Require READY_FOR_PICKUP & failed_pickup_attempts < 10 atomically on pool increment
    upd_pool = await db.execute(
        update(SupplyPool)
        .where(
            SupplyPool.id == pool.id,
            SupplyPool.status == "READY_FOR_PICKUP",
            SupplyPool.failed_pickup_attempts < 10,
            (SupplyPool.confirmed_slots + order.quantity) <= SupplyPool.paid_slots,
        )
        .values(confirmed_slots=SupplyPool.confirmed_slots + order.quantity)
    )
    if int(upd_pool.rowcount or 0) == 0:
        await db.rollback()
        raise AppError(
            "POOL_NOT_JOINABLE",
            "Pool state changed concurrently during pickup confirmation.",
            status_code=409,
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
