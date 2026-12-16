"""End-to-end backend + Goodness payments router integration test suite (`D1`–`D5`).

Verifies every Principal Engineer audit finding (`F1`–`F14`):
- F1: Masked ledger refs + 403 pickup-code theft block on `/api/payments/verify/{ref}`
- F2: Hold rollback on Novac initiate failure + 1-arg `record_refund_result`
- F3: Single-tranche retry-safe payouts + Admin dispute payout override
- F4: Mandatory amount equality assertion + `AMOUNT_MISMATCH` ledger logging
- F5: Per-pool `failed_pickup_attempts` lockout at 10 + unique scoped pickup codes
- F7: Neon/Supabase `DATABASE_URL` `asyncpg` SSL sanitization
- F9: Partial-failure convergent batch refunds via shared orchestration
- F10: `STUDENT_VENDOR` dual buy+sell access (`supplier_status == 'VERIFIED'`)
- F12: Tightened rating rule (`CONFIRMED_RECEIVED` OR paid `DEFAULTED_REFUNDED`)
- Blocker 1 & 2: Concurrent webhook+verify idempotency + late overbook auto-refund
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import update

from backend.config import Settings
from backend.database import create_engine_and_sessionmaker, init_db, sanitize_database_url
from backend.main import create_app
from backend.models import SlotOrder, SupplyPool
from backend.seed import (
    POOL_BUS_ID,
    POOL_DISPUTED_EGGS_ID,
    POOL_LABCOAT_ID,
    POOL_RICE_ID,
    SUPPLIER_PENDING_ID,
    det_id,
    seed_database,
)
from backend.services.ai_sorter import deterministic_sort
from payments.exceptions import NovacApiError
from payments.mock_novac import MockNovacClient


@pytest_asyncio.fixture
async def test_env(tmp_path):
    db_file = tmp_path / "test_escrow.db"
    settings = Settings(
        DATABASE_URL=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        JWT_SECRET="unit-test-jwt-secret-key-at-least-32-chars",
        SANDBOX_SHOW_OTP_HINT=True,
        FRONTEND_URL="https://oau-bulkbuy.vercel.app",
        CORS_ORIGINS="http://localhost:5173,https://oau-bulkbuy.vercel.app",
        GEMINI_API_KEY="",
        USE_MOCK_NOVAC=True,
        AUTO_SEED=True,
    )
    novac = MockNovacClient()
    engine, session_factory = create_engine_and_sessionmaker(settings.DATABASE_URL)
    await init_db(engine)
    async with session_factory() as s:
        await seed_database(s)

    app = create_app(
        settings=settings,
        novac_client=novac,
        engine_override=(engine, session_factory),
        auto_seed=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, novac, session_factory

    await engine.dispose()


async def _sandbox_headers(client: httpx.AsyncClient, role: str) -> dict[str, str]:
    resp = await client.post("/api/auth/sandbox-login", json={"role": role})
    assert resp.status_code == 200, resp.text
    token = resp.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_f7_and_m10_database_url_sanitization():
    neon_url = (
        "postgresql://user:pass@ep-cool-host.us-east-2.aws.neon.tech:6543/neondb"
        "?sslmode=require&channel_binding=require&pgbouncer=true&sslrootcert=system&connection_limit=10"
    )
    clean_url, connect_args = sanitize_database_url(neon_url)
    assert clean_url.startswith("postgresql+asyncpg://")
    for forbidden in ("sslmode", "channel_binding", "pgbouncer", "sslrootcert", "connection_limit"):
        assert forbidden not in clean_url
    assert connect_args.get("ssl") == "require"
    assert connect_args.get("statement_cache_size") == 0


def test_b1_postgres_partial_index_on_conflict_literal():
    """B1: Ensure Postgres ON CONFLICT compiles literal WHERE status = 'OPEN' (not a bind param)."""
    from sqlalchemy import text
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from backend.models import DemandPool

    stmt = (
        pg_insert(DemandPool)
        .values(
            id="id-1",
            normalized_item_key="rice_50kg_bag",
            category="Foodstuffs & Groceries",
            display_title="50kg Rice Bulk Split",
            request_count=1,
            avg_target_price_kobo=1_200_000,
            status="OPEN",
        )
        .on_conflict_do_update(
            index_elements=["normalized_item_key"],
            index_where=text("status = 'OPEN'"),
            set_={"request_count": DemandPool.request_count + 1},
        )
    )
    compiled_sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT (normalized_item_key) WHERE status = 'OPEN' DO UPDATE" in compiled_sql


def test_m3_ai_sorter_word_boundaries():
    """M3: Substring traps must not misclassify campus items."""
    r1 = deterministic_sort("cheap rechargeable fan good price")
    assert r1.normalized_item_key != "rice_50kg_bag"
    assert r1.category == "Hostel & Utilities"

    r2 = deterministic_sort("liquid soap for hostel bathroom")
    assert r2.normalized_item_key != "bus_oau_ibadan"
    assert r2.category == "Essentials"

    r3 = deterministic_sort("biscuit carton bulk pack")
    assert r3.normalized_item_key != "bus_oau_ibadan"
    assert r3.category == "Foodstuffs & Groceries"

    r4 = deterministic_sort("black cotton leggings")
    assert r4.normalized_item_key != "eggs_crate_jumbo"

    r5 = deterministic_sort("water dispenser bottle")
    assert r5.category != "Academics & Lab Gear"


@pytest.mark.asyncio
async def test_health_seeded_pools_and_f1_masked_ledger(test_env):
    client, _novac, session_factory = test_env

    # Re-running seed must be 100% idempotent (uuid.uuid5)
    async with session_factory() as s:
        await seed_database(s)

    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["data"]["status"] == "healthy"

    pools = await client.get("/api/supply-pools")
    assert pools.status_code == 200
    body = pools.json()["data"]
    assert len(body["items"]) >= 5
    assert "category_counts" in body

    rice_resp = await client.get(f"/api/supply-pools/{POOL_RICE_ID}")
    assert rice_resp.status_code == 200
    rice = rice_resp.json()["data"]
    assert rice["supplier"]["business_name"] == "Mama Tobi Wholesale Provisions"
    assert len(rice["escrow_ledger"]) >= 1
    # F1: full Novac reference MUST be masked in public pool ledger!
    assert "***" in rice["escrow_ledger"][0]["external_ref"]
    assert rice["escrow_ledger"][0]["external_ref"] != "OAU-RICE-7F4E2D1C8B"


@pytest.mark.asyncio
async def test_oau_student_email_otp_gate(test_env):
    client, _novac, _sf = test_env

    # Reject non-OAU Gmail
    bad_email = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "outsider@gmail.com",
            "matric_no": "CSC/2023/111",
            "full_name": "Outsider User",
        },
    )
    assert bad_email.status_code == 400
    assert bad_email.json()["error"]["code"] == "INVALID_OAU_EMAIL"

    # Reject bad matric format
    bad_matric = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "kemi@student.oauife.edu.ng",
            "matric_no": "BAD-123",
            "full_name": "Kemi Ade",
        },
    )
    assert bad_matric.status_code == 400
    assert bad_matric.json()["error"]["code"] == "INVALID_MATRIC_FORMAT"

    # Valid OAU student OTP flow (single-word name also tests F14 safe split!)
    ok_otp = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "kemi@student.oauife.edu.ng",
            "matric_no": "EEE/2024/088",
            "full_name": "Kemi",
        },
    )
    assert ok_otp.status_code == 200
    otp_code = ok_otp.json()["data"]["demo_otp_hint"]
    assert len(otp_code) == 6

    verify = await client.post(
        "/api/auth/student/verify-otp",
        json={"email": "kemi@student.oauife.edu.ng", "otp": otp_code},
    )
    assert verify.status_code == 200
    token = verify.json()["data"]["access_token"]
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["data"]["matric_no"] == "EEE/2024/088"
    assert me.json()["data"]["is_verified"] is True


@pytest.mark.asyncio
async def test_ai_sorter_demand_cross_match_and_supplier_claim(test_env):
    client, _novac, _sf = test_env
    student_h = await _sandbox_headers(client, "STUDENT")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")

    # 1. Uploading rice request auto-sorts to Foodstuffs & matches open Rice Supply Pool
    r_rice = await client.post(
        "/api/demand-pools/requests",
        headers=student_h,
        json={
            "raw_item_text": "I want 10kg Mama Gold rice max 13k",
            "quantity": 1,
            "target_price_kobo": 1_300_000,
        },
    )
    assert r_rice.status_code == 201, r_rice.text
    d_rice = r_rice.json()["data"]
    assert d_rice["category"] == "Foodstuffs & Groceries"
    assert d_rice["normalized_item_key"] == "rice_50kg_bag"
    assert any(m["id"] == POOL_RICE_ID for m in d_rice["matched_supply_pools"])

    # 2. Uploading Indomie increments existing open Demand Pool
    r_indomie = await client.post(
        "/api/demand-pools/requests",
        headers=student_h,
        json={
            "raw_item_text": "Need 1 carton Indomie super pack",
            "quantity": 1,
            "target_price_kobo": 1_050_000,
        },
    )
    assert r_indomie.status_code == 201
    demand_pool_id = r_indomie.json()["data"]["demand_pool"]["id"]
    assert r_indomie.json()["data"]["demand_pool"]["request_count"] == 10

    # 3. Verified Supplier claims & converts that Demand Pool into a live Supply Pool
    r_claim = await client.post(
        "/api/supply-pools",
        headers=supplier_h,
        json={
            "title": "Indomie Super Pack Bulk Carton Split",
            "description": "Wholesale cartons straight from Mayfair depot.",
            "image_url": "",
            "pickup_location": "SUB Car Park",
            "pickup_window": "24 hrs after pool fills",
            "solo_price_kobo": 1_250_000,
            "slot_price_kobo": 1_000_000,
            "min_slots": 2,
            "max_slots": 4,
            "funding_deadline_hours": 48,
            "demand_pool_id": demand_pool_id,
        },
    )
    assert r_claim.status_code == 201, r_claim.text
    assert r_claim.json()["data"]["normalized_item_key"] == "indomie_super_pack_carton"

    # Demand pool is no longer OPEN
    open_demands = await client.get("/api/demand-pools?status=OPEN")
    assert all(dp["id"] != demand_pool_id for dp in open_demands.json()["data"]["items"])


@pytest.mark.asyncio
async def test_f10_student_vendor_can_both_sell_and_buy(test_env):
    client, _novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")

    # Register a fresh OAU student
    otp_res = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "tolu.vendor@student.oauife.edu.ng",
            "matric_no": "CPE/2023/077",
            "full_name": "Tolu Vendor",
        },
    )
    otp = otp_res.json()["data"]["demo_otp_hint"]
    tok = (
        await client.post(
            "/api/auth/student/verify-otp",
            json={"email": "tolu.vendor@student.oauife.edu.ng", "otp": otp},
        )
    ).json()["data"]["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    # P1 #8: Reusing an existing active supplier's bank account (Mama Tobi: 000014 / 0123456789) MUST fail (409)!
    dup_bank = await client.post(
        "/api/suppliers/apply",
        headers=h,
        json={
            "supplier_type": "STUDENT_VENDOR",
            "business_name": "Tolu Duplicate Bank Attempt",
            "whatsapp_phone": "08023334455",
            "campus_landmark": "Angola Hall Gate",
            "matric_no": "CPE/2023/077",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "0123456789",
        },
    )
    assert dup_bank.status_code == 409

    # Apply as STUDENT_VENDOR with a unique bank account (calls MockNovacClient.verify_bank_account live!)
    apply_res = await client.post(
        "/api/suppliers/apply",
        headers=h,
        json={
            "supplier_type": "STUDENT_VENDOR",
            "business_name": "Tolu Campus Calculators",
            "whatsapp_phone": "08023334455",
            "campus_landmark": "Angola Hall Gate",
            "matric_no": "CPE/2023/077",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "0111222333",
        },
    )
    assert apply_res.status_code == 201, apply_res.text
    sup_id = apply_res.json()["data"]["id"]
    assert apply_res.json()["data"]["status"] == "PENDING_APPROVAL"

    # Cannot publish before approval
    blocked_pub = await client.post(
        "/api/supply-pools",
        headers=h,
        json={
            "title": "Casio fx-991EX Bulk Pack",
            "description": "Original Casio calculators for engineering exams.",
            "pickup_location": "Angola Hall Gate",
            "pickup_window": "Tomorrow 4 PM",
            "solo_price_kobo": 2_200_000,
            "slot_price_kobo": 1_800_000,
            "min_slots": 2,
            "max_slots": 2,
        },
    )
    assert blocked_pub.status_code == 403

    # Admin approves -> now Tolu can BOTH publish a Supply Pool AND buy a slot in another pool!
    approve = await client.post(f"/api/admin/suppliers/{sup_id}/approve", headers=admin_h)
    assert approve.status_code == 200

    pub_ok = await client.post(
        "/api/supply-pools",
        headers=h,
        json={
            "title": "Casio fx-991EX Bulk Pack",
            "description": "Original Casio calculators for engineering exams.",
            "pickup_location": "Angola Hall Gate",
            "pickup_window": "Tomorrow 4 PM",
            "solo_price_kobo": 2_200_000,
            "slot_price_kobo": 1_800_000,
            "min_slots": 2,
            "max_slots": 2,
        },
    )
    assert pub_ok.status_code == 201

    buy_ok = await client.post(
        "/api/payments/initiate",
        headers=h,
        json={"supply_pool_id": POOL_RICE_ID, "quantity": 1},
    )
    assert buy_ok.status_code == 200, buy_ok.text


@pytest.mark.asyncio
async def test_f1_f2_f4_checkout_rollback_theft_block_amount_mismatch_and_race(test_env):
    client, novac, _sf = test_env
    student_h = await _sandbox_headers(client, "STUDENT")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")

    # Create a 1-slot pool to test hold rollback + race + overbook
    pool_res = await client.post(
        "/api/supply-pools",
        headers=supplier_h,
        json={
            "title": "Quick Rice Test Pool",
            "description": "Single-slot test pool for hold rollback and race verification.",
            "pickup_location": "SUB Car Park",
            "pickup_window": "Today 5 PM",
            "solo_price_kobo": 1_500_000,
            "slot_price_kobo": 1_000_000,
            "min_slots": 1,
            "max_slots": 1,
        },
    )
    pool_id = pool_res.json()["data"]["id"]

    # F2: Novac initiate fails -> hold MUST be rolled back so next checkout succeeds!
    novac.fail_next_initiate = True
    failed_init = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": pool_id, "quantity": 1},
    )
    assert failed_init.status_code == 502

    # Retry immediately succeeds because hold was released!
    ok_init = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": pool_id, "quantity": 1},
    )
    assert ok_init.status_code == 200, ok_init.text
    ref = ok_init.json()["data"]["novac_reference"]

    # F1: Malicious supplier trying to steal buyer's pickup_code via /verify/{ref} gets 403!
    steal = await client.get(f"/api/payments/verify/{ref}", headers=supplier_h)
    assert steal.status_code == 403
    assert steal.json()["error"]["code"] == "FORBIDDEN"

    # F4: Amount mismatch from Novac verify is rejected & logged
    await novac.set_transaction_status(ref, "SUCCESS", amount_kobo=500_000)
    mismatch = await client.get(f"/api/payments/verify/{ref}", headers=student_h)
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "NOVAC_API_ERROR"

    # Restore exact total amount and fire webhook + student verify concurrently (Blocker 1!)
    await novac.set_transaction_status(ref, "SUCCESS", amount_kobo=ok_init.json()["data"]["total_paid_kobo"])
    v_res, w_res = await asyncio.gather(
        client.get(f"/api/payments/verify/{ref}", headers=student_h),
        client.post(
            "/api/payments/webhooks/novac",
            json={"event": "charge.success", "data": {"transactionReference": ref}},
        ),
    )
    assert v_res.status_code == 200
    assert w_res.status_code == 200
    assert v_res.json()["data"]["status"] == "PAID_IN_ESCROW"
    assert v_res.json()["data"]["pickup_code"].startswith("OAU-")

    # Pool paid_slots MUST be exactly 1 (never double-credited to 2!) and status ESCROWED_LOCKED
    pool_after = (await client.get(f"/api/supply-pools/{pool_id}", headers=student_h)).json()["data"]
    assert pool_after["paid_slots"] == 1
    assert pool_after["status"] == "ESCROWED_LOCKED"


@pytest.mark.asyncio
async def test_blocker2_late_overbook_triggers_auto_refund(test_env):
    client, novac, session_factory = test_env
    student_h = await _sandbox_headers(client, "STUDENT")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")

    pool_id = (
        await client.post(
            "/api/supply-pools",
            headers=supplier_h,
            json={
                "title": "Overbook Test Rice Pool",
                "description": "1-slot pool to test expired hold + late payment auto-refund.",
                "pickup_location": "SUB",
                "pickup_window": "Tomorrow",
                "solo_price_kobo": 1_500_000,
                "slot_price_kobo": 1_000_000,
                "min_slots": 1,
                "max_slots": 1,
            },
        )
    ).json()["data"]["id"]

    # Student 1 starts checkout
    init1 = (
        await client.post(
            "/api/payments/initiate",
            headers=student_h,
            json={"supply_pool_id": pool_id, "quantity": 1},
        )
    ).json()["data"]

    # Expire student 1's hold in DB so another checkout is allowed
    async with session_factory() as s:
        await s.execute(
            update(SlotOrder)
            .where(SlotOrder.novac_reference == init1["novac_reference"])
            .values(hold_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
        await s.commit()

    # Second checkout expires init1 to EXPIRED_UNPAID and reserves + pays the sole slot
    init2 = (
        await client.post(
            "/api/payments/initiate",
            headers=student_h,
            json={"supply_pool_id": pool_id, "quantity": 1},
        )
    ).json()["data"]
    v2 = await client.get(f"/api/payments/verify/{init2['novac_reference']}", headers=student_h)
    assert v2.status_code == 200
    assert v2.json()["data"]["status"] == "PAID_IN_ESCROW"

    # B2: NO manual DB hack! init1 is genuinely EXPIRED_UNPAID in DB when late Novac verify arrives,
    # and mark_payment_verified MUST claim it and trigger automatic Novac refund!
    v1 = await client.get(f"/api/payments/verify/{init1['novac_reference']}", headers=student_h)
    assert v1.status_code == 200
    assert v1.json()["data"]["status"] == "REFUNDED"
    assert len(novac.refunds) == 1


@pytest.mark.asyncio
async def test_f3_f5_f12_pickup_lockout_payout_retry_and_rating(test_env):
    client, novac, _sf = test_env
    student_h = await _sandbox_headers(client, "STUDENT")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")

    pool_id = (
        await client.post(
            "/api/supply-pools",
            headers=supplier_h,
            json={
                "title": "Micro Past Questions Pack",
                "description": "1-slot pool testing pickup confirm, retryable payout, and rating.",
                "pickup_location": "White House",
                "pickup_window": "Today 3 PM",
                "solo_price_kobo": 25_000,
                "slot_price_kobo": 10_000,
                "min_slots": 1,
                "max_slots": 1,
            },
        )
    ).json()["data"]["id"]

    # Join & verify
    init = (
        await client.post(
            "/api/payments/initiate",
            headers=student_h,
            json={"supply_pool_id": pool_id, "quantity": 1},
        )
    ).json()["data"]
    verified = (
        await client.get(f"/api/payments/verify/{init['novac_reference']}", headers=student_h)
    ).json()["data"]
    pickup_code = verified["pickup_code"]
    order_id = verified["id"]

    # Rating before pickup MUST fail (F12)
    early_rate = await client.post(
        f"/api/orders/{order_id}/rate",
        headers=student_h,
        json={"stars": 5, "comment": "Too early"},
    )
    assert early_rate.status_code == 409
    assert early_rate.json()["error"]["code"] == "RATING_NOT_ALLOWED"

    # Mark ready
    ready = await client.post(f"/api/supply-pools/{pool_id}/mark-ready", headers=supplier_h)
    assert ready.status_code == 200
    assert ready.json()["data"]["status"] == "READY_FOR_PICKUP"

    # F5: Wrong pickup code increments pool.failed_pickup_attempts
    bad_code = await client.post(
        f"/api/supply-pools/{pool_id}/confirm-pickup",
        headers=supplier_h,
        json={"pickup_code": "OAU-ZZZZ"},
    )
    assert bad_code.status_code == 400
    assert bad_code.json()["error"]["code"] == "INVALID_PICKUP_CODE"

    # Valid code confirms pickup
    good_code = await client.post(
        f"/api/supply-pools/{pool_id}/confirm-pickup",
        headers=supplier_h,
        json={"pickup_code": pickup_code},
    )
    assert good_code.status_code == 200
    assert good_code.json()["data"]["payout_eligible"] is True

    # F3: First transfer fails -> FAILED_RETRYABLE -> retry succeeds with SAME payout_reference!
    novac.fail_next_transfer = True
    p1 = await client.post(f"/api/payments/pools/{pool_id}/release", headers=supplier_h)
    assert p1.status_code == 200
    assert p1.json()["data"]["payout_status"] == "FAILED_RETRYABLE"
    ref1 = p1.json()["data"]["payout_reference"]

    p2 = await client.post(f"/api/payments/pools/{pool_id}/release", headers=supplier_h)
    assert p2.status_code == 200
    assert p2.json()["data"]["payout_status"] == "SUCCEEDED"
    assert p2.json()["data"]["pool_status"] == "SETTLED"
    assert p2.json()["data"]["payout_reference"] == ref1

    # Verified buyer rating now succeeds once, then blocks duplicate
    r1 = await client.post(
        f"/api/orders/{order_id}/rate",
        headers=student_h,
        json={"stars": 5, "comment": "Fast and genuine!"},
    )
    assert r1.status_code == 201
    r2 = await client.post(
        f"/api/orders/{order_id}/rate",
        headers=student_h,
        json={"stars": 4, "comment": "Duplicate"},
    )
    assert r2.status_code == 409


@pytest.mark.asyncio
async def test_f9_dispute_refund_strike_auto_ban_and_partial_expiry_convergence(test_env):
    client, novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    student_h = await _sandbox_headers(client, "STUDENT")

    # 1. Admin resolves seeded DISPUTED Eggs pool (Supplier 3 already has 1 strike -> 2nd strike AUTO-BANS!)
    resolve = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "REFUND_AND_STRIKE", "note": "Cracked crates verified"},
    )
    assert resolve.status_code == 200, resolve.text
    res_data = resolve.json()["data"]
    assert res_data["pool_status"] == "DEFAULTED_REFUNDED"
    assert res_data["supplier_strikes_count"] == 2
    assert res_data["supplier_status"] == "BANNED"

    # Paid buyer on defaulted pool CAN leave a 1-star rating (F12)
    my_orders = (await client.get("/api/orders/me", headers=student_h)).json()["data"]["items"]
    eggs_ord = next(o for o in my_orders if o["supply_pool_id"] == POOL_DISPUTED_EGGS_ID)
    assert eggs_ord["allowed_actions"]["can_rate_supplier"] is True
    rate_def = await client.post(
        f"/api/orders/{eggs_ord['id']}/rate",
        headers=student_h,
        json={"stars": 1, "comment": "Cracked crates, refunded via Novac"},
    )
    assert rate_def.status_code == 201

    # 2. F9 Partial-Failure Convergent Batch Refund on Rice Pool (process-expiry)
    # Force refund failure for the seeded order first
    from backend.seed import det_id

    rice_order_id = det_id("order.chinedu.rice.01")
    novac.fail_refund_orders.add(rice_order_id)
    exp1 = await client.post(f"/api/admin/pools/{POOL_RICE_ID}/process-expiry", headers=admin_h)
    assert exp1.status_code == 200
    assert exp1.json()["data"]["failed_count"] == 1
    # Pool MUST NOT prematurely close to EXPIRED_REFUNDED while 1 order is still REFUND_PENDING!
    rice_mid = (await client.get(f"/api/supply-pools/{POOL_RICE_ID}", headers=admin_h)).json()["data"]
    assert rice_mid["status"] == "FUNDING"

    # Clear failure and retry -> now converges cleanly to EXPIRED_REFUNDED!
    novac.fail_refund_orders.remove(rice_order_id)
    exp2 = await client.post(f"/api/admin/pools/{POOL_RICE_ID}/process-expiry", headers=admin_h)
    assert exp2.status_code == 200
    assert exp2.json()["data"]["refunded_count"] == 1
    assert exp2.json()["data"]["pool_status"] == "EXPIRED_REFUNDED"

    # 3. Admin overview & approve pending supplier
    ov = await client.get("/api/admin/overview", headers=admin_h)
    assert ov.status_code == 200
    assert any(s["id"] == SUPPLIER_PENDING_ID for s in ov.json()["data"]["pending_suppliers"])
    app_sup = await client.post(f"/api/admin/suppliers/{SUPPLIER_PENDING_ID}/approve", headers=admin_h)
    assert app_sup.status_code == 200
    assert app_sup.json()["data"]["status"] == "VERIFIED"

    # 4. Anti-alt-account blacklist: new student trying to apply with banned Supplier 3's bank is rejected!
    otp_alt = (
        await client.post(
            "/api/auth/student/request-otp",
            json={
                "email": "alt.scam@student.oauife.edu.ng",
                "matric_no": "SOC/2023/099",
                "full_name": "Alt Account",
            },
        )
    ).json()["data"]["demo_otp_hint"]
    alt_tok = (
        await client.post(
            "/api/auth/student/verify-otp",
            json={"email": "alt.scam@student.oauife.edu.ng", "otp": otp_alt},
        )
    ).json()["data"]["access_token"]
    alt_apply = await client.post(
        "/api/suppliers/apply",
        headers={"Authorization": f"Bearer {alt_tok}"},
        json={
            "supplier_type": "CAMPUS_VENDOR",
            "business_name": "Fresh Renamed Shuttles",
            "whatsapp_phone": "08099998888",
            "campus_landmark": "Campus Gate",
            "bank_code": "000016",
            "bank_name": "FIRST BANK OF NIGERIA",
            "account_number": "2034567890",
        },
    )
    assert alt_apply.status_code == 403
    assert alt_apply.json()["error"]["code"] == "IDENTIFIER_BANNED"


@pytest.mark.asyncio
async def test_f3_admin_dispute_release_and_f5_ten_wrong_codes_lock(test_env):
    client, _novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")
    student_h = await _sandbox_headers(client, "STUDENT")

    # 1. F3: Admin resolves seeded DISPUTED Eggs pool in supplier's favor -> Novac Transfer succeeds!
    rel = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Verified valid crates delivered"},
    )
    assert rel.status_code == 200, rel.text
    assert rel.json()["data"]["pool_status"] == "SETTLED"
    assert rel.json()["data"]["payout_status"] == "SUCCEEDED"

    # 2. F5: 10 wrong pickup codes on owning supplier's READY_FOR_PICKUP pool triggers 423 PICKUP_CODE_LOCKED!
    pool_id = (
        await client.post(
            "/api/supply-pools",
            headers=supplier_h,
            json={
                "title": "Lockout Test Pool",
                "description": "Tests 10 wrong pickup code attempts lock on supply_pools.",
                "pickup_location": "SUB",
                "pickup_window": "Today",
                "solo_price_kobo": 200_000,
                "slot_price_kobo": 100_000,
                "min_slots": 1,
                "max_slots": 1,
            },
        )
    ).json()["data"]["id"]
    init = (
        await client.post(
            "/api/payments/initiate",
            headers=student_h,
            json={"supply_pool_id": pool_id, "quantity": 1},
        )
    ).json()["data"]
    await client.get(f"/api/payments/verify/{init['novac_reference']}", headers=student_h)
    await client.post(f"/api/supply-pools/{pool_id}/mark-ready", headers=supplier_h)

    for attempt in range(1, 11):
        res = await client.post(
            f"/api/supply-pools/{pool_id}/confirm-pickup",
            headers=supplier_h,
            json={"pickup_code": f"OAU-BAD{attempt}"},
        )
        if attempt < 10:
            assert res.status_code == 400
            assert res.json()["error"]["code"] == "INVALID_PICKUP_CODE"
        else:
            assert res.status_code == 423
            assert res.json()["error"]["code"] == "PICKUP_CODE_LOCKED"


@pytest.mark.asyncio
async def test_b3_b4_b5_full_principal_payout_dispute_race_and_4xx_lock_release(test_env):
    client, novac, session_factory = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    student_h = await _sandbox_headers(client, "STUDENT")

    # B3: Seeded Lab Coats pool has 3/4 confirmed (75% >= 70%) -> single-tranche pays FULL 4-slot principal!
    p_res = await client.post(f"/api/payments/pools/{POOL_LABCOAT_ID}/release", headers=admin_h)
    assert p_res.status_code == 200, p_res.text
    p_data = p_res.json()["data"]
    assert p_data["pool_status"] == "SETTLED"
    assert p_data["payout_amount_kobo"] == 4 * 520_000  # 2,080,000 kobo (not 1,560,000!)
    pool_after = (await client.get(f"/api/supply-pools/{POOL_LABCOAT_ID}", headers=admin_h)).json()["data"]
    assert pool_after["confirmed_slots"] == 4

    # B4: While payout_status == IN_PROGRESS, BOTH buyer dispute AND Admin refund MUST be rejected (409)!
    async with session_factory() as s:
        await s.execute(
            update(SupplyPool)
            .where(SupplyPool.id == POOL_DISPUTED_EGGS_ID)
            .values(payout_status="IN_PROGRESS")
        )
        await s.commit()

    ref_blocked = await client.post(
        f"/api/payments/pools/{POOL_DISPUTED_EGGS_ID}/refund-all",
        headers=admin_h,
        json={"reason": "Attempt refund during IN_PROGRESS transfer"},
    )
    assert ref_blocked.status_code == 409

    # Reset payout_status to NONE and verify B5: Novac 4xx exception releases lock to FAILED_RETRYABLE!
    async with session_factory() as s:
        await s.execute(
            update(SupplyPool)
            .where(SupplyPool.id == POOL_DISPUTED_EGGS_ID)
            .values(payout_status="NONE")
        )
        await s.commit()

    async def _raise_400(_instr):
        raise NovacApiError("Invalid destination bank account", status_code=400)

    orig_transfer = novac.initiate_transfer
    novac.initiate_transfer = _raise_400  # type: ignore[method-assign]
    r_400 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Test 4xx recovery"},
    )
    assert r_400.status_code == 400
    assert r_400.json()["error"]["code"] == "NOVAC_API_ERROR"

    # Verify lock released cleanly to FAILED_RETRYABLE so retry succeeds!
    pool_retryable = (
        await client.get(f"/api/supply-pools/{POOL_DISPUTED_EGGS_ID}", headers=admin_h)
    ).json()["data"]
    assert pool_retryable["payout_status"] == "FAILED_RETRYABLE"

    novac.initiate_transfer = orig_transfer  # type: ignore[method-assign]
    r_ok = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Retry succeeds"},
    )
    assert r_ok.status_code == 200
    # M6: Full seeded Eggs pool accounting = 5 slots * 490,000 = 2,450,000 kobo!
    assert r_ok.json()["data"]["payout_amount_kobo"] == 5 * 490_000


@pytest.mark.asyncio
async def test_m1_m4_m5_m6_m8_m10_security_and_accounting_regressions(test_env):
    client, novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    student_h = await _sandbox_headers(client, "STUDENT")

    # M1: Partial refund failure during Admin resolve-dispute -> retry MUST NOT double-strike supplier!
    eggs_ord_1 = det_id("order.ada.eggs.disputed.03")
    novac.fail_refund_orders.add(eggs_ord_1)
    r1 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "REFUND_AND_STRIKE", "note": "Default batch 1"},
    )
    assert r1.status_code == 200
    assert r1.json()["data"]["failed_count"] == 1
    assert r1.json()["data"]["supplier_strikes_count"] == 2  # 1 seeded + 1 new strike

    novac.fail_refund_orders.remove(eggs_ord_1)
    r2 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "REFUND_AND_STRIKE", "note": "Retry remaining refund"},
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["pool_status"] == "DEFAULTED_REFUNDED"
    assert r2.json()["data"]["supplier_strikes_count"] == 2  # STRICTLY still 2 (never 3!)

    # M5: +234 phone normalization catches banned Supplier 3's phone ("07061122334" == "+2347061122334")!
    otp_x = (
        await client.post(
            "/api/auth/student/request-otp",
            json={
                "email": "phone.evader@student.oauife.edu.ng",
                "matric_no": "POL/2023/011",
                "full_name": "Phone Evader",
            },
        )
    ).json()["data"]["demo_otp_hint"]
    tok_x = (
        await client.post(
            "/api/auth/student/verify-otp",
            json={"email": "phone.evader@student.oauife.edu.ng", "otp": otp_x},
        )
    ).json()["data"]["access_token"]
    evade_apply = await client.post(
        "/api/suppliers/apply",
        headers={"Authorization": f"Bearer {tok_x}"},
        json={
            "supplier_type": "CAMPUS_VENDOR",
            "business_name": "Brand New Alias",
            "whatsapp_phone": "+234-706-112-2334",
            "campus_landmark": "Mayfair",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "9998887776",
        },
    )
    assert evade_apply.status_code == 403
    assert evade_apply.json()["error"]["code"] == "IDENTIFIER_BANNED"

    # M4: Verified student's matric_no cannot be overwritten by unauthenticated request-otp!
    overwrite = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "ada.okafor@student.oauife.edu.ng",
            "matric_no": "CSC/2023/999",
            "full_name": "Hijacked Name",
        },
    )
    assert overwrite.status_code == 409

    # M6: Seeded POOL_BUS_ID (paid_slots=9) has real matching SlotOrders refunded on process-expiry!
    bus_exp = await client.post(f"/api/admin/pools/{POOL_BUS_ID}/process-expiry", headers=admin_h)
    assert bus_exp.status_code == 200
    assert bus_exp.json()["data"]["refunded_count"] == 2
    assert bus_exp.json()["data"]["pool_status"] == "EXPIRED_REFUNDED"

    # M8: Verified STUDENT_VENDOR cannot self-purchase slots in their own pool!
    # Approve phone.evader with clean details as STUDENT_VENDOR and test self-buy block
    clean_apply = await client.post(
        "/api/suppliers/apply",
        headers={"Authorization": f"Bearer {tok_x}"},
        json={
            "supplier_type": "STUDENT_VENDOR",
            "business_name": "Clean Student Shop",
            "whatsapp_phone": "08120009999",
            "campus_landmark": "Awo Hall",
            "matric_no": "POL/2023/011",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "9998887776",
        },
    )
    assert clean_apply.status_code == 201
    sv_sup_id = clean_apply.json()["data"]["id"]
    await client.post(f"/api/admin/suppliers/{sv_sup_id}/approve", headers=admin_h)
    own_pool = (
        await client.post(
            "/api/supply-pools",
            headers={"Authorization": f"Bearer {tok_x}"},
            json={
                "title": "Self Buy Block Test Pool",
                "description": "Tests M8 blocking supplier self-purchase & rating farming.",
                "pickup_location": "Awo Hall",
                "pickup_window": "Today",
                "solo_price_kobo": 300_000,
                "slot_price_kobo": 200_000,
                "min_slots": 2,
                "max_slots": 2,
            },
        )
    ).json()["data"]
    assert own_pool["allowed_actions"]["can_join"] is False
    self_buy = await client.post(
        "/api/payments/initiate",
        headers={"Authorization": f"Bearer {tok_x}"},
        json={"supply_pool_id": own_pool["id"], "quantity": 1},
    )
    assert self_buy.status_code == 403

    # M10: Int64 overflow price rejected cleanly with 422 instead of Postgres 500
    huge_req = await client.post(
        "/api/demand-pools/requests",
        headers=student_h,
        json={
            "raw_item_text": "gold bullion",
            "quantity": 1,
            "target_price_kobo": 10**19,
        },
    )
    assert huge_req.status_code == 422


def test_r2_p0_database_url_pooler_and_verify_full_ssl():
    """Round-2 P0 #4: Neon -pooler. hostnames disable BOTH asyncpg & SQLAlchemy prepared caches + preserve verify-full."""
    import ssl

    neon_pooler = (
        "postgresql://user:pass@ep-cool-host-pooler.us-east-2.aws.neon.tech:5432/neondb"
        "?sslmode=verify-full&channel_binding=require"
    )
    clean_url, connect_args = sanitize_database_url(neon_pooler)
    assert clean_url.startswith("postgresql+asyncpg://")
    assert "sslmode" not in clean_url
    assert connect_args["statement_cache_size"] == 0
    assert connect_args["prepared_statement_cache_size"] == 0
    assert connect_args["timeout"] == 15
    assert connect_args["command_timeout"] == 30
    assert isinstance(connect_args["ssl"], ssl.SSLContext)
    assert connect_args["ssl"].check_hostname is True


