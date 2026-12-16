"""Admin Moderation, Batch Overview, Atomic Approve/Strike/Ban, Unlock & Settlement Controls."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_db, get_domain_port, get_novac, require_admin
from backend.errors import AppError, ok_response
from backend.models import BannedIdentifier, EscrowLedgerEvent, SlotOrder, Supplier, SupplyPool, User
from backend.schemas import (
    BanSupplierRequest,
    ReconcilePayoutRequest,
    ResolveDisputeRequest,
    compute_name_match,
    iso_utc,
    mask_external_ref,
    normalize_ng_phone,
)
from backend.services.escrow import (
    ban_supplier_and_blacklist,
    build_supplier_summary,
    orchestrate_pool_payout,
    orchestrate_pool_refunds,
    record_ledger_event_idempotent,
    serialize_supply_pools_batch,
)
from payments.contracts import AuthenticatedActor, NovacGatewayPort, PaymentDomainPort, TransferResult

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
async def get_admin_overview(
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Perf 3: Constant O(1) batch serialization across active & disputed pools."""
    pending_res = await db.execute(
        select(Supplier)
        .where(Supplier.status == "PENDING_APPROVAL")
        .order_by(Supplier.created_at.asc())
    )
    pending_rows = list(pending_res.scalars().all())
    owner_ids = [s.user_id for s in pending_rows]
    owners_by_id: dict[str, User] = {}
    if owner_ids:
        owners_res = await db.execute(select(User).where(User.id.in_(owner_ids)))
        owners_by_id = {u.id: u for u in owners_res.scalars().all()}

    pending_suppliers = []
    for s in pending_rows:
        owner = owners_by_id.get(s.user_id)
        owner_name = owner.full_name if owner else ""
        pending_suppliers.append(
            {
                "id": s.id,
                "supplier_type": s.supplier_type,
                "business_name": s.business_name,
                "whatsapp_phone": s.whatsapp_phone,
                "campus_landmark": s.campus_landmark,
                "bank_code": s.bank_code,
                "bank_name": s.bank_name,
                "account_number": s.account_number,
                "verified_account_name": s.verified_account_name,
                "owner_full_name": owner_name,
                "owner_email": owner.email if owner else None,
                "owner_matric_no": owner.matric_no if owner else None,
                "owner_auth_provider": (getattr(owner, "auth_provider", "OTP") if owner else "OTP"),
                "name_match": compute_name_match(owner_name, s.verified_account_name),
                "status": s.status,
                "bank_verified": bool(s.verified_account_name),
                "created_at": iso_utc(s.created_at),
            }
        )

    supplier_cache: dict[str, dict] = {}
    active_res = await db.execute(
        select(SupplyPool)
        .where(SupplyPool.status.in_(("FUNDING", "ESCROWED_LOCKED", "READY_FOR_PICKUP")))
        .order_by(SupplyPool.created_at.desc())
        .limit(50)
    )
    active_pools = await serialize_supply_pools_batch(
        db, list(active_res.scalars().all()), actor, supplier_cache=supplier_cache
    )

    disputed_res = await db.execute(
        select(SupplyPool)
        .where(SupplyPool.status == "DISPUTED")
        .order_by(SupplyPool.created_at.desc())
        .limit(50)
    )
    disputed_pools = await serialize_supply_pools_batch(
        db, list(disputed_res.scalars().all()), actor, supplier_cache=supplier_cache
    )

    ledger_res = await db.execute(
        select(EscrowLedgerEvent).order_by(EscrowLedgerEvent.created_at.desc()).limit(25)
    )
    recent_ledger_events = [
        {
            "id": ev.id,
            "supply_pool_id": ev.supply_pool_id,
            "event_type": ev.event_type,
            "amount_kobo": ev.amount_kobo,
            "external_ref": mask_external_ref(ev.external_ref),
            "created_at": iso_utc(ev.created_at),
        }
        for ev in ledger_res.scalars().all()
    ]

    return ok_response(
        {
            "pending_suppliers": pending_suppliers,
            "active_pools": active_pools,
            "disputed_pools": disputed_pools,
            "recent_ledger_events": recent_ledger_events,
        }
    )


