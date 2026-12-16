"""Supplier onboarding (zero IDLE IN TRANSACTION across Novac I/O), O(1) top suppliers & dashboard."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_current_actor, get_db, get_novac
from backend.errors import AppError, ok_response
from backend.models import BannedIdentifier, SlotOrder, Supplier, SupplyPool, User
from backend.schemas import ApplySupplierRequest, compute_name_match, normalize_ng_phone
from backend.services.escrow import (
    build_supplier_summaries_batch,
    build_supplier_summary,
    serialize_supply_pools_batch,
)
from payments.contracts import AuthenticatedActor, NovacGatewayPort
from payments.exceptions import NovacApiError
from payments.rate_limit import SlidingWindowRateLimiter

router = APIRouter(prefix="/api/suppliers", tags=["suppliers"])

_OAU_MATRIC_RE = re.compile(r"^[A-Z]{2,4}/\d{4}/\d{3,4}$")
_default_apply_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60.0)


@router.get("/top")
async def get_top_suppliers(db: AsyncSession = Depends(get_db)):
    """O(1)-query batch top verified suppliers (eliminates 6*S N+1 storm on Neon!)."""
    res = await db.execute(
        select(Supplier).where(Supplier.status == "VERIFIED").order_by(Supplier.created_at.asc())
    )
    suppliers = list(res.scalars().all())
    summaries_map = await build_supplier_summaries_batch(db, suppliers, include_details=True)
    summaries = list(summaries_map.values())
    summaries.sort(
        key=lambda s: (s["avg_rating"], s["fulfillment_rate_pct"], s["total_units_sold"]),
        reverse=True,
    )
    return ok_response({"items": summaries[:10]})


@router.get("/me/dashboard")
async def get_my_supplier_dashboard(
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
):
    if not actor.supplier_id:
        raise AppError(
            "NOT_FOUND",
            "No supplier profile linked to your account yet. Apply via /api/suppliers/apply.",
            status_code=404,
        )

    supplier = await db.get(Supplier, actor.supplier_id)
    if supplier is None:
        raise AppError("NOT_FOUND", "Supplier profile not found.", status_code=404)

    summary = await build_supplier_summary(db, supplier, include_details=True)

    rev_res = await db.execute(
        select(func.coalesce(func.sum(SupplyPool.payout_amount_kobo), 0)).where(
            SupplyPool.supplier_id == supplier.id,
            SupplyPool.status == "SETTLED",
        )
    )
    total_revenue_kobo = int(rev_res.scalar_one() or 0)

    escrow_res = await db.execute(
        select(func.coalesce(func.sum(SlotOrder.unit_price_kobo * SlotOrder.quantity), 0))
        .join(SupplyPool, SlotOrder.supply_pool_id == SupplyPool.id)
        .where(
            SupplyPool.supplier_id == supplier.id,
            SupplyPool.status.in_(("FUNDING", "ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED")),
            SlotOrder.status.in_(("PAID_IN_ESCROW", "CONFIRMED_RECEIVED", "DISPUTED")),
        )
    )
    pending_escrow_kobo = int(escrow_res.scalar_one() or 0)

    pools_res = await db.execute(
        select(SupplyPool)
        .where(SupplyPool.supplier_id == supplier.id)
        .order_by(SupplyPool.created_at.desc())
    )
    owned_pools = await serialize_supply_pools_batch(
        db, list(pools_res.scalars().all()), actor, supplier_cache={supplier.id: summary}
    )

    return ok_response(
        {
            "supplier": summary,
            "total_revenue_kobo": total_revenue_kobo,
            "pending_escrow_kobo": pending_escrow_kobo,
            "owned_pools": owned_pools,
        }
    )


@router.get("/{supplier_id}")
async def get_supplier_profile(supplier_id: str, db: AsyncSession = Depends(get_db)):
    supplier = await db.get(Supplier, supplier_id)
    if supplier is None:
        raise AppError("NOT_FOUND", "Supplier not found.", status_code=404)
    summary = await build_supplier_summary(db, supplier, include_details=True)
    return ok_response(summary)


@router.post("/apply")
async def apply_as_supplier(
    req: ApplySupplierRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    novac: NovacGatewayPort = Depends(get_novac),
):
    """Onboard Campus/Student Vendor with rate limit, blacklist check, & no open DB txn during Novac I/O (P2 #14)."""
    if actor.role == "ADMIN":
        raise AppError("FORBIDDEN", "Admin accounts cannot apply as suppliers.", status_code=403)

    apply_limiter: SlidingWindowRateLimiter = getattr(
        request.app.state, "apply_limiter", _default_apply_limiter
    )
    if not await apply_limiter.check(f"sup_apply:{actor.user_id}"):
        raise AppError(
            "RATE_LIMITED",
            "Too many supplier verification attempts. Please wait a minute.",
            status_code=429,
        )

    existing_res = await db.execute(select(Supplier).where(Supplier.user_id == actor.user_id))
    if existing_res.scalar_one_or_none() is not None:
        raise AppError(
            "FORBIDDEN",
            "Your account already has a supplier profile submitted.",
            status_code=409,
        )

    user = await db.get(User, actor.user_id)
    if user is None:
        raise AppError("UNAUTHORIZED", "User not found.", status_code=401)

    user_matric = (user.matric_no or "").strip().upper() or None
    req_matric = (req.matric_no or "").strip().upper() or None
    if req.supplier_type == "STUDENT_VENDOR":
        if (
            user.role != "STUDENT"
            or not user.is_verified
            or not user_matric
            or not _OAU_MATRIC_RE.fullmatch(user_matric)
        ):
            raise AppError(
                "FORBIDDEN",
                "Student vendor applications require a verified OAU student account with a valid matric number.",
                status_code=403,
            )
        if req_matric and req_matric != user_matric:
            raise AppError(
                "INVALID_MATRIC_FORMAT",
                "Submitted matric number must match your verified student account.",
                status_code=400,
            )

    normalized_phone = normalize_ng_phone(req.whatsapp_phone)
    bank_code = req.bank_code.strip()
    account_number = req.account_number.strip()
    bank_key = f"{bank_code}:{account_number}".lower()
    email_key = user.email.strip().lower()

    checks = [
        ("BANK_ACCOUNT", bank_key),
        ("PHONE", normalized_phone),
        ("EMAIL", email_key),
    ]
    if user_matric:
        checks.append(("MATRIC", user_matric.lower()))
    if req_matric and req_matric != user_matric:
        checks.append(("MATRIC", req_matric.lower()))

    for id_type, id_val in checks:
        ban_res = await db.execute(
            select(BannedIdentifier).where(
                BannedIdentifier.identifier_type == id_type,
                BannedIdentifier.identifier_value == id_val,
            )
        )
        if ban_res.scalar_one_or_none() is not None:
            raise AppError(
                "IDENTIFIER_BANNED",
                "This bank account, phone number, email, or matric number is blacklisted.",
                status_code=403,
            )

    # Release read transaction cleanly BEFORE outbound Novac HTTP I/O (no IDLE IN TRANSACTION!)
    user_id_str = user.id
    owner_full_name = user.full_name
    await db.rollback()

    try:
        verified_bank = await novac.verify_bank_account(bank_code, account_number, "NGN")
    except NovacApiError as exc:
        raise AppError("NOVAC_API_ERROR", exc.message, status_code=exc.status_code) from exc

    # Re-check blacklist AFTER Novac I/O using canonicalized bank_code:account_number (closes TOCTOU!)
    post_checks = [
        ("BANK_ACCOUNT", f"{verified_bank.bank_code.strip()}:{verified_bank.account_number.strip()}".lower()),
        ("PHONE", normalized_phone),
        ("EMAIL", email_key),
    ]
    if user_matric:
        post_checks.append(("MATRIC", user_matric.lower()))
    for id_type, id_val in post_checks:
        ban_res = await db.execute(
            select(BannedIdentifier).where(
                BannedIdentifier.identifier_type == id_type,
                BannedIdentifier.identifier_value == id_val,
            )
        )
        if ban_res.scalar_one_or_none() is not None:
            raise AppError(
                "IDENTIFIER_BANNED",
                "This bank account, phone number, email, or matric number is blacklisted.",
                status_code=403,
            )

    supplier = Supplier(
        user_id=user_id_str,
        supplier_type=req.supplier_type,
        business_name=req.business_name.strip(),
        whatsapp_phone=normalized_phone,
        campus_landmark=req.campus_landmark.strip(),
        bank_code=verified_bank.bank_code,
        bank_name=req.bank_name.strip(),
        account_number=verified_bank.account_number,
        verified_account_name=verified_bank.verified_account_name,
        status="PENDING_APPROVAL",
        strikes_count=0,
    )
    db.add(supplier)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            "FORBIDDEN",
            "This user account or bank account is already linked to an active supplier profile.",
            status_code=409,
        ) from exc
    await db.refresh(supplier)

    summary = await build_supplier_summary(db, supplier, include_details=False)
    summary["name_match"] = compute_name_match(owner_full_name, verified_bank.verified_account_name)
    return ok_response(summary, status_code=201)
