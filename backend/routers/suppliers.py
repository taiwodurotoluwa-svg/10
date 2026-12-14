"""Supplier onboarding (with live Novac Bank Verify), top suppliers, public profile & private dashboard."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_current_actor, get_db, get_novac
from backend.errors import AppError, ok_response
from backend.models import BannedIdentifier, SlotOrder, Supplier, SupplyPool, User
from backend.schemas import ApplySupplierRequest
from backend.services.escrow import build_supplier_summary, serialize_supply_pool
from payments.contracts import AuthenticatedActor, NovacGatewayPort
from payments.exceptions import NovacApiError

router = APIRouter(prefix="/api/suppliers", tags=["suppliers"])

_OAU_MATRIC_RE = re.compile(r"^[A-Z]{2,4}/\d{4}/\d{3,4}$")


@router.get("/top")
async def get_top_suppliers(db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(Supplier).where(Supplier.status == "VERIFIED").order_by(Supplier.created_at.asc())
    )
    suppliers = res.scalars().all()
    summaries = [
        await build_supplier_summary(db, sup, include_details=True) for sup in suppliers
    ]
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

    # Private total revenue (settled payouts) + active pending escrow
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
    supplier_cache = {supplier.id: summary}
    owned_pools = [
        await serialize_supply_pool(db, pool, actor, supplier_cache=supplier_cache)
        for pool in pools_res.scalars().all()
    ]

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
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    novac: NovacGatewayPort = Depends(get_novac),
):
    """Onboard a Campus Vendor or OAU Student Vendor with live Novac Bank Verification + blacklist check."""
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

    matric_clean = (req.matric_no or user.matric_no or "").strip().upper() or None
    if req.supplier_type == "STUDENT_VENDOR":
        if not matric_clean or not _OAU_MATRIC_RE.fullmatch(matric_clean):
            raise AppError(
                "INVALID_MATRIC_FORMAT",
                "Student vendors must have a valid OAU matric number (e.g. CSC/2023/045).",
                status_code=400,
            )

    bank_key = f"{req.bank_code.strip()}:{req.account_number.strip()}".lower()
    phone_key = req.whatsapp_phone.strip().lower()
    email_key = user.email.strip().lower()

    # Check anti-alt-account blacklist (bank account, phone, email, matric)
    checks = [
        ("BANK_ACCOUNT", bank_key),
        ("PHONE", phone_key),
        ("EMAIL", email_key),
    ]
    if matric_clean:
        checks.append(("MATRIC", matric_clean.lower()))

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

    # Live bank identity verification via Goodness's NovacGatewayPort!
    try:
        verified_bank = await novac.verify_bank_account(
            req.bank_code.strip(), req.account_number.strip(), "NGN"
        )
    except NovacApiError as exc:
        raise AppError("NOVAC_API_ERROR", exc.message, status_code=exc.status_code) from exc

    supplier = Supplier(
        user_id=user.id,
        supplier_type=req.supplier_type,
        business_name=req.business_name.strip(),
        whatsapp_phone=req.whatsapp_phone.strip(),
        campus_landmark=req.campus_landmark.strip(),
        bank_code=verified_bank.bank_code,
        bank_name=req.bank_name.strip(),
        account_number=verified_bank.account_number,
        verified_account_name=verified_bank.verified_account_name,
        status="PENDING_APPROVAL",
        strikes_count=0,
    )
    db.add(supplier)
    await db.commit()
    await db.refresh(supplier)

    summary = await build_supplier_summary(db, supplier, include_details=False)
    return ok_response(summary, status_code=201)