@pytest.mark.asyncio
async def test_r2_p0_live_key_kill_switch_and_sandbox_login_guard(tmp_path):
    """Round-2 P0 #1: Refuse boot if live Novac keys + sandbox flags are mixed; block sandbox-login when disabled."""
    db_file = tmp_path / "guard.db"

    unsafe_settings = Settings(
        DATABASE_URL=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        JWT_SECRET="unit-test-jwt-secret-key-at-least-32-chars",
        NOVAC_SECRET_KEY="nc_livesk_fake_prod_key_for_guard_test",
        USE_MOCK_NOVAC=False,
        ENABLE_SANDBOX_LOGIN=True,
        SANDBOX_SHOW_OTP_HINT=False,
        AUTO_SEED=False,
    )
    with pytest.raises(RuntimeError, match="SECURITY ABORT"):
        create_app(settings=unsafe_settings)

    disabled_sandbox_settings = Settings(
        DATABASE_URL=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        JWT_SECRET="unit-test-jwt-secret-key-at-least-32-chars",
        ENABLE_SANDBOX_LOGIN=False,
        SANDBOX_SHOW_OTP_HINT=False,
        USE_MOCK_NOVAC=True,
        AUTO_SEED=False,
    )
    engine, sf = create_engine_and_sessionmaker(disabled_sandbox_settings.DATABASE_URL)
    await init_db(engine)
    app = create_app(
        settings=disabled_sandbox_settings,
        novac_client=MockNovacClient(),
        engine_override=(engine, sf),
        auto_seed=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.post("/api/auth/sandbox-login", json={"role": "ADMIN"})
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN"
    await engine.dispose()


@pytest.mark.asyncio
async def test_r2_p0_refund_in_progress_blocks_payout_and_new_buyers(test_env):
    """Round-2 P0 #2 & #3 + P1 #9: REFUND_IN_PROGRESS blocks concurrent payout AND new buyers; tracks partial hold."""
    client, novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    student_h = await _sandbox_headers(client, "STUDENT")

    # P0 #3: Partial refund failure on FUNDING Rice pool closes deadline & blocks any new buyer!
    rice_order_id = det_id("order.chinedu.rice.01")
    novac.fail_refund_orders.add(rice_order_id)
    exp1 = await client.post(f"/api/admin/pools/{POOL_RICE_ID}/process-expiry", headers=admin_h)
    assert exp1.status_code == 200
    assert exp1.json()["data"]["failed_count"] == 1

    rice_mid = (await client.get(f"/api/supply-pools/{POOL_RICE_ID}", headers=admin_h)).json()["data"]
    assert rice_mid["payout_status"] == "REFUND_IN_PROGRESS"

    join_blocked = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": POOL_RICE_ID, "quantity": 1},
    )
    assert join_blocked.status_code == 409
    assert join_blocked.json()["error"]["code"] == "POOL_NOT_JOINABLE"

    novac.fail_refund_orders.remove(rice_order_id)
    exp2 = await client.post(f"/api/admin/pools/{POOL_RICE_ID}/process-expiry", headers=admin_h)
    assert exp2.status_code == 200
    assert exp2.json()["data"]["pool_status"] == "EXPIRED_REFUNDED"
    rice_done = (await client.get(f"/api/supply-pools/{POOL_RICE_ID}", headers=admin_h)).json()["data"]
    assert rice_done["payout_status"] == "NONE"

    # P0 #2: While REFUND_IN_PROGRESS on DISPUTED Eggs pool, concurrent RELEASE_TO_SUPPLIER MUST be rejected (409)!
    eggs_ord = det_id("order.ada.eggs.disputed.03")
    novac.fail_refund_orders.add(eggs_ord)
    r1 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "REFUND_AND_STRIKE", "note": "Partial fail test"},
    )
    assert r1.status_code == 200
    assert r1.json()["data"]["failed_count"] == 1
    # P1 #9: Already-confirmed Chinedu principal (2 * 490,000 = 980,000) is reconciled on ledger!
    assert r1.json()["data"]["confirmed_principal_held_kobo"] == 2 * 490_000

    double_spend_attempt = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Concurrent double-spend attempt"},
    )
    assert double_spend_attempt.status_code == 409

    novac.fail_refund_orders.remove(eggs_ord)
    r2 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "REFUND_AND_STRIKE", "note": "Complete refund"},
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["pool_status"] == "DEFAULTED_REFUNDED"
    eggs_detail = (
        await client.get(f"/api/supply-pools/{POOL_DISPUTED_EGGS_ID}", headers=admin_h)
    ).json()["data"]
    assert any(ev["event_type"] == "PARTIAL_CONFIRMED_HOLD" for ev in eggs_detail["escrow_ledger"])


