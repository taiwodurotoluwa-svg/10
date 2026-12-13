"""Phase 5 (G5) end-to-end payment lifecycle, OpenAPI contract, resilience, and live smoke tests."""

from __future__ import annotations

import json
import os
import pathlib
import time

import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException

from payments.contracts import AuthenticatedActor, CheckoutInitData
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

    app = FastAPI(title="Project 10 Payments API")
    app.include_router(create_payments_router(novac, domain, auth_dep))  # type: ignore[arg-type]
    return app, novac, domain


def _auth(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def test_openapi_schema_matches_all_7_frozen_payment_routes() -> None:
    app, _, _ = _build_app()
    schema = app.openapi()
    paths = schema["paths"]

    expected = {
        "/api/payments/banks": {"get"},
        "/api/payments/banks/verify": {"post"},
        "/api/payments/initiate": {"post"},
        "/api/payments/verify/{reference}": {"get"},
        "/api/payments/webhooks/novac": {"post"},
        "/api/payments/pools/{pool_id}/release": {"post"},
        "/api/payments/pools/{pool_id}/refund-all": {"post"},
    }
    for path, methods in expected.items():
        assert path in paths, f"Missing route {path}"
        assert methods.issubset(set(paths[path].keys()))


@pytest.mark.asyncio
async def test_full_end_to_end_escrow_lifecycle_webhook_plus_verify_to_settlement() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Supplier verifies bank list & account during onboarding
        banks = await client.get("/api/payments/banks")
        assert banks.status_code == 200
        assert any(b["bank_code"] == "000014" for b in banks.json()["data"])

        acct = await client.post(
            "/api/payments/banks/verify",
            headers=_auth("supplier_owner"),
            json={"bank_code": "000014", "account_number": "0123456789"},
        )
        assert acct.status_code == 200
        assert acct.json()["data"]["verified_account_name"] == "ADEYEMI TOBI GRACE"

        # 2. Student 1 initiates & settles via Novac webhook
        init1 = await client.post(
            "/api/payments/initiate",
            headers=_auth("student1"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert init1.status_code == 200
        ref1 = init1.json()["data"]["novac_reference"]
        oid1 = init1.json()["data"]["order_id"]

        hook1 = await client.post(
            "/api/payments/webhooks/novac",
            headers={"X-Forwarded-For": "18.233.137.110"},
            json={
                "notify": "transaction",
                "notifyType": "successful",
                "data": {"transactionReference": ref1},
            },
        )
        assert hook1.status_code == 200
        assert hook1.json() == {"received": True}

        # 3. Student 2 initiates & settles via frontend redirect verify
        init2 = await client.post(
            "/api/payments/initiate",
            headers=_auth("student2"),
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        assert init2.status_code == 200
        ref2 = init2.json()["data"]["novac_reference"]
        oid2 = init2.json()["data"]["order_id"]

        ver2 = await client.get(f"/api/payments/verify/{ref2}", headers=_auth("student2"))
        assert ver2.status_code == 200
        assert ver2.json()["data"]["status"] == "PAID_IN_ESCROW"

        # Pool has min_slots=2 -> atomically locked
        assert domain.pools["pool_rice_01"]["paid_slots"] == 2
        assert domain.pools["pool_rice_01"]["status"] == "ESCROWED_LOCKED"

        # 4. Supplier marks ready & confirms both pickups
        domain.pools["pool_rice_01"]["status"] = "READY_FOR_PICKUP"
        for oid in (oid1, oid2):
            domain.orders[oid]["status"] = "CONFIRMED_RECEIVED"
            domain.pools["pool_rice_01"]["confirmed_slots"] += domain.orders[oid]["quantity"]

        # 5. Single-tranche payout settles pool cleanly
        release = await client.post(
            "/api/payments/pools/pool_rice_01/release",
            headers=_auth("supplier_owner"),
        )
        assert release.status_code == 200
        rel_data = release.json()["data"]
        assert rel_data["payout_status"] == "SUCCEEDED"
        assert rel_data["pool_status"] == "SETTLED"
        assert domain.pools["pool_rice_01"]["payout_amount_kobo"] == 2_500_000

        event_types = [e["event_type"] for e in domain.ledger_events]
        assert event_types.count("CREDIT_ESCROW") == 2
        assert event_types.count("PAYOUT_SUPPLIER") == 1


@pytest.mark.asyncio
async def test_ambiguous_payout_timeout_keeps_in_progress_lock() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/initiate":
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "statusCode": "01",
                        "paymentRedirectUrl": "https://checkout.novacpayment.com/pay/payments?reference=x",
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
                        "id": 777111,
                        "transactionReference": ref,
                        "amount": 12750,
                    },
                },
            )
        if request.url.path == "/api/v1/transfers":
            raise httpx.ReadTimeout("Timed out waiting for transfer response", request=request)
        raise AssertionError(f"Unexpected path: {request.url.path}")

    real_novac = NovacClient(
        public_key="nc_testpk_dummy_public_key_1234567890",
        secret_key="nc_testsk_dummy_secret_key_1234567890",
        transport=httpx.MockTransport(handler),
    )
    try:
        app, _, domain = _build_app(novac_client=real_novac)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            order_ids: list[str] = []
            for actor_key in ("student1", "student2"):
                init = await client.post(
                    "/api/payments/initiate",
                    headers=_auth(actor_key),
                    json={"supply_pool_id": "pool_rice_01", "quantity": 1},
                )
                ref = init.json()["data"]["novac_reference"]
                oid = init.json()["data"]["order_id"]
                await client.get(f"/api/payments/verify/{ref}", headers=_auth(actor_key))
                order_ids.append(oid)

            domain.pools["pool_rice_01"]["status"] = "READY_FOR_PICKUP"
            for oid in order_ids:
                domain.orders[oid]["status"] = "CONFIRMED_RECEIVED"
                domain.pools["pool_rice_01"]["confirmed_slots"] += 1

            timeout_res = await client.post(
                "/api/payments/pools/pool_rice_01/release",
                headers=_auth("supplier_owner"),
            )
            assert timeout_res.status_code == 502
            assert timeout_res.json()["error"]["code"] == "NOVAC_API_ERROR"
            # Critical: ambiguous timeout MUST leave IN_PROGRESS locked so retry cannot double-pay
            assert domain.pools["pool_rice_01"]["payout_status"] == "IN_PROGRESS"
            assert domain.pools["pool_rice_01"]["status"] == "READY_FOR_PICKUP"
    finally:
        await real_novac.aclose()


@pytest.mark.asyncio
async def test_refund_all_continues_when_one_provider_call_times_out() -> None:
    refund_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal refund_calls
        if request.url.path == "/api/v1/initiate":
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "statusCode": "01",
                        "paymentRedirectUrl": "https://checkout.novacpayment.com/pay/payments?reference=x",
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
                        "id": 888111,
                        "transactionReference": ref,
                        "amount": 12750,
                    },
                },
            )
        if request.url.path == "/api/v1/refund":
            refund_calls += 1
            if refund_calls == 1:
                raise httpx.ReadTimeout("Transient refund timeout", request=request)
            body = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "message": "Refund submitted and in progress",
                    "data": {
                        "refundReference": f"NR-{body['reference'][-6:]}",
                        "status": "pending",
                    },
                },
            )
        raise AssertionError(f"Unexpected path: {request.url.path}")

    real_novac = NovacClient(
        public_key="nc_testpk_dummy_public_key_1234567890",
        secret_key="nc_testsk_dummy_secret_key_1234567890",
        transport=httpx.MockTransport(handler),
    )
    try:
        app, _, domain = _build_app(novac_client=real_novac)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            oids: list[str] = []
            for actor_key in ("student1", "student2"):
                init = await client.post(
                    "/api/payments/initiate",
                    headers=_auth(actor_key),
                    json={"supply_pool_id": "pool_rice_01", "quantity": 1},
                )
                ref = init.json()["data"]["novac_reference"]
                oids.append(init.json()["data"]["order_id"])
                await client.get(f"/api/payments/verify/{ref}", headers=_auth(actor_key))

            res = await client.post(
                "/api/payments/pools/pool_rice_01/refund-all",
                headers=_auth("admin"),
                json={"reason": "Pool expired"},
            )
            assert res.status_code == 200
            data = res.json()["data"]
            assert data["refunded_count"] == 1
            assert data["failed_count"] == 1
            assert domain.orders[oids[0]]["status"] == "REFUND_PENDING"
            assert domain.orders[oids[1]]["status"] == "REFUNDED"
            assert domain.pools["pool_rice_01"]["status"] != "EXPIRED_REFUNDED"
    finally:
        await real_novac.aclose()


