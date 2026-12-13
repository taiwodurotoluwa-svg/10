"""Phase 1 (G1) unit tests for `NovacClient`, `MockNovacClient`, and security helpers."""

from __future__ import annotations

import ast
import json
import pathlib
from decimal import Decimal

import httpx
import pytest

from payments.contracts import (
    CheckoutInitData,
    NovacGatewayPort,
    PayoutInstruction,
    RefundInstruction,
)
from payments.exceptions import NovacApiError, sanitize_log_value, sanitize_provider_payload
from payments.mock_novac import MockNovacClient
from payments.novac_client import NovacClient, kobo_to_novac_amount, novac_amount_to_kobo

TEST_PUBLIC_KEY = "nc_testpk_dummy_public_key_1234567890"
TEST_SECRET_KEY = "nc_testsk_dummy_secret_key_1234567890"
LIVE_PUBLIC_KEY = "nc_livepk_dummy_public_key_1234567890"
LIVE_SECRET_KEY = "nc_livesk_dummy_secret_key_1234567890"


def _make_checkout_data(**overrides: object) -> CheckoutInitData:
    defaults: dict[str, object] = {
        "order_id": "ord_01",
        "novac_reference": "OAU-RICE-9A1B2C3D4E5F",
        "principal_kobo": 1_250_000,
        "fee_kobo": 25_000,
        "total_paid_kobo": 1_275_000,
        "currency": "NGN",
        "customer_email": "ada.okafor@student.oauife.edu.ng",
        "customer_first_name": "Ada",
        "customer_last_name": "Okafor",
        "pool_title": "50kg Mama Gold Rice Split",
        "redirect_url": "https://app.example.com/payment/callback",
    }
    defaults.update(overrides)
    return CheckoutInitData(**defaults)  # type: ignore[arg-type]


def _make_payout_instruction(**overrides: object) -> PayoutInstruction:
    defaults: dict[str, object] = {
        "supply_pool_id": "pool_rice_01",
        "payout_reference": "PO-pool_rice_01",
        "amount_kobo": 1_250_000,
        "currency": "NGN",
        "bank_code": "000014",
        "bank_name": "ACCESS BANK",
        "account_number": "0123456789",
        "account_name": "ADEYEMI TOBI GRACE",
        "narration": "OAU Bulk Buy Pool Settlement",
    }
    defaults.update(overrides)
    return PayoutInstruction(**defaults)  # type: ignore[arg-type]


def _make_refund_instruction(**overrides: object) -> RefundInstruction:
    defaults: dict[str, object] = {
        "supply_pool_id": "pool_rice_01",
        "order_id": "ord_01",
        "refund_reference": "RF-ord_01_0001",
        "novac_reference": "OAU-RICE-9A1B2C3D4E5F",
        "novac_transaction_id": "2107931",
        "amount_kobo": 1_275_000,
        "reason": "Pool expired before minimum slots filled",
        "target_pool_status": "EXPIRED_REFUNDED",
    }
    defaults.update(overrides)
    return RefundInstruction(**defaults)  # type: ignore[arg-type]


# --- 1. Architecture Boundary & Secret Hygiene Tests ---


def test_zero_sqlalchemy_or_backend_imports_in_payments_package() -> None:
    payments_dir = pathlib.Path(__file__).resolve().parents[1]
    for py_file in payments_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(("sqlalchemy", "backend")), py_file
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("sqlalchemy", "backend")), py_file


