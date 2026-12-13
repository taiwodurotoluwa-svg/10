"""Phase 3 (G3) tests for Novac webhooks, proxy IP extraction, and bank routes."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException
from starlette.requests import Request

from payments.contracts import AuthenticatedActor
from payments.mock_novac import MockNovacClient
from payments.router import create_payments_router
from payments.tests.fake_domain import FakePaymentDomainPort
from payments.webhooks import extract_client_ip, verify_webhook_signature

STUDENT_1 = AuthenticatedActor(
    user_id="usr_student_01",
    email="ada.okafor@student.oauife.edu.ng",
    full_name="Ada Okafor",
    role="STUDENT",
    matric_no="CSC/2023/045",
)
STUDENT_2 = AuthenticatedActor(
    user_id="usr_student_02",
    email="tunde.bello@student.oauife.edu.ng",
    full_name="Tunde Bello",
    role="STUDENT",
    matric_no="EEE/2022/109",
)


def _build_app(
    *, webhook_secret: str | None = None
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
        if token == "student1":
            return STUDENT_1
        if token == "student2":
            return STUDENT_2
        raise HTTPException(
            status_code=401,
            detail={"code": "UNAUTHORIZED", "message": "Invalid token."},
        )

    app = FastAPI()
    app.include_router(
        create_payments_router(
            novac,
            domain,
            auth_dep,
            webhook_allowed_ip="18.233.137.110",
            webhook_secret=webhook_secret or "",
        )
    )
    return app, novac, domain


def _make_scope_request(*, xff: str | None = None, client_host: str = "127.0.0.1") -> Request:
    headers = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("latin-1")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/payments/webhooks/novac",
        "headers": headers,
        "client": (client_host, 12345),
    }
    return Request(scope)


def test_extract_client_ip_uses_rightmost_proxy_ip() -> None:
    req1 = _make_scope_request(xff="1.2.3.4, 18.233.137.110")
    assert extract_client_ip(req1) == "18.233.137.110"

    # Spoofed left-most header must NOT fool right-most extraction
    req2 = _make_scope_request(xff="18.233.137.110, 9.9.9.9")
    assert extract_client_ip(req2) == "9.9.9.9"

    req3 = _make_scope_request(xff="::ffff:18.233.137.110")
    assert extract_client_ip(req3) == "18.233.137.110"

    req4 = _make_scope_request(client_host="::ffff:18.233.137.110")
    assert extract_client_ip(req4) == "18.233.137.110"


@pytest.mark.asyncio
async def test_banks_list_public_and_bank_verify_authenticated() -> None:
    app, _, _ = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # GET /banks is public
        banks_res = await client.get("/api/payments/banks")
        assert banks_res.status_code == 200
        banks_body = banks_res.json()
        assert banks_body["ok"] is True
        assert any(b["bank_code"] == "000014" for b in banks_body["data"])

        # POST /banks/verify requires auth
        unauth = await client.post(
            "/api/payments/banks/verify",
            json={"bank_code": "000014", "account_number": "0123456789"},
        )
        assert unauth.status_code == 401

        # Invalid 10-digit account number rejected
        invalid = await client.post(
            "/api/payments/banks/verify",
            headers={"Authorization": "Bearer student1"},
            json={"bank_code": "000014", "account_number": "123"},
        )
        assert invalid.status_code == 422

        # Authenticated valid verify succeeds
        ok = await client.post(
            "/api/payments/banks/verify",
            headers={"Authorization": "Bearer student1"},
            json={"bank_code": "000014", "account_number": "0123456789"},
        )
        assert ok.status_code == 200
        assert ok.headers["cache-control"] == "no-store"
        assert ok.json()["data"] == {
            "bank_code": "000014",
            "account_number": "0123456789",
            "verified_account_name": "ADEYEMI TOBI GRACE",
        }


@pytest.mark.asyncio
async def test_webhook_happy_path_verifies_server_side_and_credits_escrow() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student1"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init.json()["data"]["novac_reference"]
        order_id = init.json()["data"]["order_id"]

        hook = await client.post(
            "/api/payments/webhooks/novac",
            headers={"X-Forwarded-For": "18.233.137.110"},
            json={
                "notify": "transaction",
                "notifyType": "successful",
                "data": {"transactionReference": ref, "status": "successful", "amount": 12750},
            },
        )
        assert hook.status_code == 200
        assert hook.json() == {"received": True}
        assert domain.orders[order_id]["status"] == "PAID_IN_ESCROW"
        assert domain.orders[order_id]["pickup_code"].startswith("OAU-")
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1
        assert len(domain.ledger_events) == 1
        assert domain.ledger_events[0]["event_type"] == "CREDIT_ESCROW"


@pytest.mark.asyncio
@pytest.mark.parametrize("server_status", ["PENDING", "FAILED"])
async def test_spoofed_webhook_cannot_credit_when_server_verify_not_success(
    server_status: str,
) -> None:
    app, novac, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student1"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init.json()["data"]["novac_reference"]
        order_id = init.json()["data"]["order_id"]
        await novac.set_transaction_status(ref, server_status)  # type: ignore[arg-type]

        # Attacker sends spoofed "successful" webhook body from unknown IP
        hook = await client.post(
            "/api/payments/webhooks/novac",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={
                "notify": "transaction",
                "notifyType": "successful",
                "data": {"transactionReference": ref, "status": "successful", "amount": 12750},
            },
        )
        assert hook.status_code == 200
        assert hook.json() == {"received": True}
        assert domain.orders[order_id]["status"] == "PENDING_PAYMENT"
        assert domain.orders[order_id]["pickup_code"] is None
        assert domain.pools["pool_rice_01"]["paid_slots"] == 0
        assert domain.ledger_events == []


@pytest.mark.asyncio
async def test_concurrent_webhooks_and_redirect_verify_race_idempotent() -> None:
    app, _, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student1"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init.json()["data"]["novac_reference"]

        webhook_body = {
            "notify": "transaction",
            "notifyType": "successful",
            "data": {"transactionReference": ref, "status": "successful"},
        }
        calls = [
            client.post("/api/payments/webhooks/novac", json=webhook_body),
            client.post("/api/payments/webhooks/novac", json=webhook_body),
            client.post("/api/payments/webhooks/novac", json=webhook_body),
            client.get(
                f"/api/payments/verify/{ref}", headers={"Authorization": "Bearer student1"}
            ),
            client.get(
                f"/api/payments/verify/{ref}", headers={"Authorization": "Bearer student1"}
            ),
        ]
        results = await asyncio.gather(*calls)
        assert all(r.status_code == 200 for r in results)
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1
        assert len(domain.ledger_events) == 1


@pytest.mark.asyncio
async def test_webhook_tampered_amount_rejected_and_logged() -> None:
    app, novac, domain = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student1"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init.json()["data"]["novac_reference"]
        order_id = init.json()["data"]["order_id"]
        await novac.set_transaction_status(ref, "SUCCESS", amount_kobo=50_000)

        hook = await client.post(
            "/api/payments/webhooks/novac",
            json={
                "notify": "transaction",
                "notifyType": "successful",
                "data": {"transactionReference": ref, "status": "successful"},
            },
        )
        assert hook.status_code == 200
        assert hook.json() == {"received": True}
        assert domain.orders[order_id]["status"] == "PENDING_PAYMENT"
        assert domain.pools["pool_rice_01"]["paid_slots"] == 0
        assert len(domain.ledger_events) == 1
        assert domain.ledger_events[0]["event_type"] == "AMOUNT_MISMATCH"


@pytest.mark.asyncio
async def test_webhook_late_overbook_triggers_auto_refund() -> None:
    app, novac, domain = _build_app()
    domain.pools["pool_rice_01"]["max_slots"] = 1
    domain.pools["pool_rice_01"]["min_slots"] = 1

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init1 = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student1"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        order1_id = init1.json()["data"]["order_id"]
        ref1 = init1.json()["data"]["novac_reference"]
        domain.orders[order1_id]["hold_expires_at"] = datetime.now(timezone.utc) - timedelta(
            minutes=1
        )

        init2 = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student2"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref2 = init2.json()["data"]["novac_reference"]
        await client.get(
            f"/api/payments/verify/{ref2}", headers={"Authorization": "Bearer student2"}
        )
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1

        hook = await client.post(
            "/api/payments/webhooks/novac",
            json={
                "notify": "transaction",
                "notifyType": "successful",
                "data": {"transactionReference": ref1, "status": "successful"},
            },
        )
        assert hook.status_code == 200
        assert hook.json() == {"received": True}
        assert domain.orders[order1_id]["status"] == "REFUNDED"
        assert domain.pools["pool_rice_01"]["paid_slots"] == 1
        assert len(novac.refunds) == 1


@pytest.mark.asyncio
async def test_payout_webhook_acknowledged_without_checkout_verify() -> None:
    app, _, _ = _build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        hook = await client.post(
            "/api/payments/webhooks/novac",
            json={
                "notify": "payout",
                "notifyType": "successful",
                "data": {"reference": "PO-pool_rice_01", "status": "successful"},
            },
        )
        assert hook.status_code == 200
        assert hook.json() == {"received": True}


@pytest.mark.asyncio
async def test_optional_hmac_signature_mode_rejects_invalid_and_accepts_valid() -> None:
    secret = "whsec_test_secret_123456"
    app, _, domain = _build_app(webhook_secret=secret)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        init = await client.post(
            "/api/payments/initiate",
            headers={"Authorization": "Bearer student1"},
            json={"supply_pool_id": "pool_rice_01", "quantity": 1},
        )
        ref = init.json()["data"]["novac_reference"]
        order_id = init.json()["data"]["order_id"]

        raw_bytes = json.dumps(
            {
                "notify": "transaction",
                "notifyType": "successful",
                "data": {"transactionReference": ref},
            }
        ).encode("utf-8")

        # Unsigned rejected
        unsigned = await client.post(
            "/api/payments/webhooks/novac",
            content=raw_bytes,
            headers={"Content-Type": "application/json"},
        )
        assert unsigned.status_code == 401
        assert unsigned.json()["error"]["code"] == "INVALID_SIGNATURE"

        # Invalid signature rejected
        bad_sig = await client.post(
            "/api/payments/webhooks/novac",
            content=raw_bytes,
            headers={"Content-Type": "application/json", "X-Novac-Signature": "deadbeef"},
        )
        assert bad_sig.status_code == 401
        assert domain.orders[order_id]["status"] == "PENDING_PAYMENT"

        # Valid HMAC-SHA256 over exact raw bytes accepted
        digest = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
        assert verify_webhook_signature(raw_bytes, f"sha256={digest}", secret)
        valid = await client.post(
            "/api/payments/webhooks/novac",
            content=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Novac-Signature": f"sha256={digest}",
            },
        )
        assert valid.status_code == 200
        assert valid.json() == {"received": True}
        assert domain.orders[order_id]["status"] == "PAID_IN_ESCROW"