@pytest.mark.asyncio
async def test_r2_p1_atomic_guards_408_lock_currency_and_ban_enforcement(test_env):
    """Round-2 P1 #6, #7, #8, #10: Atomic state checks, 408 preserves lock, currency check, live JWT ban."""
    client, novac, session_factory = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    student_h = await _sandbox_headers(client, "STUDENT")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")

    # P1 #7: HTTP 408 Request Timeout is AMBIGUOUS -> MUST preserve IN_PROGRESS lock (not FAILED_RETRYABLE)!
    async def _raise_408(_instr):
        raise NovacApiError("Gateway timeout", status_code=408)

    orig_transfer = novac.initiate_transfer
    novac.initiate_transfer = _raise_408  # type: ignore[method-assign]
    r_408 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Test 408 ambiguity"},
    )
    assert r_408.status_code == 408
    eggs_locked = (
        await client.get(f"/api/supply-pools/{POOL_DISPUTED_EGGS_ID}", headers=admin_h)
    ).json()["data"]
    assert eggs_locked["payout_status"] == "IN_PROGRESS"
    novac.initiate_transfer = orig_transfer  # type: ignore[method-assign]

    # P1 #10: Non-NGN currency in Novac verify payload is rejected with 400 NOVAC_API_ERROR!
    init_res = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": POOL_RICE_ID, "quantity": 1},
    )
    assert init_res.status_code == 200
    ref = init_res.json()["data"]["novac_reference"]
    orig_verify = novac.verify_transaction

    async def _verify_usd(reference: str):
        res = await orig_verify(reference)
        res.raw_payload = {"status": True, "data": {"currency": "USD"}}
        return res

    novac.verify_transaction = _verify_usd  # type: ignore[method-assign]
    bad_ccy = await client.get(f"/api/payments/verify/{ref}", headers=student_h)
    assert bad_ccy.status_code == 400
    assert bad_ccy.json()["error"]["code"] == "NOVAC_API_ERROR"
    novac.verify_transaction = orig_verify  # type: ignore[method-assign]

    # P1 #6: Claiming an already-claimed demand_pool_id returns 409
    dp_res = await client.post(
        "/api/demand-pools/requests",
        headers=student_h,
        json={"raw_item_text": "scientific graphing calculator", "quantity": 1, "target_price_kobo": 1_500_000},
    )
    dp_id = dp_res.json()["data"]["demand_pool"]["id"]
    first_claim = await client.post(
        "/api/supply-pools",
        headers=supplier_h,
        json={
            "title": "Graphing Calc Bulk 1",
            "description": "First supplier claims open demand pool.",
            "pickup_location": "SUB",
            "pickup_window": "Tomorrow",
            "solo_price_kobo": 2_000_000,
            "slot_price_kobo": 1_500_000,
            "min_slots": 2,
            "max_slots": 4,
            "demand_pool_id": dp_id,
        },
    )
    assert first_claim.status_code == 201
    second_claim = await client.post(
        "/api/supply-pools",
        headers=supplier_h,
        json={
            "title": "Graphing Calc Bulk 2",
            "description": "Second supplier tries to claim already-converted demand pool.",
            "pickup_location": "SUB",
            "pickup_window": "Tomorrow",
            "solo_price_kobo": 2_000_000,
            "slot_price_kobo": 1_500_000,
            "min_slots": 2,
            "max_slots": 4,
            "demand_pool_id": dp_id,
        },
    )
    assert second_claim.status_code == 409

    # P1 #8 + P1 #6: Banning a supplier immediately kills their live JWT, blocks approval retry, AND blocks new buyers!
    ban_res = await client.post(
        f"/api/admin/suppliers/{SUPPLIER_PENDING_ID}/ban",
        headers=admin_h,
        json={"reason": "Fraudulent application"},
    )
    assert ban_res.status_code == 200
    reapprove = await client.post(f"/api/admin/suppliers/{SUPPLIER_PENDING_ID}/approve", headers=admin_h)
    assert reapprove.status_code == 403
    assert reapprove.json()["error"]["code"] == "IDENTIFIER_BANNED"

    # Ban SUPPLIER_1 (Mama Tobi) -> her live JWT gets 403 AND students can no longer join her open POOL_RICE_ID!
    sup1_me = (await client.get("/api/auth/me", headers=supplier_h)).json()["data"]
    sup1_id = sup1_me["supplier_id"]
    ban_sup1 = await client.post(
        f"/api/admin/suppliers/{sup1_id}/ban",
        headers=admin_h,
        json={"reason": "Confirmed scammer"},
    )
    assert ban_sup1.status_code == 200
    revoked_jwt = await client.get("/api/auth/me", headers=supplier_h)
    assert revoked_jwt.status_code == 403
    assert revoked_jwt.json()["error"]["code"] == "IDENTIFIER_BANNED"

    buy_banned_pool = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": POOL_RICE_ID, "quantity": 1},
    )
    assert buy_banned_pool.status_code == 409