def _load_root_env_if_needed() -> None:
    if os.environ.get("NOVAC_PUBLIC_KEY") and os.environ.get("NOVAC_SECRET_KEY"):
        return
    env_path = pathlib.Path(__file__).resolve().parents[2] / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


@pytest.mark.asyncio
async def test_live_novac_client_smoke() -> None:
    if os.environ.get("RUN_LIVE_NOVAC_SMOKE") != "1":
        pytest.skip("Set RUN_LIVE_NOVAC_SMOKE=1 to run live Novac Sandbox smoke test.")

    _load_root_env_if_needed()
    async with NovacClient.from_env() as client:
        banks = await client.list_banks("NG")
        assert len(banks) >= 200
        assert any(b.bank_code == "000014" for b in banks)

        acct = await client.verify_bank_account("000014", "0123456789", "NGN")
        assert len(acct.verified_account_name.strip()) > 0

        ref = f"OAU-SMOKE-{int(time.time())}-0001"
        init_res = await client.initiate_checkout(
            CheckoutInitData(
                order_id="ord_smoke_01",
                novac_reference=ref,
                principal_kobo=1_000_000,
                fee_kobo=20_000,
                total_paid_kobo=1_020_000,
                currency="NGN",
                customer_email="ada.okafor@student.oauife.edu.ng",
                customer_first_name="Ada",
                customer_last_name="Okafor",
                pool_title="OAU Bulk Buy G5 Smoke Test",
                redirect_url="https://example.com/payment/callback",
            )
        )
        assert init_res.novac_reference == ref
        assert init_res.payment_redirect_url.startswith("https://")
        assert init_res.public_key is None
        if isinstance(init_res.raw_payload.get("data"), dict):
            assert init_res.raw_payload["data"].get("publicKey") == "[REDACTED]"