def test_secret_and_card_redaction_and_safe_repr() -> None:
    client = NovacClient(public_key=TEST_PUBLIC_KEY, secret_key=TEST_SECRET_KEY)
    assert TEST_PUBLIC_KEY not in repr(client)
    assert TEST_SECRET_KEY not in repr(client)

    raw = {
        "status": True,
        "data": {
            "publicKey": TEST_PUBLIC_KEY,
            "authorizationCode": "AUTH_123",
            "card": {
                "first6Digits": "555555",
                "last4Digits": "4444",
                "cvv": "123",
                "token": "tok_secret_123",
            },
            "note": f"Bearer {TEST_SECRET_KEY}",
        },
    }
    sanitized = sanitize_provider_payload(raw)
    assert sanitized["data"]["publicKey"] == "[REDACTED]"
    assert sanitized["data"]["authorizationCode"] == "[REDACTED]"
    assert sanitized["data"]["card"]["cvv"] == "[REDACTED]"
    assert sanitized["data"]["card"]["token"] == "[REDACTED]"
    assert sanitized["data"]["card"]["first6Digits"] == "[REDACTED]"
    assert TEST_SECRET_KEY not in json.dumps(sanitized)
    assert raw["data"]["publicKey"] == TEST_PUBLIC_KEY  # did not mutate original

    log_safe = sanitize_log_value(f"bad\r\nheader {TEST_SECRET_KEY}")
    assert "\r" not in log_safe and "\n" not in log_safe
    assert TEST_SECRET_KEY not in log_safe


# --- 2. Integer Kobo <-> Novac Amount Conversion Tests ---


def test_kobo_to_novac_amount_exact_conversions() -> None:
    assert kobo_to_novac_amount(1_250_000, "naira") == 12500
    assert kobo_to_novac_amount(1_275_050, "naira") == Decimal("12750.50")
    assert kobo_to_novac_amount(1_250_000, "kobo") == 1_250_000

    for bad in (0, -100, 12.5, True, "100"):
        with pytest.raises(ValueError):
            kobo_to_novac_amount(bad, "naira")  # type: ignore[arg-type]


def test_novac_amount_to_kobo_handles_comma_strings_and_rejects_bad_values() -> None:
    assert novac_amount_to_kobo(12500, "naira") == 1_250_000
    assert novac_amount_to_kobo("1,000.00", "naira") == 100_000
    assert novac_amount_to_kobo("187.50", "naira") == 18_750
    assert novac_amount_to_kobo(100_000, "kobo") == 100_000

    for bad in (None, True, "", "-10", "NaN", "Infinity", "abc"):
        with pytest.raises(NovacApiError):
            novac_amount_to_kobo(bad, "naira")  # type: ignore[arg-type]


# --- 3. SSRF & Redirect Security Guards ---


def test_client_rejects_insecure_base_url_or_unallowlisted_host() -> None:
    with pytest.raises(ValueError):
        NovacClient(
            public_key=TEST_PUBLIC_KEY,
            secret_key=TEST_SECRET_KEY,
            base_url="http://api.novacpayment.com",
        )
    with pytest.raises(ValueError):
        NovacClient(
            public_key=TEST_PUBLIC_KEY,
            secret_key=TEST_SECRET_KEY,
            base_url="https://evil.example.com",
        )


@pytest.mark.asyncio
async def test_initiate_rejects_query_in_redirect_url() -> None:
    client = NovacClient(public_key=TEST_PUBLIC_KEY, secret_key=TEST_SECRET_KEY)
    try:
        with pytest.raises(ValueError):
            await client.initiate_checkout(
                _make_checkout_data(redirect_url="https://app.example.com/cb?foo=bar")
            )
    finally:
        await client.aclose()


# --- 4. All 6 Novac HTTP Flows via httpx.MockTransport ---


