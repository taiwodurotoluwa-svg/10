"""Idempotent deterministic (`uuid.uuid5`) seeder for OAU Bulk Buy demo & Judge Sandbox."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import NAMESPACE_DNS, uuid5

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    DemandPool,
    DemandRequest,
    EscrowLedgerEvent,
    SlotOrder,
    Supplier,
    SupplierRating,
    SupplyPool,
    User,
)
from backend.schemas import compute_fee_kobo


def det_id(slug: str) -> str:
    """Deterministic UUIDv5 string so repeated seed runs never create duplicate rows (F14)."""
    return str(uuid5(NAMESPACE_DNS, f"oau-bulkbuy.project10.{slug}"))


# Exported deterministic IDs for Judge Sandbox login and tests
SANDBOX_STUDENT_ID = det_id("user.student.ada")
SANDBOX_STUDENT_2_ID = det_id("user.student.chinedu")
SANDBOX_SUPPLIER_USER_ID = det_id("user.supplier.mamatobi")
SANDBOX_SUPPLIER_2_USER_ID = det_id("user.supplier.techlab")
SANDBOX_SUPPLIER_3_USER_ID = det_id("user.supplier.ifeexpress")
SANDBOX_PENDING_SUPPLIER_USER_ID = det_id("user.supplier.sabograin")
SANDBOX_ADMIN_ID = det_id("user.admin.main")

SUPPLIER_1_ID = det_id("supplier.mamatobi")
SUPPLIER_2_ID = det_id("supplier.techlab")
SUPPLIER_3_ID = det_id("supplier.ifeexpress")
SUPPLIER_PENDING_ID = det_id("supplier.sabograin")

POOL_RICE_ID = det_id("pool.rice.01")
POOL_LABCOAT_ID = det_id("pool.labcoat.01")
POOL_BUS_ID = det_id("pool.bus.01")
POOL_DISPUTED_EGGS_ID = det_id("pool.eggs.disputed.01")
POOL_PAST_GARRI_ID = det_id("pool.garri.settled.00")
POOL_LIVE_MICRO_ID = det_id("pool.pastq.micro.01")


async def seed_database(session: AsyncSession) -> None:
    """Populate realistic OAU campus data idempotently (safe under concurrent Render boot — M6)."""
    # Serialize concurrent container startups on Postgres via transaction-scoped advisory lock
    if session.bind and session.bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(902104210)"))

    now = datetime.now(timezone.utc)

    # 1. Users (3 Judge Sandbox personas + supporting OAU students/suppliers)
    users_spec = [
        User(
            id=SANDBOX_STUDENT_ID,
            email="ada.okafor@student.oauife.edu.ng",
            matric_no="CSC/2023/045",
            full_name="Ada Okafor",
            role="STUDENT",
            is_verified=True,
        ),
        User(
            id=SANDBOX_STUDENT_2_ID,
            email="chinedu.mbah@student.oauife.edu.ng",
            matric_no="MEE/2022/108",
            full_name="Chinedu Mbah",
            role="STUDENT",
            is_verified=True,
        ),
        User(
            id=SANDBOX_SUPPLIER_USER_ID,
            email="mamatobi.provisions@oauvendor.test",
            matric_no=None,
            full_name="Tobi Adeyemi",
            role="SUPPLIER",
            is_verified=True,
        ),
        User(
            id=SANDBOX_SUPPLIER_2_USER_ID,
            email="daniel.oladipo@student.oauife.edu.ng",
            matric_no="CSC/2022/019",
            full_name="Daniel Oladipo",
            role="STUDENT",  # Student Vendor — verified both as student AND supplier (F10)!
            is_verified=True,
        ),
        User(
            id=SANDBOX_SUPPLIER_3_USER_ID,
            email="ops@ifeexpress.test",
            matric_no=None,
            full_name="Ife Express Logistics",
            role="SUPPLIER",
            is_verified=True,
        ),
        User(
            id=SANDBOX_PENDING_SUPPLIER_USER_ID,
            email="kunle@sabograin.test",
            matric_no=None,
            full_name="Kunle Adewale",
            role="SUPPLIER",
            is_verified=True,
        ),
        User(
            id=SANDBOX_ADMIN_ID,
            email="admin@oauife.edu.ng",
            matric_no=None,
            full_name="Campus Escrow Admin",
            role="ADMIN",
            is_verified=True,
        ),
    ]
    for user in users_spec:
        existing = await session.get(User, user.id)
        if existing is None:
            session.add(user)
    await session.flush()

    # 2. Suppliers (using real 6-digit NIBSS bank codes discovered in Goodness's R1 probe!)
    suppliers_spec = [
        Supplier(
            id=SUPPLIER_1_ID,
            user_id=SANDBOX_SUPPLIER_USER_ID,
            supplier_type="CAMPUS_VENDOR",
            business_name="Mama Tobi Wholesale Provisions",
            whatsapp_phone="08031234567",
            campus_landmark="Mayfair Market / Campus Gate",
            bank_code="000014",
            bank_name="ACCESS BANK",
            account_number="0123456789",
            verified_account_name="ADEYEMI TOBI GRACE",
            status="VERIFIED",
            strikes_count=0,
            approved_at=now - timedelta(days=10),
        ),
        Supplier(
            id=SUPPLIER_2_ID,
            user_id=SANDBOX_SUPPLIER_2_USER_ID,
            supplier_type="STUDENT_VENDOR",
            business_name="TechLab Campus Gear (CSC '26)",
            whatsapp_phone="08149876543",
            campus_landmark="SUB Car Park / White House",
            bank_code="000013",
            bank_name="GTBank Plc",
            account_number="0123456789",
            verified_account_name="OLADIPO DANIEL AYOMIDE",
            status="VERIFIED",
            strikes_count=0,
            approved_at=now - timedelta(days=8),
        ),
        Supplier(
            id=SUPPLIER_3_ID,
            user_id=SANDBOX_SUPPLIER_3_USER_ID,
            supplier_type="CAMPUS_VENDOR",
            business_name="Ife Express Campus Shuttles",
            whatsapp_phone="07061122334",
            campus_landmark="Campus Gate Motor Park",
            bank_code="000016",
            bank_name="FIRST BANK OF NIGERIA",
            account_number="2034567890",
            verified_account_name="IFE EXPRESS LOGISTICS",
            status="VERIFIED",
            strikes_count=1,
            approved_at=now - timedelta(days=14),
        ),
        Supplier(
            id=SUPPLIER_PENDING_ID,
            user_id=SANDBOX_PENDING_SUPPLIER_USER_ID,
            supplier_type="CAMPUS_VENDOR",
            business_name="Sabo Grain & Egg Depot",
            whatsapp_phone="08095551234",
            campus_landmark="Sabo Market Stall 18 / Campus Gate",
            bank_code="000013",
            bank_name="GTBank Plc",
            account_number="0198765432",
            verified_account_name="ADEWALE KUNLE MOSES",
            status="PENDING_APPROVAL",
            strikes_count=0,
            approved_at=None,
        ),
    ]
    for sup in suppliers_spec:
        existing = await session.get(Supplier, sup.id)
        if existing is None:
            session.add(sup)
    await session.flush()

    # 3. Supply Pools
    pools_spec = [
        SupplyPool(
            id=POOL_RICE_ID,
            supplier_id=SUPPLIER_1_ID,
            title="50kg Mama Gold Rice Split (10kg / slot)",
            description=(
                "Fresh 50kg bag split cleanly into 5 measured 10kg packs. "
                "Inspect at SUB Car Park before sharing your 6-char pickup code."
            ),
            category="Foodstuffs & Groceries",
            normalized_item_key="rice_50kg_bag",
            image_url="https://images.unsplash.com/photo-1586201375761-83865001e31c?auto=format&fit=crop&w=800&q=80",
            pickup_location="SUB Car Park (OAU Campus)",
            pickup_window="Ready within 24-48 hrs after pool fills",
            solo_price_kobo=1_600_000,
            slot_price_kobo=1_250_000,
            min_slots=5,
            max_slots=5,
            paid_slots=3,
            confirmed_slots=0,
            disputed_slots=0,
            status="FUNDING",
            payout_status="NONE",
            funding_deadline=now + timedelta(days=3),
        ),
        SupplyPool(
            id=POOL_LABCOAT_ID,
            supplier_id=SUPPLIER_2_ID,
            title="Heavy Cotton Lab Coats (Bulk 10-Pack)",
            description=(
                "Standard OAU Science/Tech white cotton lab coats (sizes S/M/L/XL). "
                "Ready for pickup at White House entrance."
            ),
            category="Academics & Lab Gear",
            normalized_item_key="lab_coat_white",
            image_url="https://images.unsplash.com/photo-1582719471384-894fbb16e074?auto=format&fit=crop&w=800&q=80",
            pickup_location="White House / Faculty of Science Front",
            pickup_window="Today 2:00 PM - 5:30 PM",
            solo_price_kobo=750_000,
            slot_price_kobo=520_000,
            min_slots=4,
            max_slots=6,
            paid_slots=4,
            confirmed_slots=3,
            disputed_slots=0,
            status="READY_FOR_PICKUP",
            payout_status="NONE",
            funding_deadline=now + timedelta(days=1),
        ),
        SupplyPool(
            id=POOL_BUS_ID,
            supplier_id=SUPPLIER_3_ID,
            title="OAU -> Lagos (Berger) Exam-Break Charter Bus",
            description=(
                "14-seater AC Toyota Hiace charter departing Campus Gate right after last paper. "
                "Escrowed safely in Novac until boarding."
            ),
            category="Exam-Break Transport",
            normalized_item_key="bus_oau_lagos_berger",
            image_url="https://images.unsplash.com/photo-1544620347-c4fd4a3d5957?auto=format&fit=crop&w=800&q=80",
            pickup_location="OAU Campus Gate Park",
            pickup_window="Fri Dec 18 · Boarding 7:30 AM",
            solo_price_kobo=1_200_000,
            slot_price_kobo=850_000,
            min_slots=14,
            max_slots=14,
            paid_slots=9,
            confirmed_slots=0,
            disputed_slots=0,
            status="FUNDING",
            payout_status="NONE",
            funding_deadline=now + timedelta(days=4),
        ),
        SupplyPool(
            id=POOL_DISPUTED_EGGS_ID,
            supplier_id=SUPPLIER_3_ID,
            title="Farm-Fresh Jumbo Egg Crates (10-Crate Wholesale Pool)",
            description=(
                "Disputed sample pool for Admin resolution demo: buyer flagged cracked crates "
                "before sharing pickup code, freezing Novac payout."
            ),
            category="Foodstuffs & Groceries",
            normalized_item_key="eggs_crate_jumbo",
            image_url="https://images.unsplash.com/photo-1506976785307-8732e854ad03?auto=format&fit=crop&w=800&q=80",
            pickup_location="Awolowo Hall Gate",
            pickup_window="Yesterday 4:00 PM - 6:00 PM",
            solo_price_kobo=620_000,
            slot_price_kobo=490_000,
            min_slots=5,
            max_slots=5,
            paid_slots=5,
            confirmed_slots=2,
            disputed_slots=1,
            status="DISPUTED",
            payout_status="NONE",
            funding_deadline=now - timedelta(days=1),
        ),
        SupplyPool(
            id=POOL_PAST_GARRI_ID,
            supplier_id=SUPPLIER_1_ID,
            title="Ijebu Garri 25kg Split (5kg / slot)",
            description="Completed historical bulk pool demonstrating verified ratings & supplier stats.",
            category="Foodstuffs & Groceries",
            normalized_item_key="garri_25kg_bag",
            image_url="https://images.unsplash.com/photo-1586201375761-83865001e31c?auto=format&fit=crop&w=800&q=80",
            pickup_location="SUB Car Park (OAU Campus)",
            pickup_window="Completed Dec 9",
            solo_price_kobo=650_000,
            slot_price_kobo=480_000,
            min_slots=5,
            max_slots=5,
            paid_slots=5,
            confirmed_slots=5,
            disputed_slots=0,
            status="SETTLED",
            payout_status="SUCCEEDED",
            payout_reference="PO-SEED-GARRI001",
            payout_amount_kobo=2_400_000,
            funding_deadline=now - timedelta(days=5),
        ),
        # Sandbox-Live-Payout Micro Pool (<= NGN 200 total payout to pass Novac Test Mode NGN 200 transfer cap!)
        SupplyPool(
            id=POOL_LIVE_MICRO_ID,
            supplier_id=SUPPLIER_1_ID,
            title="OAU Exam Past Questions Print Pack (Live Sandbox Payout Demo)",
            description=(
                "2-slot micro bulk print pack priced at NGN 100/slot (NGN 200 total) so judges "
                "can trigger an unsimulated live Novac Sandbox transfer within the NGN 200 test cap."
            ),
            category="Academics & Lab Gear",
            normalized_item_key="past_questions_pack",
            image_url="https://images.unsplash.com/photo-1456513080510-7bf3a84b82f8?auto=format&fit=crop&w=800&q=80",
            pickup_location="Motion Ground / White House",
            pickup_window="Ready within 2 hrs of pool fill",
            solo_price_kobo=25_000,
            slot_price_kobo=10_000,
            min_slots=2,
            max_slots=2,
            paid_slots=1,
            confirmed_slots=0,
            disputed_slots=0,
            status="FUNDING",
            payout_status="NONE",
            funding_deadline=now + timedelta(days=3),
        ),
    ]
    for pool in pools_spec:
        existing = await session.get(SupplyPool, pool.id)
        if existing is None:
            session.add(pool)
    await session.flush()

    # 4. Sample SlotOrders
    orders_spec = [
        SlotOrder(
            id=det_id("order.ada.labcoat.01"),
            supply_pool_id=POOL_LABCOAT_ID,
            student_id=SANDBOX_STUDENT_ID,
            quantity=1,
            unit_price_kobo=520_000,
            fee_kobo=compute_fee_kobo(520_000, 1),
            total_paid_kobo=520_000 + compute_fee_kobo(520_000, 1),
            novac_reference="OAU-LABC-9A1B2C3D4E",
            novac_transaction_id="SEED-TXN-LABC-01",
            status="PAID_IN_ESCROW",
            pickup_code="OAU-7K4M",
            hold_expires_at=now - timedelta(days=1),
            paid_at=now - timedelta(days=1),
        ),
        SlotOrder(
            id=det_id("order.chinedu.labcoat.02"),
            supply_pool_id=POOL_LABCOAT_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            quantity=3,
            unit_price_kobo=520_000,
            fee_kobo=compute_fee_kobo(520_000, 3),
            total_paid_kobo=(520_000 * 3) + compute_fee_kobo(520_000, 3),
            novac_reference="OAU-LABC-5F6E7D8C9B",
            novac_transaction_id="SEED-TXN-LABC-02",
            status="CONFIRMED_RECEIVED",
            pickup_code="OAU-3V8N",
            hold_expires_at=now - timedelta(days=1),
            paid_at=now - timedelta(days=1),
            confirmed_at=now - timedelta(hours=3),
        ),
        SlotOrder(
            id=det_id("order.ada.garri.02"),
            supply_pool_id=POOL_PAST_GARRI_ID,
            student_id=SANDBOX_STUDENT_ID,
            quantity=1,
            unit_price_kobo=480_000,
            fee_kobo=compute_fee_kobo(480_000, 1),
            total_paid_kobo=480_000 + compute_fee_kobo(480_000, 1),
            novac_reference="OAU-GARI-1E2F3A4B5C",
            novac_transaction_id="SEED-TXN-GARI-01",
            status="CONFIRMED_RECEIVED",
            pickup_code="OAU-9P2X",
            hold_expires_at=now - timedelta(days=5),
            paid_at=now - timedelta(days=5),
            confirmed_at=now - timedelta(days=4),
        ),
        SlotOrder(
            id=det_id("order.chinedu.garri.03"),
            supply_pool_id=POOL_PAST_GARRI_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            quantity=4,
            unit_price_kobo=480_000,
            fee_kobo=compute_fee_kobo(480_000, 4),
            total_paid_kobo=(480_000 * 4) + compute_fee_kobo(480_000, 4),
            novac_reference="OAU-GARI-8B7A6C5D4E",
            novac_transaction_id="SEED-TXN-GARI-02",
            status="CONFIRMED_RECEIVED",
            pickup_code="OAU-6T5R",
            hold_expires_at=now - timedelta(days=5),
            paid_at=now - timedelta(days=5),
            confirmed_at=now - timedelta(days=4),
        ),
        SlotOrder(
            id=det_id("order.ada.eggs.disputed.03"),
            supply_pool_id=POOL_DISPUTED_EGGS_ID,
            student_id=SANDBOX_STUDENT_ID,
            quantity=1,
            unit_price_kobo=490_000,
            fee_kobo=compute_fee_kobo(490_000, 1),
            total_paid_kobo=490_000 + compute_fee_kobo(490_000, 1),
            novac_reference="OAU-EGGS-7C6D5E8K2P",
            novac_transaction_id="SEED-TXN-EGGS-01",
            status="DISPUTED",
            pickup_code="OAU-4M8Q",
            dispute_reason="Several crates arrived cracked at Awolowo Hall Gate.",
            hold_expires_at=now - timedelta(days=2),
            paid_at=now - timedelta(days=2),
        ),
        # M6: Matching SlotOrders so POOL_DISPUTED_EGGS_ID accounting sums to exact paid_slots=5 (2 confirmed + 2 paid + 1 disputed)
        SlotOrder(
            id=det_id("order.chinedu.eggs.confirmed.04"),
            supply_pool_id=POOL_DISPUTED_EGGS_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            quantity=2,
            unit_price_kobo=490_000,
            fee_kobo=compute_fee_kobo(490_000, 2),
            total_paid_kobo=(490_000 * 2) + compute_fee_kobo(490_000, 2),
            novac_reference="OAU-EGGS-2B3C4D5E6F",
            novac_transaction_id="SEED-TXN-EGGS-02",
            status="CONFIRMED_RECEIVED",
            pickup_code="OAU-8C3D",
            hold_expires_at=now - timedelta(days=2),
            paid_at=now - timedelta(days=2),
            confirmed_at=now - timedelta(days=1),
        ),
        SlotOrder(
            id=det_id("order.daniel.eggs.escrow.05"),
            supply_pool_id=POOL_DISPUTED_EGGS_ID,
            student_id=SANDBOX_SUPPLIER_2_USER_ID,
            quantity=2,
            unit_price_kobo=490_000,
            fee_kobo=compute_fee_kobo(490_000, 2),
            total_paid_kobo=(490_000 * 2) + compute_fee_kobo(490_000, 2),
            novac_reference="OAU-EGGS-9F8E7D6C5B",
            novac_transaction_id="SEED-TXN-EGGS-03",
            status="PAID_IN_ESCROW",
            pickup_code="OAU-6F7G",
            hold_expires_at=now - timedelta(days=2),
            paid_at=now - timedelta(days=2),
        ),
        # M6: Matching SlotOrders so POOL_BUS_ID accounting sums to exact paid_slots=9 (refundable on process-expiry!)
        SlotOrder(
            id=det_id("order.chinedu.bus.01"),
            supply_pool_id=POOL_BUS_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            quantity=5,
            unit_price_kobo=850_000,
            fee_kobo=compute_fee_kobo(850_000, 5),
            total_paid_kobo=(850_000 * 5) + compute_fee_kobo(850_000, 5),
            novac_reference="OAU-BUS1-3A4B5C6D7E",
            novac_transaction_id="SEED-TXN-BUS-01",
            status="PAID_IN_ESCROW",
            pickup_code="OAU-5B9C",
            hold_expires_at=now - timedelta(hours=6),
            paid_at=now - timedelta(hours=6),
        ),
        SlotOrder(
            id=det_id("order.daniel.bus.02"),
            supply_pool_id=POOL_BUS_ID,
            student_id=SANDBOX_SUPPLIER_2_USER_ID,
            quantity=4,
            unit_price_kobo=850_000,
            fee_kobo=compute_fee_kobo(850_000, 4),
            total_paid_kobo=(850_000 * 4) + compute_fee_kobo(850_000, 4),
            novac_reference="OAU-BUS1-8E7D6C5B4A",
            novac_transaction_id="SEED-TXN-BUS-02",
            status="PAID_IN_ESCROW",
            pickup_code="OAU-7D2E",
            hold_expires_at=now - timedelta(hours=5),
            paid_at=now - timedelta(hours=5),
        ),
        SlotOrder(
            id=det_id("order.chinedu.rice.01"),
            supply_pool_id=POOL_RICE_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            quantity=3,
            unit_price_kobo=1_250_000,
            fee_kobo=compute_fee_kobo(1_250_000, 3),
            total_paid_kobo=(1_250_000 * 3) + compute_fee_kobo(1_250_000, 3),
            novac_reference="OAU-RICE-7F4E2D1C8B",
            novac_transaction_id="SEED-TXN-RICE-01",
            status="PAID_IN_ESCROW",
            pickup_code="OAU-5H2W",
            hold_expires_at=now - timedelta(hours=4),
            paid_at=now - timedelta(hours=4),
        ),
        SlotOrder(
            id=det_id("order.chinedu.micro.01"),
            supply_pool_id=POOL_LIVE_MICRO_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            quantity=1,
            unit_price_kobo=10_000,
            fee_kobo=compute_fee_kobo(10_000, 1),
            total_paid_kobo=10_000 + compute_fee_kobo(10_000, 1),
            novac_reference="OAU-MICR-1A2B3C4D5E",
            novac_transaction_id="SEED-TXN-MICR-01",
            status="PAID_IN_ESCROW",
            pickup_code="OAU-2J9K",
            hold_expires_at=now - timedelta(hours=2),
            paid_at=now - timedelta(hours=2),
        ),
    ]
    for order in orders_spec:
        existing = await session.get(SlotOrder, order.id)
        if existing is None:
            session.add(order)
    await session.flush()

    # 5. Seed Ratings (only on confirmed orders!)
    ratings_spec = [
        SupplierRating(
            id=det_id("rating.chinedu.garri"),
            supply_pool_id=POOL_PAST_GARRI_ID,
            slot_order_id=det_id("order.chinedu.garri.03"),
            supplier_id=SUPPLIER_1_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            stars=5,
            comment="Exact measure at SUB Car Park, super smooth pickup!",
        ),
        SupplierRating(
            id=det_id("rating.chinedu.labcoat"),
            supply_pool_id=POOL_LABCOAT_ID,
            slot_order_id=det_id("order.chinedu.labcoat.02"),
            supplier_id=SUPPLIER_2_ID,
            student_id=SANDBOX_STUDENT_2_ID,
            stars=5,
            comment="Thick cotton lab coats, inspected before sharing my code.",
        ),
    ]
    for rating in ratings_spec:
        existing = await session.get(SupplierRating, rating.id)
        if existing is None:
            session.add(rating)

    # 6. Seed Demand Pools & Requests
    demand_pools_spec = [
        (
            det_id("demand.indomie.01"),
            "indomie_super_pack_carton",
            "Foodstuffs & Groceries",
            "Indomie Super Pack Cartons",
            9,
            1_050_000,
            [
                ("Need 1 carton Indomie Super Pack around 10.5k", 1_050_000),
                ("Looking for bulk indomie super pack carton split", 1_000_000),
            ],
        ),
        (
            det_id("demand.gas.01"),
            "cooking_gas_refill",
            "Hostel & Utilities",
            "12.5kg Cooking Gas Bulk Refill",
            6,
            1_350_000,
            [
                ("12.5kg gas refill group discount", 1_350_000),
                ("Cooking gas bulk refill for exam period", 1_300_000),
            ],
        ),
        (
            det_id("demand.drawboard.01"),
            "engineering_drawing_board",
            "Academics & Lab Gear",
            "Engineering Drawing Board + T-Square",
            7,
            900_000,
            [
                ("MEE 201 drawing board and T-square bulk", 900_000),
                ("Need drawing board under 9.5k", 950_000),
            ],
        ),
    ]
    for dp_id, key, cat, title, count, avg_price, samples in demand_pools_spec:
        existing_dp = await session.get(DemandPool, dp_id)
        if existing_dp is None:
            # Also check open partial index collision in case created live
            res = await session.execute(
                select(DemandPool).where(
                    DemandPool.normalized_item_key == key, DemandPool.status == "OPEN"
                )
            )
            if res.scalar_one_or_none() is None:
                session.add(
                    DemandPool(
                        id=dp_id,
                        normalized_item_key=key,
                        category=cat,
                        display_title=title,
                        request_count=count,
                        avg_target_price_kobo=avg_price,
                        status="OPEN",
                    )
                )
                await session.flush()
                for idx, (raw_txt, price) in enumerate(samples):
                    session.add(
                        DemandRequest(
                            id=det_id(f"demand.req.{key}.{idx}"),
                            demand_pool_id=dp_id,
                            student_id=SANDBOX_STUDENT_ID if idx == 0 else SANDBOX_STUDENT_2_ID,
                            raw_item_text=raw_txt,
                            quantity=1,
                            target_price_kobo=price,
                            ai_source="FALLBACK",
                        )
                    )

    # 7. Seed Escrow Ledger Events
    ledger_spec = [
        EscrowLedgerEvent(
            id=det_id("ledger.rice.01"),
            supply_pool_id=POOL_RICE_ID,
            slot_order_id=det_id("order.chinedu.rice.01"),
            event_type="CREDIT_ESCROW",
            amount_kobo=3_750_000,
            external_ref="OAU-RICE-7F4E2D1C8B",
            idempotency_key="seed:credit:OAU-RICE-7F4E2D1C8B",
            metadata_json={"seeded": True},
        ),
        EscrowLedgerEvent(
            id=det_id("ledger.labcoat.01"),
            supply_pool_id=POOL_LABCOAT_ID,
            slot_order_id=det_id("order.ada.labcoat.01"),
            event_type="CREDIT_ESCROW",
            amount_kobo=520_000,
            external_ref="OAU-LABC-9A1B2C3D4E",
            idempotency_key="seed:credit:OAU-LABC-9A1B2C3D4E",
            metadata_json={"seeded": True},
        ),
        EscrowLedgerEvent(
            id=det_id("ledger.eggs.dispute.01"),
            supply_pool_id=POOL_DISPUTED_EGGS_ID,
            slot_order_id=det_id("order.ada.eggs.disputed.03"),
            event_type="DISPUTE_FREEZE",
            amount_kobo=490_000,
            external_ref="DISP-EGGS-01",
            idempotency_key="seed:dispute:order.ada.eggs.disputed.03",
            metadata_json={"reason": "Cracked crates reported before pickup code handover"},
        ),
        EscrowLedgerEvent(
            id=det_id("ledger.garri.payout.01"),
            supply_pool_id=POOL_PAST_GARRI_ID,
            slot_order_id=None,
            event_type="PAYOUT_SUPPLIER",
            amount_kobo=2_400_000,
            external_ref="PO-SEED-GARRI001",
            idempotency_key="seed:payout:PO-SEED-GARRI001",
            metadata_json={"seeded": True},
        ),
    ]
    for ev in ledger_spec:
        existing_ev = await session.get(EscrowLedgerEvent, ev.id)
        if existing_ev is None:
            session.add(ev)

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