@router.post("/suppliers/{supplier_id}/approve")
async def approve_supplier(
    supplier_id: str,
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """P1 #6: Atomic conditional approve so a concurrent BANNED status can never be overwritten."""
    supplier = await db.get(Supplier, supplier_id)
    if supplier is None:
        raise AppError("NOT_FOUND", "Supplier not found.", status_code=404)

    # Re-verify blacklist right before approval (prevents approving an application banned while pending)
    owner = await db.get(User, supplier.user_id)
    ban_checks = [
        ("BANK_ACCOUNT", f"{supplier.bank_code.strip()}:{supplier.account_number.strip()}".lower()),
        ("PHONE", normalize_ng_phone(supplier.whatsapp_phone)),
    ]
    if owner is not None:
        if owner.is_banned:
            raise AppError("IDENTIFIER_BANNED", "Supplier owner account is banned.", status_code=403)
        ban_checks.append(("EMAIL", owner.email.strip().lower()))
        if owner.matric_no:
            ban_checks.append(("MATRIC", owner.matric_no.strip().lower()))
    for id_type, id_val in ban_checks:
        ban_hit = await db.execute(
            select(BannedIdentifier.id).where(
                BannedIdentifier.identifier_type == id_type,
                BannedIdentifier.identifier_value == id_val,
            )
        )
        if ban_hit.scalar_one_or_none() is not None:
            raise AppError(
                "IDENTIFIER_BANNED",
                "Cannot approve supplier because one of its identifiers is blacklisted.",
                status_code=403,
            )

    upd = await db.execute(
        update(Supplier)
        .where(Supplier.id == supplier.id, Supplier.status == "PENDING_APPROVAL")
        .values(status="VERIFIED", approved_at=datetime.now(timezone.utc))
    )
    if int(upd.rowcount or 0) == 0:
        raise AppError(
            "FORBIDDEN",
            f"Only PENDING_APPROVAL suppliers can be approved (currently {supplier.status}).",
            status_code=409,
        )

    await db.commit()
    await db.refresh(supplier)
    return ok_response(await build_supplier_summary(db, supplier, include_details=False))


@router.post("/suppliers/{supplier_id}/ban")
async def ban_supplier(
    supplier_id: str,
    req: BanSupplierRequest,
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Ban a pending or verified supplier, revoke user JWT, & blacklist bank/phone/email/matric."""
    supplier = await db.get(Supplier, supplier_id)
    if supplier is None:
        raise AppError("NOT_FOUND", "Supplier not found.", status_code=404)

    await ban_supplier_and_blacklist(db, supplier, req.reason.strip())
    affected_res = await db.execute(
        select(SupplyPool.id).where(
            SupplyPool.supplier_id == supplier.id,
            SupplyPool.status.in_(("FUNDING", "ESCROWED_LOCKED", "READY_FOR_PICKUP", "DISPUTED")),
        )
    )
    affected_active_pool_ids = [str(row[0]) for row in affected_res.all()]
    await db.commit()
    await db.refresh(supplier)

    summary = await build_supplier_summary(db, supplier, include_details=False)
    summary["affected_active_pool_ids"] = affected_active_pool_ids
    return ok_response(summary)


@router.post("/pools/{pool_id}/reset-pickup-lock")
async def reset_pool_pickup_lock(
    pool_id: str,
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin unlock endpoint for pools locked at 10 wrong pickup-code attempts (with ledger audit)."""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    prev_attempts = pool.failed_pickup_attempts
    pool.failed_pickup_attempts = 0
    await record_ledger_event_idempotent(
        db,
        supply_pool_id=pool.id,
        slot_order_id=None,
        event_type="ADMIN_OVERRIDE",
        amount_kobo=0,
        external_ref=f"UNLOCK-{pool.id.replace('-', '')[:8].upper()}",
        idempotency_key=f"unlock:{pool.id}:{secrets.token_hex(4)}",
        metadata={
            "action": "RESET_PICKUP_LOCK",
            "previous_failed_attempts": prev_attempts,
            "admin_user_id": actor.user_id,
        },
    )
    await db.commit()
    return ok_response({"supply_pool_id": pool.id, "failed_pickup_attempts": 0})


@router.post("/pools/{pool_id}/reconcile-payout")
async def reconcile_stuck_payout(
    pool_id: str,
    req: ReconcilePayoutRequest,
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    domain_port: PaymentDomainPort = Depends(get_domain_port),
):
    """Admin recovery for an ambiguous 408/5xx payout frozen in IN_PROGRESS after checking Novac."""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    if pool.payout_status != "IN_PROGRESS" or not pool.payout_reference:
        raise AppError(
            "PAYOUT_NOT_ELIGIBLE",
            f"Only pools with payout_status=IN_PROGRESS can be reconciled (currently {pool.payout_status}).",
            status_code=409,
        )

    note = req.note.strip() or f"Admin reconciled IN_PROGRESS payout as {req.action}."
    is_success = req.action == "MARK_SUCCEEDED"
    payout_ref = pool.payout_reference
    payout_amount_kobo = pool.payout_amount_kobo
    # Release read transaction before nested bridge session writes
    await db.rollback()

    outcome = await domain_port.record_payout_result(
        pool_id,
        TransferResult(
            payout_reference=payout_ref,
            success=is_success,
            simulated_sandbox_fallback=False,
            provider_status="admin_reconciled_succeeded" if is_success else "admin_reconciled_retryable",
            message=note,
            raw_payload={"reconciled_by": actor.user_id, "action": req.action},
        ),
    )

    await record_ledger_event_idempotent(
        db,
        supply_pool_id=pool_id,
        slot_order_id=None,
        event_type="ADMIN_OVERRIDE",
        amount_kobo=0,
        external_ref=payout_ref,
        idempotency_key=f"reconcile:{pool_id}:{req.action}:{secrets.token_hex(4)}",
        metadata={
            "action": req.action,
            "note": note,
            "payout_amount_kobo": payout_amount_kobo if is_success else 0,
            "admin_user_id": actor.user_id,
        },
    )
    await db.commit()
    return ok_response({"action": req.action, **outcome})


@router.post("/pools/{pool_id}/process-expiry")
async def process_pool_expiry(
    pool_id: str,
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    novac: NovacGatewayPort = Depends(get_novac),
    domain_port: PaymentDomainPort = Depends(get_domain_port),
):
    """On-demand deadline expiry trigger -> fires shared Novac Refund orchestration."""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    if pool.status not in ("FUNDING", "EXPIRED_REFUNDED"):
        raise AppError(
            "PAYOUT_NOT_ELIGIBLE",
            f"Only FUNDING pools can expire for auto-refund (currently {pool.status}).",
            status_code=409,
        )
    # Close read transaction before outbound Novac refund I/O + bridge sessions
    await db.rollback()

    outcome = await orchestrate_pool_refunds(
        novac,
        domain_port,
        pool_id,
        reason="Pool funding deadline expired without reaching minimum slots.",
        actor=actor,
        target_pool_status="EXPIRED_REFUNDED",
    )
    return ok_response(outcome)


@router.post("/pools/{pool_id}/resolve-dispute")
async def resolve_pool_dispute(
    pool_id: str,
    req: ResolveDisputeRequest,
    actor: AuthenticatedActor = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    novac: NovacGatewayPort = Depends(get_novac),
    domain_port: PaymentDomainPort = Depends(get_domain_port),
):
    """Resolve DISPUTED pool via shared payout OR refund + atomic strike/auto-ban + ledger reconciliation."""
    pool = await db.get(SupplyPool, pool_id)
    if pool is None:
        raise AppError("NOT_FOUND", "Supply pool not found.", status_code=404)
    if pool.status != "DISPUTED":
        raise AppError(
            "PAYOUT_NOT_ELIGIBLE",
            f"Pool must be in DISPUTED status (currently {pool.status}).",
            status_code=409,
        )
    pool_supplier_id = pool.supplier_id
    # Close read transaction before outbound Novac transfer/refund I/O + bridge sessions
    await db.rollback()

    if req.resolution == "RELEASE_TO_SUPPLIER":
        outcome = await orchestrate_pool_payout(novac, domain_port, pool_id, actor)
        return ok_response({"resolution": req.resolution, **outcome})

    reason = req.note.strip() or "Admin confirmed supplier default on disputed pool."
    refund_outcome = await orchestrate_pool_refunds(
        novac,
        domain_port,
        pool_id,
        reason=reason,
        actor=actor,
        target_pool_status="DEFAULTED_REFUNDED",
    )

    # P1 #9: Account for any already-confirmed principal on a partially delivered defaulted pool
    confirmed_amt_res = await db.execute(
        select(func.coalesce(func.sum(SlotOrder.unit_price_kobo * SlotOrder.quantity), 0)).where(
            SlotOrder.supply_pool_id == pool_id,
            SlotOrder.status == "CONFIRMED_RECEIVED",
        )
    )
    confirmed_principal_kobo = int(confirmed_amt_res.scalar_one() or 0)
    if confirmed_principal_kobo > 0:
        await record_ledger_event_idempotent(
            db,
            supply_pool_id=pool_id,
            slot_order_id=None,
            event_type="PARTIAL_CONFIRMED_HOLD",
            amount_kobo=confirmed_principal_kobo,
            external_ref=f"HOLD-{pool_id.replace('-', '')[:8].upper()}",
            idempotency_key=f"partial_hold:{pool_id}",
            metadata={"note": "Confirmed delivered slots held pending platform reconciliation"},
        )

    # M1 + P4: Strictly once-per-pool atomic SQL strike increment + auto-ban at >= 2!
    strike_inserted = await record_ledger_event_idempotent(
        db,
        supply_pool_id=pool_id,
        slot_order_id=None,
        event_type="ADMIN_OVERRIDE",
        amount_kobo=0,
        external_ref=f"STRIKE-{pool_id.replace('-', '')[:8].upper()}",
        idempotency_key=f"strike:{pool_id}",
        metadata={"resolution": req.resolution, "note": reason},
    )
    supplier = await db.get(Supplier, pool_supplier_id)
    if supplier is not None and strike_inserted:
        await db.execute(
            update(Supplier)
            .where(Supplier.id == supplier.id)
            .values(strikes_count=Supplier.strikes_count + 1)
        )
        await db.flush()
        await db.refresh(supplier)
        if supplier.strikes_count >= 2:
            await ban_supplier_and_blacklist(
                db, supplier, f"Auto-banned after {supplier.strikes_count} defaults ({reason})"
            )
    await db.commit()

    strikes_count = supplier.strikes_count if supplier else 0
    supplier_status = supplier.status if supplier else None

    return ok_response(
        {
            "resolution": req.resolution,
            **refund_outcome,
            "confirmed_principal_held_kobo": confirmed_principal_kobo,
            "supplier_strikes_count": strikes_count,
            "supplier_status": supplier_status,
        }
    )
