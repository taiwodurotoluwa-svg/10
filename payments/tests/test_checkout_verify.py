"""Phase 2 (G2) tests for `/api/payments/initiate` and `/api/payments/verify/{reference}`."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException

from payments.contracts import AuthenticatedActor
from payments.mock_novac import MockNovacClient
from payments.router import create_payments_router
from payments.tests.fake_domain import FakePaymentDomainPort

ACTORS: dict[str, AuthenticatedActor] = {
    "student1": AuthenticatedActor(
        user_id="usr_student_01",
        email="ada.okafor@student.oauife.edu.ng",
        full_name="Ada Okafor",
        role="STUDENT",
        matric_no="CSC/2023/045",
    ),
    "student2": AuthenticatedActor(
        user_id="usr_student_02",
        email="tunde.bello@student.oauife.edu.ng",
        full_name="Tunde Bello",
        role="STUDENT",
        matric_no="EEE/2022/109",
    ),
    "student_vendor": AuthenticatedActor(
        user_id="usr_sv_01",
        email="chidi.eze@student.oauife.edu.ng",
        full_name="Chidi Eze",
        role="SUPPLIER",
        matric_no="MEE/2021/012",
        supplier_id="sup_02",
        supplier_status="VERIFIED",
    ),
    "supplier_nonstudent": AuthenticatedActor(
        user_id="usr_supplier_01",
        email="mamatobi@vendor.example.com",
        full_name="Mama Tobi",
        role="SUPPLIER",
        matric_no=None,
        supplier_id="sup_01",
        supplier_status="VERIFIED",
    ),
    "admin": AuthenticatedActor(
        user_id="usr_admin_01",
        email="admin@oau.example.com",
        full_name="Escrow Admin",
        role="ADMIN",
    ),
}


def _build_app(
    *,
    rate_limit_per_minute: int = 30,
) -> tuple[FastAPI, MockNovacClient, FakePaymentDomainPort]:
    novac = MockNovacClient()
    domain = FakePaymentDomainPort()

    async def auth_dep(authorization: str | None = Header(default=None)) -> AuthenticatedActor:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=401,
                detail={"code": "UNAUTHORIZED", "message": "Authentication required."},
            )
        token = authorization.removeprefix("Bearer ").strip()
        actor = ACTORS.get(token)
        if actor is None:
            raise HTTPException(
                status_code=401,
                detail={"code": "UNAUTHORIZED", "message": "Invalid token."},
            )
        return actor

    app = FastAPI()
    app.include_router(
        create_payments_router(
            novac,
            domain,
            auth_dep,
            rate_limit_per_minute=rate_limit_per_minute,
        )
    )
    return app, novac, domain


def _auth(actor_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {actor_key}"}


@pytest.mark.asyncio
async def test_initiate_happy_path_student_and_student_vendor_and_server_pricing() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated rejected
        unauth = await client.post(
            "/api/payments/initiate", json={"supply_pool_id": "pool_rice_01", "quantity": 1}
        )
        assert unauth.status_code == 401

        # Non-student supplier without matric_no forbidden
        no_matric = await client.post(
            "/api/payments/initiate",
            headers=_auth("supplier_nonstudent"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert no_matric.status_code == 403
        assert no_matric.json()["error"]["code"] == "FORBIDDEN"

        # Student initiates with client-tampered extra price/user fields (must be ignored!)
        res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={
                "supply_pool_id": "pool_rice_01",
                "quantity": 1,
                "unit_price_kobo": 1,
                "total_paid_kobo": 1,
                "user_id": "usr_admin_01",
            },
        )
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        body = res.json()
        assert body["ok"] is True
        data = body["data"]
        assert data["principal_kobo"] == 1_250_000
        assert data["fee_kobo"] == 25_000
        assert data["total_paid_kobo"] == 1_275_000
        assert data["payment_redirect_url"].startswith("https://checkout.novacpayment.com/")
        assert domain.orders[data["order_id"]]["student_id"] == "usr_student_01"

        # Student-vendor WITH matric_no is allowed to buy slots too
        res_sv = await client.post(
            "/api/payments/initiate",
            headers=_auth("student_vendor"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert res_sv.status_code == 200


@pytest.mark.asyncio
async def test_initiate_releases_hold_when_novac_checkout_fails() -> None:
    app, novac, domain = _build_app()
    domain.pools["pool_rice_01"]["max_slots"] = 1
    novac.fail_next_initiate = True

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        fail_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert fail_res.status_code == 502
        assert fail_res.json()["error"]["code"] == "NOVAC_API_ERROR"
        assert len(domain.orders) == 1
        failed_order = next(iter(domain.orders.values()))
        assert failed_order["status"] == "EXPIRED_UNPAID"

        # Hold was released -> another student can immediately reserve that last slot
        ok_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student2"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert ok_res.status_code == 200


@pytest.mark.asyncio
async def test_verify_happy_path_updates_pool_and_ledger() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 2},
        )
        ref = init_res.json()["data"]["novac_reference"]

        ver_res = await client.get(f"/api/payments/verify/{ref}", headers=_auth("student1"))
        assert ver_res.status_code == 200
        assert ver_res.headers["cache-control"] == "no-store"
        order = ver_res.json()["data"]
        assert order["status"] == "PAID_IN_ESCROW"
        assert order["pickup_code"].startswith("OAU-")
        assert len(order["pickup_code"]) == 8
        assert domain.pools["pool_rice_01"]["paid_slots"] == 2
        assert domain.pools["pool_rice_01"]["status"] == "ESCROWED_LOCKED"
        assert len(domain.ledger_events) == 1
        assert domain.ledger_events[0]["event_type"] == "CREDIT_ESCROW"
        assert "***" in domain.ledger_events[0]["external_ref"]


@pytest.mark.asyncio
@pytest.mark.parametrize("provider_status", ["PENDING", "FAILED"])
async def test_verify_pending_or_failed_never_credits_slot(provider_status: str) -> None:
    app, novac, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init_res.json()["data"]["novac_reference"]
        await novac.set_transaction_status(ref, provider_status)  # type: ignore[arg-type]

        ver_res = await client.get(f"/api/payments/verify/{ref}", headers=_auth("student1"))
        assert ver_res.status_code == 200
        order = ver_res.json()["data"]
        assert order["status"] == "PENDING_PAYMENT"
        assert order["pickup_code"] is None
        assert domain.pools["pool_rice_01"]["paid_slots"] == 0
        assert domain.ledger_events == []


@pytest.mark.asyncio
async def test_verify_enforces_ownership_and_allows_admin() -> None:
    app, _, _ = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init_res.json()["data"]["novac_reference"]

        # Another student cannot verify or steal pickup_code
        other_student = await client.get(
            f"/api/payments/verify/{ref}", headers=_auth("student2")
        )
        assert other_student.status_code == 403
        assert other_student.json()["error"]["code"] == "FORBIDDEN"

        # Non-owner supplier cannot verify or steal pickup_code
        supplier_attempt = await client.get(
            f"/api/payments/verify/{ref}", headers=_auth("supplier_nonstudent")
        )
        assert supplier_attempt.status_code == 403

        # Admin is permitted
        admin_res = await client.get(f"/api/payments/verify/{ref}", headers=_auth("admin"))
        assert admin_res.status_code == 200
        assert admin_res.json()["data"]["status"] == "PAID_IN_ESCROW"


@pytest.mark.asyncio
async def test_verify_rejects_tampered_amount_and_logs_mismatch() -> None:
    app, novac, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init_res.json()["data"]["novac_reference"]
        await novac.set_transaction_status(ref, "SUCCESS", amount_kobo=100_000)

        ver_res = await client.get(f"/api/payments/verify/{ref}", headers=_auth("student1"))
        assert ver_res.status_code == 400
        assert ver_res.json()["error"]["code"] == "NOVAC_API_ERROR"
        assert domain.pools["pool_rice_01"]["paid_slots"] == 0
        assert len(domain.ledger_events) == 1
        assert domain.ledger_events[0]["event_type"] == "AMOUNT_MISMATCH"


@pytest.mark.asyncio
async def test_verify_concurrent_race_credits_strictly_once() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init_res = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init_res.json()["data"]["novac_reference"]

        responses = await asyncio.gather(
            *[
                client.get(f"/api/payments/verify/{ref}", headers=_auth("student1"))
                for _ in range(5)
            ]
        )
        assert all(r.status_code == 200 for r in responses)
        codes = {r.json()["data"]["pickup_code"] for r in responses}
        assert len(codes) == 1
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1
        assert len(domain.ledger_events) == 1


@pytest.mark.asyncio
async def test_verify_late_overbook_triggers_automatic_refund() -> None:
    app, novac, domain = _build_app()
    domain.pools["pool_rice_01"]["max_slots"] = 1
    domain.pools["pool_rice_01"]["min_slots"] = 1

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Student 1 initiates, then hold expires before payment
        init1 = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        order1_id = init1.json()["data"]["order_id"]
        ref1 = init1.json()["data"]["novac_reference"]
        domain.orders[order1_id]["hold_expires_at"] = datetime.now(timezone.utc) - timedelta(
            minutes=1
        )

        # Student 2 initiates and pays for the single available slot
        init2 = await client.post(
            "/api/payments/initiate",
            headers=_auth("student2"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref2 = init2.json()["data"]["novac_reference"]
        ver2 = await client.get(f"/api/payments/verify/{ref2}", headers=_auth("student2"))
        assert ver2.status_code == 200
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1

        # Student 1's late payment verifies -> must auto-refund, never oversell!
        ver1 = await client.get(f"/api/payments/verify/{ref1}", headers=_auth("student1"))
        assert ver1.status_code == 200
        assert ver1.json()["data"]["status"] == "REFUNDED"
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1
        assert len(novac.refunds) == 1
        event_types = [e["event_type"] for e in domain.ledger_events]
        assert "OVERBOOK_REFUND" in event_types
        assert "REFUND_BUYER" in event_types


@pytest.mark.asyncio
async def test_rate_limit_and_invalid_reference_rejected() -> None:
    app, _, _ = _build_app(rate_limit_per_minute=2)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        bad_ref = await client.get("/api/payments/verify/bad", headers=_auth("student1"))
        assert bad_ref.status_code == 400
        assert bad_ref.json()["error"]["code"] == "INVALID_REFERENCE"

        # 2nd verify consumes the 2-per-minute quota; 3rd returns 429
        await client.get("/api/payments/verify/OAU-MISSING-123456", headers=_auth("student1"))
        limited = await client.get(
            "/api/payments/verify/OAU-MISSING-123456", headers=_auth("student1")
        )
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "RATE_LIMITED"