@pytest.mark.asyncio
async def test_initiate_checkout_uses_public_key_and_exact_decimal_amount() -> None:
    captured: list[tuple[str, str, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((request.headers["Authorization"], str(request.url), request.content))
        return httpx.Response(
            200,
            json={
                "status": True,
                "message": "Transaction Initialized successfully",
                "data": {
                    "transactionReference": "OAU-RICE-9A1B2C3D4E5F",
                    "amount": 12750.5,
                    "statusCode": "01",
                    "publicKey": TEST_PUBLIC_KEY,
                    "paymentRedirectUrl": "https://checkout.novacpayment.com/pay/payments?reference=OAU-RICE-9A1B2C3D4E5F",
                },
            },
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(handler),
    ) as client:
        res = await client.initiate_checkout(_make_checkout_data(total_paid_kobo=1_275_050))

    assert len(captured) == 1
    auth, url, body = captured[0]
    assert auth == f"Bearer {TEST_PUBLIC_KEY}"
    assert url.endswith("/api/v1/initiate")
    assert b'"amount":12750.50' in body
    assert res.payment_redirect_url.startswith("https://checkout.novacpayment.com/")
    assert res.public_key is None
    assert res.raw_payload["data"]["publicKey"] == "[REDACTED]"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("raw_status", "expected"),
    [
        ("successful", "SUCCESS"),
        ("pending", "PENDING"),
        ("verification_pending", "PENDING"),
        ("failed", "FAILED"),
        ("abandoned", "FAILED"),
        ("reversed", "FAILED"),
    ],
)
async def test_verify_transaction_status_mapping_and_secret_key(
    raw_status: str, expected: str
) -> None:
    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers["Authorization"])
        return httpx.Response(
            200,
            json={
                "status": True,
                "message": "Transaction details retrieved successfully",
                "data": {
                    "status": raw_status,
                    "id": 2107931,
                    "transactionReference": "OAU-RICE-9A1B2C3D4E5F",
                    "amount": 12750,
                    "currency": "NGN",
                    "card": {"token": "tok_should_be_redacted"},
                },
            },
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(handler),
    ) as client:
        res = await client.verify_transaction("OAU-RICE-9A1B2C3D4E5F")

    assert seen_auth == [f"Bearer {TEST_SECRET_KEY}"]
    assert res.status == expected
    assert res.novac_transaction_id == "2107931"
    assert res.amount_kobo == 1_275_000
    assert res.raw_payload["data"]["card"]["token"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_verify_transaction_rejects_unknown_status_reference_mismatch_and_404() -> None:
    def unknown_status_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "status": "mystery_state",
                    "id": 123,
                    "transactionReference": "OAU-RICE-9A1B2C3D4E5F",
                    "amount": 1000,
                },
            },
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(unknown_status_handler),
    ) as client:
        with pytest.raises(NovacApiError):
            await client.verify_transaction("OAU-RICE-9A1B2C3D4E5F")

    def mismatch_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "status": "successful",
                    "id": 123,
                    "transactionReference": "OTHER-REF-1234567890",
                    "amount": 1000,
                },
            },
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(mismatch_handler),
    ) as client:
        with pytest.raises(NovacApiError):
            await client.verify_transaction("OAU-RICE-9A1B2C3D4E5F")

    def not_found_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"status": False, "message": "Invalid reference, transaction not found."},
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(not_found_handler),
    ) as client:
        with pytest.raises(NovacApiError) as exc_info:
            await client.verify_transaction("OAU-RICE-9A1B2C3D4E5F")
        assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_list_banks_uses_success_envelope_and_caches_24h() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.headers["Authorization"] == f"Bearer {TEST_SECRET_KEY}"
        return httpx.Response(
            200,
            json={
                "success": True,
                "message": "Bank list retrieved",
                "currency": "NGN",
                "data": [
                    {"bank_name": "ACCESS BANK", "bank_code": "000014"},
                    {"bank_name": "GTBank Plc", "bank_code": "000013"},
                ],
            },
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(handler),
    ) as client:
        first = await client.list_banks("NG")
        second = await client.list_banks("ng")
        with pytest.raises(ValueError):
            await client.list_banks("US")

    assert calls == 1
    assert len(first) == 2 and first == second
    assert first[0].bank_code == "000014"


@pytest.mark.asyncio
async def test_verify_bank_account_happy_and_failure() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {TEST_SECRET_KEY}"
        payload = json.loads(request.content)
        assert payload == {
            "bank_code": "000014",
            "account_number": "0123456789",
            "currency": "NGN",
        }
        return httpx.Response(
            200,
            json={"success": True, "message": "Account name retrieved", "data": "okey Joy Chidimma"},
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(ok_handler),
    ) as client:
        acct = await client.verify_bank_account("000014", "0123456789", "NGN")
        assert acct.verified_account_name == "okey Joy Chidimma"
        with pytest.raises(ValueError):
            await client.verify_bank_account("000014", "123", "NGN")


