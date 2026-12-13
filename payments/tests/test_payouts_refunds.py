"""Phase 4 (G4) tests for single-tranche retry-safe payouts and convergent pool refunds."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException

from payments.contracts import AuthenticatedActor
from payments.mock_novac import MockNovacClient
from payments.novac_client import NovacClient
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
    "supplier_owner": AuthenticatedActor(
        user_id="usr_supplier_01",
        email="mamatobi@vendor.example.com",
        full_name="Mama Tobi",
        role="SUPPLIER",
        supplier_id="sup_01",
        supplier_status="VERIFIED",
    ),
    "supplier_other": AuthenticatedActor(
        user_id="usr_supplier_02",
        email="other@vendor.example.com",
        full_name="Other Vendor",
        role="SUPPLIER",
        supplier_id="sup_02",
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
    novac_client: object | None = None,
) -> tuple[FastAPI, object, FakePaymentDomainPort]:
    novac = novac_client or MockNovacClient()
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
    app.include_router(create_payments_router(novac, domain, auth_dep))  # type: ignore[arg-type]
    return app, novac, domain


def _auth(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


async def _fund_and_confirm_pool(
    client: httpx.AsyncClient,
    domain: FakePaymentDomainPort,
    *,
    confirm_count: int = 2,
) -> list[str]:
    order_ids: list[str] = []
    for actor_key in ("student1", "student2"):
        init = await client.post(
            "/api/payments/initiate",
            headers=_auth(actor_key),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert init.status_code == 200
        ref = init.json()["data"]["novac_reference"]
        oid = init.json()["data"]["order_id"]
        ver = await client.get(f"/api/payments/verify/{ref}", headers=_auth(actor_key))
        assert ver.status_code == 200
        order_ids.append(oid)

    domain.pools["pool_rice_01"]["status"] = "READY_FOR_PICKUP"
    for oid in order_ids[:confirm_count]:
        domain.orders[oid]["status"] = "CONFIRMED_RECEIVED"
        domain.pools["pool_rice_01"]["confirmed_slots"] += domain.orders[oid]["quantity"]
    return order_ids


@pytest.mark.asyncio
async def test_release_payout_happy_path_and_double_payout_prevention() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await _fund_and_confirm_pool(client, domain, confirm_count=2)

        res = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        data = res.json()["data"]
        assert data["payout_status"] == "SUCCEEDED"
        assert data["pool_status"] == "SETTLED"
        assert data["simulated_sandbox_fallback"] is False
        assert domain.pools["pool_rice_01"]["payout_amount_kobo"] == 2_500_000

        payout_events = [e for e in domain.ledger_events if e["event_type"] == "PAYOUT_SUPPLIER"]
        assert len(payout_events) == 1
        assert payout_events[0]["amount_kobo"] == 2_500_000

        # Second call cannot trigger double payout
        second = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "PAYOUT_NOT_ELIGIBLE"


@pytest.mark.asyncio
async def test_release_payout_auth_and_eligibility_gates() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Only 1 of 2 confirmed -> below threshold for paid_slots <= 2 (needs 100%)
        await _fund_and_confirm_pool(client, domain, confirm_count=1)

        assert (
            await client.post(
                "/api/payments/pools/pool_rice_01/release", headers=_auth("student1")
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_other")
            )
        ).status_code == 403

        below = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert below.status_code == 409
        assert below.json()["error"]["code"] == "PAYOUT_NOT_ELIGIBLE"

        # Active dispute also blocks supplier payout
        domain.pools["pool_rice_01"]["confirmed_slots"] = 2
        domain.pools["pool_rice_01"]["disputed_slots"] = 1
        disputed = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert disputed.status_code == 409


@pytest.mark.asyncio
async def test_release_payout_retry_safe_reuses_same_reference() -> None:
    app, novac, domain = _build_app()
    assert isinstance(novac, MockNovacClient)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await _fund_and_confirm_pool(client, domain, confirm_count=2)
        novac.fail_next_transfer = True

        first = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert first.status_code == 200
        d1 = first.json()["data"]
        assert d1["payout_status"] == "FAILED_RETRYABLE"
        assert d1["pool_status"] == "READY_FOR_PICKUP"
        ref1 = d1["payout_reference"]

        # Retry succeeds and MUST reuse exact same payout_reference
        second = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert second.status_code == 200
        d2 = second.json()["data"]
        assert d2["payout_reference"] == ref1
        assert d2["payout_status"] == "SUCCEEDED"
        assert d2["pool_status"] == "SETTLED"


@pytest.mark.asyncio
async def test_admin_dispute_override_release_succeeds_for_admin_only() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await _fund_and_confirm_pool(client, domain, confirm_count=0)
        domain.pools["pool_rice_01"]["status"] = "DISPUTED"

        sup_try = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
        )
        assert sup_try.status_code == 409

        admin_res = await client.post(
            "/api/payments/pools/pool_rice_01/release", headers=_auth("admin")
        )
        assert admin_res.status_code == 200
        assert admin_res.json()["data"]["pool_status"] == "SETTLED"


@pytest.mark.asyncio
async def test_release_payout_sandbox_200_ngn_cap_fallback_with_novac_client() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/initiate":
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "statusCode": "01",
                        "paymentRedirectUrl": "https://checkout.novacpayment.com/pay/payments?reference=test",
                    },
                },
            )
        if request.url.path.endswith("/verify"):
            ref = request.url.path.split("/")[-2]
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "status": "successful",
                        "id": 999111,
                        "transactionReference": ref,
                        "amount": 12750,
                    },
                },
            )
        if request.url.path == "/api/v1/transfers":
            return httpx.Response(
                400,
                json={
                    "success": False,
                    "message": "Test amount must not be greater than NGN 200.",
                },
            )
        raise AssertionError(f"Unexpected path: {request.url.path}")

    real_novac = NovacClient(
        public_key="nc_testpk_dummy_public_key_1234567890",
        secret_key="nc_testsk_dummy_secret_key_1234567890",
        simulate_settlement_on_sandbox_limit=True,
        transport=httpx.MockTransport(handler),
    )
    try:
        app, _, domain = _build_app(novac_client=real_novac)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await _fund_and_confirm_pool(client, domain, confirm_count=2)
            res = await client.post(
                "/api/payments/pools/pool_rice_01/release", headers=_auth("supplier_owner")
            )
            assert res.status_code == 200
            data = res.json()["data"]
            assert data["payout_status"] == "SUCCEEDED"
            assert data["pool_status"] == "SETTLED"
            assert data["simulated_sandbox_fallback"] is True
    finally:
        await real_novac.aclose()


@pytest.mark.asyncio
async def test_refund_all_requires_admin_and_refunds_all_orders() -> None:
    app, novac, domain = _build_app()
    assert isinstance(novac, MockNovacClient)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        order_ids = await _fund_and_confirm_pool(client, domain, confirm_count=0)
        domain.pools["pool_rice_01"]["status"] = "FUNDING"

        for non_admin in ("student1", "supplier_owner"):
            denied = await client.post(
                "/api/payments/pools/pool_rice_01/refund-all",
                headers=_auth(non_admin),
                json={"reason": "Pool expired"},
            )
            assert denied.status_code == 403

        ok = await client.post(
            "/api/payments/pools/pool_rice_01/refund-all",
            headers=_auth("admin"),
            json={"reason": "Funding deadline passed with insufficient slots"},
        )
        assert ok.status_code == 200
        data = ok.json()["data"]
        assert data == {
            "supply_pool_id": "pool_rice_01",
            "refunded_count": 2,
            "failed_count": 0,
            "pool_status": "EXPIRED_REFUNDED",
        }
        assert all(domain.orders[oid]["status"] == "REFUNDED" for oid in order_ids)
        refund_events = [e for e in domain.ledger_events if e["event_type"] == "REFUND_BUYER"]
        assert len(refund_events) == 2


@pytest.mark.asyncio
async def test_refund_all_partial_failure_converges_safely_on_retry() -> None:
    app, novac, domain = _build_app()
    assert isinstance(novac, MockNovacClient)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        order_ids = await _fund_and_confirm_pool(client, domain, confirm_count=0)
        oid1, oid2 = order_ids
        novac.fail_refund_orders.add(oid1)

        first = await client.post(
            "/api/payments/pools/pool_rice_01/refund-all",
            headers=_auth("admin"),
            json={"reason": "Funding deadline expired"},
        )
        assert first.status_code == 200
        d1 = first.json()["data"]
        assert d1["refunded_count"] == 1
        assert d1["failed_count"] == 1
        # Pool must NOT close prematurely while oid1 is still REFUND_PENDING
        assert domain.orders[oid2]["status"] == "REFUNDED"
        assert domain.orders[oid1]["status"] == "REFUND_PENDING"
        assert domain.pools["pool_rice_01"]["status"] != "EXPIRED_REFUNDED"

        # Clear transient failure and retry -> only oid1 is refunded; oid2 is NOT refunded twice
        novac.fail_refund_orders.discard(oid1)
        second = await client.post(
            "/api/payments/pools/pool_rice_01/refund-all",
            headers=_auth("admin"),
            json={"reason": "Retry remaining refunds"},
        )
        assert second.status_code == 200
        d2 = second.json()["data"]
        assert d2 == {
            "supply_pool_id": "pool_rice_01",
            "refunded_count": 1,
            "failed_count": 0,
            "pool_status": "EXPIRED_REFUNDED",
        }
        assert domain.orders[oid1]["status"] == "REFUNDED"
        assert len(novac.refunds) == 2
        refund_events = [e for e in domain.ledger_events if e["event_type"] == "REFUND_BUYER"]
        assert len(refund_events) == 2