@pytest.mark.asyncio
async def test_r2_p2_p3_self_hold_replace_fees_phone_unlock_and_batch_endpoints(test_env):
    """Round-2 R5, P2 #15/#17, P3 #1/#4, & O(1) batch endpoint contract sanity."""
    from backend.schemas import compute_fee_kobo, normalize_ng_phone

    client, _novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    student_h = await _sandbox_headers(client, "STUDENT")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")

    # P2 #15: Exact integer fee arithmetic
    assert compute_fee_kobo(100_000, 1) == 10_000  # 2% is 2,000 -> floor 10,000
    assert compute_fee_kobo(1_250_000, 1) == 25_000  # exact 2%
    assert compute_fee_kobo(333_333, 3) == 19_999  # (999,999 * 2) // 100 = 19,999

    # P2 #17: Hardened Nigerian phone normalization
    assert normalize_ng_phone("002348031234567") == "08031234567"
    assert normalize_ng_phone("+234-0803-123-4567") == "08031234567"
    assert normalize_ng_phone("8031234567") == "08031234567"

    bad_phone = await client.post(
        "/api/suppliers/apply",
        headers=student_h,
        json={
            "supplier_type": "STUDENT_VENDOR",
            "business_name": "Bad Phone Vendor",
            "whatsapp_phone": "-------",
            "campus_landmark": "SUB",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "0444555666",
        },
    )
    assert bad_phone.status_code == 422

    # P3 #1: Micro slot_price_kobo < 10_000 rejected with 422
    too_cheap = await client.post(
        "/api/supply-pools",
        headers=supplier_h,
        json={
            "title": "Sub-100 Naira Pool",
            "description": "Below 100 NGN minimum slot price.",
            "pickup_location": "SUB",
            "pickup_window": "Today",
            "solo_price_kobo": 9_000,
            "slot_price_kobo": 5_000,
            "min_slots": 1,
            "max_slots": 1,
        },
    )
    assert too_cheap.status_code == 422

    # R5: Same student re-initiating checkout on a 1-slot pool replaces their own prior pending hold!
    pool_id = (
        await client.post(
            "/api/supply-pools",
            headers=supplier_h,
            json={
                "title": "Single Slot Retry & Unlock Pool",
                "description": "Tests self-hold replacement and Admin pickup-lock reset.",
                "pickup_location": "SUB",
                "pickup_window": "Today",
                "solo_price_kobo": 300_000,
                "slot_price_kobo": 200_000,
                "min_slots": 1,
                "max_slots": 1,
            },
        )
    ).json()["data"]["id"]

    init_a = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": pool_id, "quantity": 1},
    )
    assert init_a.status_code == 200
    # Immediately initiate again without waiting 15 minutes -> succeeds!
    init_b = await client.post(
        "/api/payments/initiate",
        headers=student_h,
        json={"supply_pool_id": pool_id, "quantity": 1},
    )
    assert init_b.status_code == 200
    assert init_b.json()["data"]["novac_reference"] != init_a.json()["data"]["novac_reference"]

    # Verify, mark ready, lock with 10 wrong codes, then Admin resets lock -> valid code succeeds! (P3 #4)
    verified = (
        await client.get(f"/api/payments/verify/{init_b.json()['data']['novac_reference']}", headers=student_h)
    ).json()["data"]
    pickup_code = verified["pickup_code"]
    await client.post(f"/api/supply-pools/{pool_id}/mark-ready", headers=supplier_h)

    for i in range(10):
        r_bad = await client.post(
            f"/api/supply-pools/{pool_id}/confirm-pickup",
            headers=supplier_h,
            json={"pickup_code": f"OAU-XX0{i}"},
        )
    assert r_bad.status_code == 423

    unlock = await client.post(f"/api/admin/pools/{pool_id}/reset-pickup-lock", headers=admin_h)
    assert unlock.status_code == 200
    assert unlock.json()["data"]["failed_pickup_attempts"] == 0

    good = await client.post(
        f"/api/supply-pools/{pool_id}/confirm-pickup",
        headers=supplier_h,
        json={"pickup_code": pickup_code},
    )
    assert good.status_code == 200

    # Perf batch endpoints & pagination contract sanity
    paginated_pools = await client.get("/api/supply-pools?limit=2&offset=0", headers=student_h)
    assert paginated_pools.status_code == 200
    assert len(paginated_pools.json()["data"]["items"]) == 2
    assert "category_counts" in paginated_pools.json()["data"]

    paginated_demands = await client.get("/api/demand-pools?limit=2&offset=0")
    assert paginated_demands.status_code == 200
    assert len(paginated_demands.json()["data"]["items"]) == 2

    top_sup = await client.get("/api/suppliers/top")
    assert top_sup.status_code == 200
    assert len(top_sup.json()["data"]["items"]) >= 2

    dash = await client.get("/api/suppliers/me/dashboard", headers=supplier_h)
    assert dash.status_code == 200
    assert "owned_pools" in dash.json()["data"]

    my_ord = await client.get("/api/orders/me", headers=student_h)
    assert my_ord.status_code == 200
    assert len(my_ord.json()["data"]["items"]) >= 1

    admin_ov = await client.get("/api/admin/overview", headers=admin_h)
    assert admin_ov.status_code == 200
    assert "active_pools" in admin_ov.json()["data"]

    # Audit log check: reset-pickup-lock MUST write an ADMIN_OVERRIDE event in escrow_ledger!
    unlocked_pool = (await client.get(f"/api/supply-pools/{pool_id}", headers=admin_h)).json()["data"]
    assert any(ev["event_type"] == "ADMIN_OVERRIDE" for ev in unlocked_pool["escrow_ledger"])