@pytest.mark.asyncio
async def test_transfer_sandbox_limit_behavior_test_vs_live_key() -> None:
    def cap_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"success": False, "message": "Test amount must not be greater than NGN 200."},
        )

    # Flag OFF -> definite failure
    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        simulate_settlement_on_sandbox_limit=False,
        transport=httpx.MockTransport(cap_handler),
    ) as client:
        res = await client.initiate_transfer(_make_payout_instruction())
        assert res.success is False
        assert res.simulated_sandbox_fallback is False

    # Flag ON + Test Key -> honest fallback after real HTTP call
    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        simulate_settlement_on_sandbox_limit=True,
        transport=httpx.MockTransport(cap_handler),
    ) as client:
        res = await client.initiate_transfer(_make_payout_instruction())
        assert res.success is True
        assert res.simulated_sandbox_fallback is True

    # Flag ON + Live Key -> NEVER simulate in production!
    async with NovacClient(
        public_key=LIVE_PUBLIC_KEY,
        secret_key=LIVE_SECRET_KEY,
        simulate_settlement_on_sandbox_limit=True,
        transport=httpx.MockTransport(cap_handler),
    ) as client:
        res = await client.initiate_transfer(_make_payout_instruction())
        assert res.success is False
        assert res.simulated_sandbox_fallback is False


@pytest.mark.asyncio
async def test_initiate_refund_parses_real_novac_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {TEST_SECRET_KEY}"
        body = json.loads(request.content)
        assert body["reference"] == "OAU-RICE-9A1B2C3D4E5F"
        return httpx.Response(
            200,
            json={
                "Status": True,
                "Message": "Refund submitted and in progress ",
                "Data": {
                    "id": "23855",
                    "refundReference": "NR1733K0PNA1LTQ3INJR",
                    "amount": "1,000.00",
                    "currency": "NGN",
                    "status": "pending",
                },
            },
        )

    async with NovacClient(
        public_key=TEST_PUBLIC_KEY,
        secret_key=TEST_SECRET_KEY,
        transport=httpx.MockTransport(handler),
    ) as client:
        res = await client.initiate_refund(_make_refund_instruction())

    assert res.success is True
    assert res.refund_reference == "NR1733K0PNA1LTQ3INJR"
    assert res.provider_status == "pending"
    assert res.target_pool_status == "EXPIRED_REFUNDED"


@pytest.mark.asyncio
async def test_mock_novac_client_protocol_and_simulators() -> None:
    mock = MockNovacClient()
    assert isinstance(mock, NovacGatewayPort)
    assert isinstance(
        NovacClient(public_key=TEST_PUBLIC_KEY, secret_key=TEST_SECRET_KEY),
        NovacGatewayPort,
    )

    checkout = _make_checkout_data()
    init_res = await mock.initiate_checkout(checkout)
    assert init_res.novac_reference == checkout.novac_reference

    await mock.set_transaction_status(checkout.novac_reference, "FAILED", amount_kobo=500)
    verify_res = await mock.verify_transaction(checkout.novac_reference)
    assert verify_res.status == "FAILED"
    assert verify_res.amount_kobo == 500

    mock.fail_next_initiate = True
    with pytest.raises(NovacApiError):
        await mock.initiate_checkout(_make_checkout_data(novac_reference="OAU-RICE-NEWREF123456"))

    mock.fail_next_transfer = True
    t_fail = await mock.initiate_transfer(_make_payout_instruction())
    assert t_fail.success is False
    t_ok = await mock.initiate_transfer(_make_payout_instruction())
    assert t_ok.success is True

    mock.fail_refund_orders.add("ord_01")
    r_fail = await mock.initiate_refund(_make_refund_instruction())
    assert r_fail.success is False
