"""Demand Pools (Student Wishlists) & Instant AI Auto-Sorting + Supply Pool Cross-Matching."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.deps import get_db, require_student_buyer
from backend.errors import ok_response
from backend.models import DemandPool, DemandRequest, SupplyPool, new_id
from backend.schemas import CreateDemandRequest
from backend.services.ai_sorter import sort_campus_item
from payments.contracts import AuthenticatedActor

router = APIRouter(prefix="/api/demand-pools", tags=["demand-pools"])


async def _serialize_demand_pool(db: AsyncSession, dp: DemandPool) -> dict:
    req_res = await db.execute(
        select(DemandRequest.raw_item_text)
        .where(DemandRequest.demand_pool_id == dp.id)
        .order_by(DemandRequest.created_at.desc())
        .limit(3)
    )
    samples = [row[0] for row in req_res.all()]
    return {
        "id": dp.id,
        "display_title": dp.display_title,
        "category": dp.category,
        "normalized_item_key": dp.normalized_item_key,
        "request_count": dp.request_count,
        "avg_target_price_kobo": dp.avg_target_price_kobo,
        "status": dp.status,
        "converted_supply_pool_id": dp.converted_supply_pool_id,
        "sample_requests": samples,
    }


@router.get("")
async def list_demand_pools(
    category: str | None = Query(default=None),
    status: str = Query(default="OPEN"),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(DemandPool)
    if status and status.upper() != "ALL":
        stmt = stmt.where(DemandPool.status == status.upper())
    if category and category.lower() != "all":
        stmt = stmt.where(DemandPool.category == category)
    stmt = stmt.order_by(DemandPool.request_count.desc(), DemandPool.created_at.desc())

    res = await db.execute(stmt)
    pools = res.scalars().all()
    items = [await _serialize_demand_pool(db, dp) for dp in pools]
    return ok_response({"items": items})


@router.post("/requests")
async def submit_demand_request(
    req: CreateDemandRequest,
    actor: AuthenticatedActor = Depends(require_student_buyer),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Upload a student item wishlist (zero location fields) -> AI auto-sorts & cross-matches!"""
    sorted_item = await sort_campus_item(req.raw_item_text, settings)

    # B1: Use literal text("status = 'OPEN'") so Postgres matches partial unique index uq_demand_pools_open_item_key!
    is_postgres = bool(db.bind and db.bind.dialect.name == "postgresql")
    if is_postgres:
        stmt = (
            pg_insert(DemandPool)
            .values(
                id=new_id(),
                normalized_item_key=sorted_item.normalized_item_key,
                category=sorted_item.category,
                display_title=sorted_item.display_title,
                request_count=1,
                avg_target_price_kobo=req.target_price_kobo,
                status="OPEN",
            )
            .on_conflict_do_update(
                index_elements=["normalized_item_key"],
                index_where=text("status = 'OPEN'"),
                set_={
                    "request_count": DemandPool.request_count + 1,
                    "avg_target_price_kobo": (
                        (DemandPool.avg_target_price_kobo * DemandPool.request_count)
                        + req.target_price_kobo
                    )
                    / (DemandPool.request_count + 1),
                },
            )
            .returning(DemandPool.id)
        )
        dp_id = (await db.execute(stmt)).scalar_one()
        demand_pool = await db.get(DemandPool, dp_id)
    else:
        existing_res = await db.execute(
            select(DemandPool).where(
                DemandPool.normalized_item_key == sorted_item.normalized_item_key,
                DemandPool.status == "OPEN",
            )
        )
        demand_pool = existing_res.scalar_one_or_none()
        if demand_pool is None:
            demand_pool = DemandPool(
                normalized_item_key=sorted_item.normalized_item_key,
                category=sorted_item.category,
                display_title=sorted_item.display_title,
                request_count=1,
                avg_target_price_kobo=req.target_price_kobo,
                status="OPEN",
            )
            db.add(demand_pool)
            await db.flush()
        else:
            new_count = demand_pool.request_count + 1
            demand_pool.avg_target_price_kobo = (
                (demand_pool.avg_target_price_kobo * demand_pool.request_count)
                + req.target_price_kobo
            ) // new_count
            demand_pool.request_count = new_count

    assert demand_pool is not None
    demand_req = DemandRequest(
        demand_pool_id=demand_pool.id,
        student_id=actor.user_id,
        raw_item_text=req.raw_item_text.strip(),
        quantity=req.quantity,
        target_price_kobo=req.target_price_kobo,
        ai_source=sorted_item.ai_source,
    )
    db.add(demand_req)
    await db.commit()
    await db.refresh(demand_pool)
    await db.refresh(demand_req)

    # Instant cross-match against active non-expired FUNDING/ESCROWED Supply Pools (m3)
    now = datetime.now(timezone.utc)
    match_res = await db.execute(
        select(SupplyPool)
        .where(
            SupplyPool.normalized_item_key == sorted_item.normalized_item_key,
            SupplyPool.status.in_(("FUNDING", "ESCROWED_LOCKED")),
            SupplyPool.paid_slots < SupplyPool.max_slots,
            SupplyPool.funding_deadline > now,
        )
        .order_by(SupplyPool.slot_price_kobo.asc())
        .limit(5)
    )
    matched_pools = []
    for sp in match_res.scalars().all():
        savings_kobo = max(0, sp.solo_price_kobo - sp.slot_price_kobo)
        savings_pct = round((savings_kobo / sp.solo_price_kobo) * 100) if sp.solo_price_kobo > 0 else 0
        matched_pools.append(
            {
                "id": sp.id,
                "title": sp.title,
                "slot_price_kobo": sp.slot_price_kobo,
                "savings_pct": savings_pct,
            }
        )

    dp_payload = await _serialize_demand_pool(db, demand_pool)
    return ok_response(
        {
            "request_id": demand_req.id,
            "ai_source": sorted_item.ai_source,
            "category": sorted_item.category,
            "normalized_item_key": sorted_item.normalized_item_key,
            "demand_pool": dp_payload,
            "matched_supply_pools": matched_pools,
        },
        status_code=201,
    )