@pytest.mark.asyncio
async def test_r3_dual_bucket_otp_rate_limit_and_admin_reconcile_payout(test_env):
    """Final polish: IP-only + per-email OTP rate limiters AND Admin IN_PROGRESS payout reconciliation."""
    client, novac, _sf = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")

    # 1. Reconcile rejects pools NOT in IN_PROGRESS (409)
    not_stuck = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/reconcile-payout",
        headers=admin_h,
        json={"action": "MARK_RETRYABLE", "note": "Should fail when NONE"},
    )
    assert not_stuck.status_code == 409

    # 2. Simulate ambiguous 408 timeout -> leaves pool frozen in IN_PROGRESS -> Admin reconciles MARK_RETRYABLE
    async def _raise_408(_instr):
        raise NovacApiError("Gateway timeout", status_code=408)

    orig_transfer = novac.initiate_transfer
    novac.initiate_transfer = _raise_408  # type: ignore[method-assign]
    r_timeout = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Timeout #1"},
    )
    assert r_timeout.status_code == 408

    rec_retry = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/reconcile-payout",
        headers=admin_h,
        json={"action": "MARK_RETRYABLE", "note": "Confirmed absent on Novac dashboard"},
    )
    assert rec_retry.status_code == 200, rec_retry.text
    assert rec_retry.json()["data"]["payout_status"] == "FAILED_RETRYABLE"

    # 3. Retry hits another 408 -> Admin checks Novac dashboard, sees it went through -> MARK_SUCCEEDED settles!
    r_timeout2 = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/resolve-dispute",
        headers=admin_h,
        json={"resolution": "RELEASE_TO_SUPPLIER", "note": "Timeout #2"},
    )
    assert r_timeout2.status_code == 408
    novac.initiate_transfer = orig_transfer  # type: ignore[method-assign]

    rec_ok = await client.post(
        f"/api/admin/pools/{POOL_DISPUTED_EGGS_ID}/reconcile-payout",
        headers=admin_h,
        json={"action": "MARK_SUCCEEDED", "note": "Verified settled on Novac dashboard"},
    )
    assert rec_ok.status_code == 200, rec_ok.text
    assert rec_ok.json()["data"]["pool_status"] == "SETTLED"
    assert rec_ok.json()["data"]["payout_status"] == "SUCCEEDED"

    eggs_after = (
        await client.get(f"/api/supply-pools/{POOL_DISPUTED_EGGS_ID}", headers=admin_h)
    ).json()["data"]
    ev_types = {ev["event_type"] for ev in eggs_after["escrow_ledger"]}
    assert "PAYOUT_SUPPLIER" in ev_types
    assert "ADMIN_OVERRIDE" in ev_types

    # 4. Per-email OTP bucket caps at 5/min (6th returns 429)
    for i in range(6):
        resp = await client.post(
            "/api/auth/student/request-otp",
            json={
                "email": "same.student@student.oauife.edu.ng",
                "matric_no": "MTH/2023/001",
                "full_name": "Same Student",
            },
        )
        if i < 5:
            assert resp.status_code == 200
        else:
            assert resp.status_code == 429
            assert resp.json()["error"]["code"] == "RATE_LIMITED"

    # 5. IP-only OTP bucket caps at 20/min even when attacker rotates distinct OAU emails!
    # (6 calls above already consumed 6 of 20 IP slots; requests 7..20 succeed, #21 MUST hit 429!)
    hit_ip_limit = False
    for idx in range(20):
        resp = await client.post(
            "/api/auth/student/request-otp",
            json={
                "email": f"flood{idx}@student.oauife.edu.ng",
                "matric_no": f"CSC/2023/{100 + idx:03d}",
                "full_name": f"Flood User {idx}",
            },
        )
        if resp.status_code == 429:
            hit_ip_limit = True
            assert resp.json()["error"]["code"] == "RATE_LIMITED"
            break
    assert hit_ip_limit is True

    # 6. Stale record_payout_result on a pool NOT in IN_PROGRESS MUST raise 409 (never overwrite pool.status!)
    from backend.config import Settings as _Settings
    from backend.errors import AppError
    from backend.services.payment_bridge import SQLAlchemyPaymentBridge
    from payments.contracts import TransferResult

    bridge = SQLAlchemyPaymentBridge(session_factory=_sf, settings=_Settings(USE_MOCK_NOVAC=True))
    # POOL_RICE_ID has payout_status == NONE -> late success=True MUST be rejected!
    with pytest.raises(AppError) as exc_info:
        await bridge.record_payout_result(
            POOL_RICE_ID,
            TransferResult(
                payout_reference="PO-STALE-REF",
                success=True,
                simulated_sandbox_fallback=False,
                provider_status="success",
                message="Stale callback after state change",
                raw_payload={},
            ),
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "PAYOUT_NOT_ELIGIBLE"

    # Already-SUCCEEDED Eggs pool: duplicate success=True is idempotent, stale success=False raises 409!
    idem = await bridge.record_payout_result(
        POOL_DISPUTED_EGGS_ID,
        TransferResult(
            payout_reference="PO-DUP-OK",
            success=True,
            simulated_sandbox_fallback=False,
            provider_status="success",
            message="Duplicate success",
            raw_payload={},
        ),
    )
    assert idem["payout_status"] == "SUCCEEDED"
    with pytest.raises(AppError) as exc_fail:
        await bridge.record_payout_result(
            POOL_DISPUTED_EGGS_ID,
            TransferResult(
                payout_reference="PO-STALE-FAIL",
                success=False,
                simulated_sandbox_fallback=False,
                provider_status="failed",
                message="Stale failure",
                raw_payload={},
            ),
        )
    assert exc_fail.value.status_code == 409

    # 7. Belt-and-suspenders sk_live_ / pk_live_ prefix detection
    assert _Settings(NOVAC_SECRET_KEY="sk_live_abc").is_live_novac_keys is True
    assert _Settings(NOVAC_PUBLIC_KEY="pk_live_abc").is_live_novac_keys is True


@pytest.mark.asyncio
async def test_r4_p0_p1_p2_role_overbook_ban_otp_lockout_and_kill_switch(test_env, tmp_path):
    """Verify P0 #2/#3/#4, P1 #8/#9, P2 #3/#6, & 5-strike OTP invalidation."""
    from sqlalchemy import select

    client, novac, session_factory = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")
    supplier_h = await _sandbox_headers(client, "SUPPLIER")
    student_h = await _sandbox_headers(client, "STUDENT")

    # 1. P0 #3: Non-student CAMPUS_VENDOR and ADMIN cannot join supply pools (403 FORBIDDEN)!
    for bad_h in (supplier_h, admin_h):
        r_join = await client.post(
            "/api/payments/initiate",
            headers=bad_h,
            json={"supply_pool_id": POOL_RICE_ID, "quantity": 1},
        )
        assert r_join.status_code == 403
        assert r_join.json()["error"]["code"] == "FORBIDDEN"

    # 2. P0 #4: Fail-closed live-key kill switch aborts when NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT=True
    # or when real keys lack a test prefix!
    db_file = tmp_path / "kill.db"
    sim_live = Settings(
        DATABASE_URL=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        JWT_SECRET="unit-test-jwt-secret-key-at-least-32-chars",
        NOVAC_PUBLIC_KEY="nc_livepk_real_live_key",
        NOVAC_SECRET_KEY="nc_livesk_real_live_key",
        USE_MOCK_NOVAC=False,
        ENABLE_SANDBOX_LOGIN=False,
        SANDBOX_SHOW_OTP_HINT=False,
        AUTO_SEED=False,
        NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT=True,
    )
    with pytest.raises(RuntimeError, match="SECURITY ABORT"):
        create_app(settings=sim_live)

    unfamiliar_real = Settings(
        NOVAC_PUBLIC_KEY="prod_abc123456",
        NOVAC_SECRET_KEY="prod_xyz987654",
    )
    assert unfamiliar_real.is_live_novac_keys is True

    # 3. P2 #3: Whitespace-only payloads and dummy 0000000000 phone rejected with 422!
    blank_demand = await client.post(
        "/api/demand-pools/requests",
        headers=student_h,
        json={"raw_item_text": "       ", "quantity": 1, "target_price_kobo": 500_000},
    )
    assert blank_demand.status_code == 422
    zero_phone = await client.post(
        "/api/suppliers/apply",
        headers=student_h,
        json={
            "supplier_type": "STUDENT_VENDOR",
            "business_name": "Zero Phone Test",
            "whatsapp_phone": "0000000000",
            "campus_landmark": "SUB",
            "bank_code": "000014",
            "bank_name": "ACCESS BANK",
            "account_number": "0777888999",
        },
    )
    assert zero_phone.status_code == 422

    # 4. 5 wrong OTP attempts invalidate otp_hash (6th attempt with previously valid OTP fails!)
    otp_req = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "otp.lockout@student.oauife.edu.ng",
            "matric_no": "CHE/2023/041",
            "full_name": "OTP Lockout",
        },
    )
    assert otp_req.status_code == 200
    real_otp = otp_req.json()["data"]["demo_otp_hint"]
    wrong_otp = "000000" if real_otp != "000000" else "999999"
    for _ in range(5):
        bad_v = await client.post(
            "/api/auth/student/verify-otp",
            json={"email": "otp.lockout@student.oauife.edu.ng", "otp": wrong_otp},
        )
        assert bad_v.status_code == 400
    # Now even the real OTP MUST fail because otp_hash was wiped after 5 wrong tries!
    after_wipe = await client.post(
        "/api/auth/student/verify-otp",
        json={"email": "otp.lockout@student.oauife.edu.ng", "otp": real_otp},
    )
    assert after_wipe.status_code == 400

    # 5. P0 #2: Retrying an OVERBOOKED_REFUND_PENDING order on a READY_FOR_PICKUP pool MUST NOT
    # strand SupplyPool.payout_status in REFUND_IN_PROGRESS!
    ov_pool_id = (
        await client.post(
            "/api/supply-pools",
            headers=supplier_h,
            json={
                "title": "Overbook Retry Safe Pool",
                "description": "1-slot pool verifying overbooked retry does not lock READY_FOR_PICKUP.",
                "pickup_location": "SUB Car Park",
                "pickup_window": "Today",
                "solo_price_kobo": 300_000,
                "slot_price_kobo": 200_000,
                "min_slots": 1,
                "max_slots": 1,
            },
        )
    ).json()["data"]["id"]

    # Checkout #1 starts, hold expires, Checkout #2 wins & confirms pickup
    i1 = (
        await client.post("/api/payments/initiate", headers=student_h, json={"supply_pool_id": ov_pool_id, "quantity": 1})
    ).json()["data"]
    async with session_factory() as s:
        await s.execute(
            update(SlotOrder)
            .where(SlotOrder.novac_reference == i1["novac_reference"])
            .values(hold_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
        await s.commit()
    i2 = (
        await client.post("/api/payments/initiate", headers=student_h, json={"supply_pool_id": ov_pool_id, "quantity": 1})
    ).json()["data"]
    v2 = (await client.get(f"/api/payments/verify/{i2['novac_reference']}", headers=student_h)).json()["data"]
    await client.post(f"/api/supply-pools/{ov_pool_id}/mark-ready", headers=supplier_h)
    await client.post(
        f"/api/supply-pools/{ov_pool_id}/confirm-pickup",
        headers=supplier_h,
        json={"pickup_code": v2["pickup_code"]},
    )

    # Late verify on i1 fails initial auto-refund -> leaves i1 in OVERBOOKED_REFUND_PENDING (with paid_at=None!)
    novac.fail_refund_orders.add(i1["order_id"])
    v1_late = await client.get(f"/api/payments/verify/{i1['novac_reference']}", headers=student_h)
    assert v1_late.status_code == 200
    assert v1_late.json()["data"]["status"] == "OVERBOOKED_REFUND_PENDING"
    assert v1_late.json()["data"]["paid_at"] is None

    # Clear failure and retry via Admin /refund-all -> refunds i1 AND keeps payout_status == NONE!
    novac.fail_refund_orders.remove(i1["order_id"])
    retry_ov = await client.post(
        f"/api/payments/pools/{ov_pool_id}/refund-all",
        headers=admin_h,
        json={"reason": "Retry orphaned overbook refund"},
    )
    assert retry_ov.status_code == 200, retry_ov.text
    assert retry_ov.json()["data"]["refunded_count"] == 1

    ov_pool_after = (await client.get(f"/api/supply-pools/{ov_pool_id}", headers=admin_h)).json()["data"]
    assert ov_pool_after["payout_status"] == "NONE"
    # Supplier can still release payout cleanly!
    rel_ok = await client.post(f"/api/payments/pools/{ov_pool_id}/release", headers=supplier_h)
    assert rel_ok.status_code == 200, rel_ok.text
    assert rel_ok.json()["data"]["pool_status"] == "SETTLED"

    # 6. P1 #8: In-flight payment completing AFTER owning supplier is banned triggers auto-refund!
    inflight = (
        await client.post(
            "/api/payments/initiate",
            headers=student_h,
            json={"supply_pool_id": POOL_RICE_ID, "quantity": 1},
        )
    ).json()["data"]
    sup1_id = (await client.get("/api/auth/me", headers=supplier_h)).json()["data"]["supplier_id"]
    await client.post(
        f"/api/admin/suppliers/{sup1_id}/ban",
        headers=admin_h,
        json={"reason": "Banned mid-checkout"},
    )
    verify_after_ban = await client.get(
        f"/api/payments/verify/{inflight['novac_reference']}", headers=student_h
    )
    assert verify_after_ban.status_code == 200
    assert verify_after_ban.json()["data"]["status"] == "REFUNDED"
    async with session_factory() as s:
        ord_row = (
            await s.execute(select(SlotOrder).where(SlotOrder.novac_reference == inflight["novac_reference"]))
        ).scalar_one()
        assert ord_row.paid_at is None


@pytest.mark.asyncio
async def test_r5_google_workspace_sso_anti_squat_and_nibss_name_match(tmp_path, monkeypatch):
    """Verify OAU Google Workspace SSO (hd=student.oauife.edu.ng), unverified matric anti-squat, and NIBSS name-match."""
    from backend.models import User
    from backend.routers import auth as auth_router
    from backend.schemas import compute_name_match

    # 1. Order-insensitive NIBSS <-> student name-match scoring (single-word vs multi-word MUST be PARTIAL!)
    assert compute_name_match("Oladipo Daniel Ayomide", "DANIEL OLADIPO")["status"] == "EXACT"
    assert compute_name_match("Oladipo Daniel Ayomide", "DANIEL OLADIPO")["score_pct"] == 100
    assert compute_name_match("Adebayo", "ADEBAYO TOBI GRACE")["status"] == "PARTIAL"
    assert compute_name_match("Kemi", "KEMI")["status"] == "EXACT"
    assert compute_name_match("Ada Okafor", "ADAORA OKAFOR")["status"] == "PARTIAL"
    assert compute_name_match("Ada Okafor", "MUSA IBRAHIM")["status"] == "MISMATCH"
    assert compute_name_match("Ada Okafor", "MUSA IBRAHIM")["score_pct"] == 0

    db_file = tmp_path / "google_auth.db"
    cfg = Settings(
        DATABASE_URL=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        JWT_SECRET="unit-test-jwt-secret-key-at-least-32-chars",
        GOOGLE_CLIENT_ID="1234567890-oautest.apps.googleusercontent.com",
        SANDBOX_SHOW_OTP_HINT=True,
        ENABLE_SANDBOX_LOGIN=True,
        USE_MOCK_NOVAC=True,
        AUTO_SEED=False,
    )
    engine, sf = create_engine_and_sessionmaker(cfg.DATABASE_URL)
    await init_db(engine)
    async with sf() as s:
        await seed_database(s)

    app = create_app(settings=cfg, novac_client=MockNovacClient(), engine_override=(engine, sf), auto_seed=False)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 2. GET /api/auth/config advertises google_enabled=True & domain
            conf = await client.get("/api/auth/config")
            assert conf.status_code == 200
            assert conf.json()["data"]["google_enabled"] is True
            assert conf.json()["data"]["allowed_email_domain"] == "student.oauife.edu.ng"

            # 3. Unverified matric anti-squat: active hold blocks (409), expired hold is automatically released!
            squat = await client.post(
                "/api/auth/student/request-otp",
                json={
                    "email": "squatter@student.oauife.edu.ng",
                    "matric_no": "MEE/2023/088",
                    "full_name": "Squatter",
                },
            )
            assert squat.status_code == 200

            # While OTP is still active (< 5m), another unverified OTP request gets 409
            blocked_active = await client.post(
                "/api/auth/student/request-otp",
                json={
                    "email": "real.student@student.oauife.edu.ng",
                    "matric_no": "MEE/2023/088",
                    "full_name": "Real Student",
                },
            )
            assert blocked_active.status_code == 409

            # Expire squatter's OTP -> next request reclaims MEE/2023/088 cleanly!
            async with sf() as s:
                await s.execute(
                    update(User)
                    .where(User.email == "squatter@student.oauife.edu.ng")
                    .values(otp_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
                )
                await s.commit()

            reclaimed = await client.post(
                "/api/auth/student/request-otp",
                json={
                    "email": "real.student@student.oauife.edu.ng",
                    "matric_no": "MEE/2023/088",
                    "full_name": "Real Student",
                },
            )
            assert reclaimed.status_code == 200

            # 4. Mock Google tokeninfo via verify_google_id_token helper (and verify rejection paths directly)
            fake_token_payload = {"current": {}}

            async def _fake_google_verify(credential: str, expected_client_id: str, http_client=None):
                claims = fake_token_payload["current"]
                if claims.get("error"):
                    from backend.errors import AppError

                    raise AppError(claims["code"], claims["error"], status_code=claims["status"])
                return claims

            monkeypatch.setattr(auth_router, "verify_google_id_token", _fake_google_verify)

            # Non-OAU Gmail rejected (403)
            fake_token_payload["current"] = {
                "error": "Only official @student.oauife.edu.ng Google Workspace accounts are allowed.",
                "code": "INVALID_OAU_EMAIL",
                "status": 403,
            }
            bad_gmail = await client.post(
                "/api/auth/student/google",
                json={"credential": "x" * 40},
            )
            assert bad_gmail.status_code == 403

            # First-time OAU Google Workspace student WITHOUT matric_no -> returns needs_matric=True
            fake_token_payload["current"] = {
                "aud": cfg.GOOGLE_CLIENT_ID,
                "iss": "https://accounts.google.com",
                "email": "bola.ade@student.oauife.edu.ng",
                "email_verified": "true",
                "hd": "student.oauife.edu.ng",
                "name": "Bola Adeyemi",
            }
            g1 = await client.post("/api/auth/student/google", json={"credential": "g" * 40})
            assert g1.status_code == 200
            assert g1.json()["data"]["needs_matric"] is True
            assert g1.json()["data"]["full_name"] == "Bola Adeyemi"

            # Submitting with MEE/2023/088 immediately reclaims the ACTIVE unverified OTP hold from real.student!
            g2 = await client.post(
                "/api/auth/student/google",
                json={"credential": "g" * 40, "matric_no": "MEE/2023/088"},
            )
            assert g2.status_code == 200, g2.text
            g2_data = g2.json()["data"]
            assert g2_data["needs_matric"] is False
            assert g2_data["user"]["auth_provider"] == "GOOGLE"
            assert g2_data["user"]["is_verified"] is True
            assert g2_data["user"]["matric_no"] == "MEE/2023/088"

            # Returning Google student signs straight in WITHOUT sending matric_no again!
            g3 = await client.post("/api/auth/student/google", json={"credential": "g" * 40})
            assert g3.status_code == 200
            assert g3.json()["data"]["needs_matric"] is False
            assert g3.json()["data"]["user"]["matric_no"] == "MEE/2023/088"

            # Bug #2 regression: squatter's previously-active OTP MUST have been wiped on reclaim
            # so they cannot verify into a matric-less STUDENT account!
            squatter_otp = reclaimed.json()["data"]["demo_otp_hint"]
            squatter_try = await client.post(
                "/api/auth/student/verify-otp",
                json={"email": "real.student@student.oauife.edu.ng", "otp": squatter_otp},
            )
            assert squatter_try.status_code == 400
            assert squatter_try.json()["error"]["code"] == "OTP_INVALID_OR_EXPIRED"

            # Bug #1 regression: unauthenticated attacker poisoning victim's unverified OTP row with bogus matric
            # MUST NOT lock victim to that bogus matric when victim later signs in via Google SSO!
            poison = await client.post(
                "/api/auth/student/request-otp",
                json={
                    "email": "victim.oau@student.oauife.edu.ng",
                    "matric_no": "ZZZ/2020/999",
                    "full_name": "Attacker Fake Name",
                },
            )
            assert poison.status_code == 200
            fake_token_payload["current"] = {
                "aud": cfg.GOOGLE_CLIENT_ID,
                "iss": "https://accounts.google.com",
                "email": "victim.oau@student.oauife.edu.ng",
                "email_verified": "true",
                "hd": "student.oauife.edu.ng",
                "name": "Chisom Okafor",
            }
            # Without matric_no -> MUST prompt needs_matric=True (never trust unverified ZZZ/2020/999!)
            v_g1 = await client.post("/api/auth/student/google", json={"credential": "v" * 40})
            assert v_g1.status_code == 200
            assert v_g1.json()["data"]["needs_matric"] is True
            assert v_g1.json()["data"]["full_name"] == "Chisom Okafor"
            # Submitting real matric overwrites the poisoned unverified row cleanly!
            v_g2 = await client.post(
                "/api/auth/student/google",
                json={"credential": "v" * 40, "matric_no": "LAW/2023/019"},
            )
            assert v_g2.status_code == 200, v_g2.text
            assert v_g2.json()["data"]["user"]["matric_no"] == "LAW/2023/019"
            assert v_g2.json()["data"]["user"]["full_name"] == "Chisom Okafor"

            # 5. Admin overview includes owner_full_name + name_match on pending_suppliers
            admin_h = await _sandbox_headers(client, "ADMIN")
            ov = await client.get("/api/admin/overview", headers=admin_h)
            assert ov.status_code == 200
            pending = ov.json()["data"]["pending_suppliers"]
            assert len(pending) >= 1
            assert pending[0]["name_match"]["status"] in ("EXACT", "PARTIAL", "MISMATCH")
            assert pending[0]["owner_full_name"] == "Kunle Adewale"
            # Seeded Kunle Adewale vs ADEWALE KUNLE MOSES -> EXACT 100%!
            assert pending[0]["name_match"]["status"] == "EXACT"

            # 6. Ban response includes affected_active_pool_ids for SUPPLIER_1 (Mama Tobi)
            sup_h = await _sandbox_headers(client, "SUPPLIER")
            sup1_id = (await client.get("/api/auth/me", headers=sup_h)).json()["data"]["supplier_id"]
            ban_r = await client.post(
                f"/api/admin/suppliers/{sup1_id}/ban",
                headers=admin_h,
                json={"reason": "Verify affected pools listed"},
            )
            assert ban_r.status_code == 200
            assert POOL_RICE_ID in ban_r.json()["data"]["affected_active_pool_ids"]
    finally:
        await engine.dispose()

    # 7. Bug #4: Direct unit tests of real verify_google_id_token via httpx.MockTransport
    monkeypatch.undo()
    from backend.errors import AppError as _AppError
    from backend.routers.auth import verify_google_id_token as real_verify_google

    cid = "1234567890-oautest.apps.googleusercontent.com"
    future_exp = str(int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()))
    past_exp = str(int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp()))

    def _mock_client(status: int, body: dict):
        return httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _req: httpx.Response(status, json=body))
        )

    # Valid OAU Workspace token
    async with _mock_client(
        200,
        {
            "aud": cid,
            "iss": "https://accounts.google.com",
            "exp": future_exp,
            "email": "ok@student.oauife.edu.ng",
            "email_verified": "true",
            "hd": "student.oauife.edu.ng",
            "name": "OK Student",
        },
    ) as mc:
        ok_claims = await real_verify_google("tok", cid, http_client=mc)
        assert ok_claims["email"] == "ok@student.oauife.edu.ng"

    # Reject personal gmail (missing hd), wrong aud, missing iss, missing exp, expired exp, unverified email, 400
    bad_cases = [
        (400, {"error_description": "Invalid Value"}, 401),
        (200, {"aud": "wrong", "iss": "https://accounts.google.com", "exp": future_exp, "email": "a@student.oauife.edu.ng", "email_verified": "true", "hd": "student.oauife.edu.ng"}, 401),
        (200, {"aud": cid, "exp": future_exp, "email": "a@student.oauife.edu.ng", "email_verified": "true", "hd": "student.oauife.edu.ng"}, 401),
        (200, {"aud": cid, "iss": "https://evil.example", "exp": future_exp, "email": "a@student.oauife.edu.ng", "email_verified": "true", "hd": "student.oauife.edu.ng"}, 401),
        (200, {"aud": cid, "iss": "https://accounts.google.com", "email": "a@student.oauife.edu.ng", "email_verified": "true", "hd": "student.oauife.edu.ng"}, 401),
        (200, {"aud": cid, "iss": "https://accounts.google.com", "exp": past_exp, "email": "a@student.oauife.edu.ng", "email_verified": "true", "hd": "student.oauife.edu.ng"}, 401),
        (200, {"aud": cid, "iss": "https://accounts.google.com", "exp": future_exp, "email": "a@gmail.com", "email_verified": "true"}, 403),
        (200, {"aud": cid, "iss": "https://accounts.google.com", "exp": future_exp, "email": "a@student.oauife.edu.ng", "email_verified": "false", "hd": "student.oauife.edu.ng"}, 403),
    ]
    for http_st, payload, expected_st in bad_cases:
        async with _mock_client(http_st, payload) as mc:
            with pytest.raises(_AppError) as ei:
                await real_verify_google("tok", cid, http_client=mc)
            assert ei.value.status_code == expected_st, f"Expected {expected_st} for {payload}, got {ei.value.status_code}"










