"""Demand Pools (Student Wishlists) — Batch O(1) Queries, Rate Limit & AI Auto-Sorting."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.deps import get_db, require_student_buyer
from backend.errors import AppError, ok_response
from backend.models import DemandPool, DemandRequest, Supplier, SupplyPool, new_id
from backend.schemas import CreateDemandRequest
from backend.services.ai_sorter import sort_campus_item
from payments.contracts import AuthenticatedActor
from payments.rate_limit import SlidingWindowRateLimiter

router = APIRouter(prefix="/api/demand-pools", tags=["demand-pools"])

_default_demand_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60.0)


def _format_demand_pool(dp: DemandPool, samples: list[str]) -> dict:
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
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Perf 4: Constant 2 queries total (batch-loads top 3 sample requests per pool in 1 IN query)."""
    stmt = select(DemandPool)
    if status and status.upper() != "ALL":
        stmt = stmt.where(DemandPool.status == status.upper())
    if category and category.lower() != "all":
        stmt = stmt.where(DemandPool.category == category)
    stmt = stmt.order_by(DemandPool.request_count.desc(), DemandPool.created_at.desc()).offset(offset).limit(limit)

    res = await db.execute(stmt)
    pools = list(res.scalars().all())
    if not pools:
        return ok_response({"items": []})

    dp_ids = [dp.id for dp in pools]
    req_res = await db.execute(
        select(DemandRequest.demand_pool_id, DemandRequest.raw_item_text)
        .where(DemandRequest.demand_pool_id.in_(dp_ids))
        .order_by(DemandRequest.created_at.desc())
    )
    samples_by_pool: dict[str, list[str]] = defaultdict(list)
    for dp_id, raw_txt in req_res.all():
        if len(samples_by_pool[dp_id]) < 3:
            samples_by_pool[dp_id].append(raw_txt)

    items = [_format_demand_pool(dp, samples_by_pool.get(dp.id, [])) for dp in pools]
    return ok_response({"items": items})


@router.post("/requests")
async def submit_demand_request(
    req: CreateDemandRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(require_student_buyer),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Upload a student item wishlist (zero location fields) -> AI auto-sorts & cross-matches!"""
    demand_limiter: SlidingWindowRateLimiter = getattr(
        request.app.state, "demand_limiter", _default_demand_limiter
    )
    if not await demand_limiter.check(f"demand_req:{actor.user_id}"):
        raise AppError("RATE_LIMITED", "Too many item requests. Please wait a minute.", status_code=429)

    # Release read transaction opened by auth dependency before outbound Gemini HTTP I/O
    await db.rollback()
    ai_http_client = getattr(request.app.state, "ai_http_client", None)
    sorted_item = await sort_campus_item(req.raw_item_text, settings, http_client=ai_http_client)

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
            .returning(DemandPool)
        )
        demand_pool = (await db.execute(stmt)).scalar_one()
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
    req_id = new_id()
    demand_req = DemandRequest(
        id=req_id,
        demand_pool_id=demand_pool.id,
        student_id=actor.user_id,
        raw_item_text=req.raw_item_text.strip(),
        quantity=req.quantity,
        target_price_kobo=req.target_price_kobo,
        ai_source=sorted_item.ai_source,
    )
    db.add(demand_req)
    await db.commit()

    # Cross-match active non-expired FUNDING/ESCROWED Supply Pools from VERIFIED suppliers only
    now = datetime.now(timezone.utc)
    match_res = await db.execute(
        select(SupplyPool)
        .join(Supplier, Supplier.id == SupplyPool.supplier_id)
        .where(
            SupplyPool.normalized_item_key == sorted_item.normalized_item_key,
            SupplyPool.status.in_(("FUNDING", "ESCROWED_LOCKED")),
            SupplyPool.payout_status == "NONE",
            SupplyPool.paid_slots < SupplyPool.max_slots,
            SupplyPool.funding_deadline > now,
            Supplier.status == "VERIFIED",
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

    samples_res = await db.execute(
        select(DemandRequest.raw_item_text)
        .where(DemandRequest.demand_pool_id == demand_pool.id)
        .order_by(DemandRequest.created_at.desc())
        .limit(3)
    )
    dp_payload = _format_demand_pool(demand_pool, [r[0] for r in samples_res.all()])

    return ok_response(
        {
            "request_id": req_id,
            "ai_source": sorted_item.ai_source,
            "category": sorted_item.category,
            "normalized_item_key": sorted_item.normalized_item_key,
            "demand_pool": dp_payload,
            "matched_supply_pools": matched_pools,
        },
        status_code=201,
    )