@pytest.mark.asyncio
async def test_r6_refund_guards_google_otp_block_and_name_match_honorifics(test_env):
    """Verify refund terminal/source status guards, Google->OTP downgrade block, and honorific stripping."""
    from backend.models import SupplyPool, User
    from backend.schemas import compute_name_match

    client, _novac, session_factory = test_env
    admin_h = await _sandbox_headers(client, "ADMIN")

    # 1. /refund-all must NOT expire-refund a READY_FOR_PICKUP pool or DISPUTED pool (409)
    for pool_id in (POOL_LABCOAT_ID, POOL_DISPUTED_EGGS_ID):
        resp = await client.post(
            f"/api/payments/pools/{pool_id}/refund-all",
            headers=admin_h,
            json={"reason": "Should be rejected"},
        )
        assert resp.status_code == 409, f"Expected 409 for {pool_id}, got {resp.status_code}: {resp.text}"

    # 2. DEFAULTED_REFUNDED terminal pool must NOT be overwritten to EXPIRED_REFUNDED
    async with session_factory() as db:
        pool = await db.get(SupplyPool, POOL_DISPUTED_EGGS_ID)
        assert pool is not None
        pool.status = "DEFAULTED_REFUNDED"
        pool.payout_status = "NONE"
        await db.commit()

    r_term = await client.post(
        f"/api/payments/pools/{POOL_DISPUTED_EGGS_ID}/refund-all",
        headers=admin_h,
        json={"reason": "Attempt overwrite terminal"},
    )
    assert r_term.status_code == 409
    async with session_factory() as db:
        pool_after = await db.get(SupplyPool, POOL_DISPUTED_EGGS_ID)
        assert pool_after is not None and pool_after.status == "DEFAULTED_REFUNDED"

    # 3. Google-verified student account refuses OTP downgrade (prevents sandbox OTP hint hijack)
    async with session_factory() as db:
        db.add(
            User(
                email="google.only@student.oauife.edu.ng",
                matric_no="CSC/2023/777",
                full_name="Google Only",
                role="STUDENT",
                is_verified=True,
                auth_provider="GOOGLE",
            )
        )
        await db.commit()

    r_otp = await client.post(
        "/api/auth/student/request-otp",
        json={
            "email": "google.only@student.oauife.edu.ng",
            "matric_no": "CSC/2023/777",
            "full_name": "Google Only",
        },
    )
    assert r_otp.status_code == 403
    assert r_otp.json()["error"]["code"] == "FORBIDDEN"

    # 4. Honorifics/corporate tokens are ignored in compute_name_match
    assert compute_name_match("Mr", "MR MUSA IBRAHIM")["status"] == "MISMATCH"
    assert compute_name_match("MR JOHN", "MR MUSA IBRAHIM")["status"] == "MISMATCH"
    assert compute_name_match("Adeyemi", "ADEYEMI TOBI GRACE")["status"] == "PARTIAL"
    assert compute_name_match("MR ADEYEMI TOBI", "ADEYEMI TOBI GRACE LTD")["status"] == "EXACT"
