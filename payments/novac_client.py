"""Hardened async Novac Payment API client (`NovacGatewayPort` implementation).

Zero SQLAlchemy or `backend/` imports allowed here.
All money fields use integer kobo internally and convert to/from Novac's currency unit
strictly via `Decimal` at this HTTP boundary.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal
from urllib.parse import quote, urlparse

import httpx

from payments.contracts import (
    BankInfo,
    CheckoutInitData,
    CheckoutInitResult,
    PayoutInstruction,
    RefundInstruction,
    RefundResult,
    TransferResult,
    VerifiedBankAccount,
    VerifiedPaymentResult,
)
from payments.exceptions import NovacApiError, sanitize_log_value, sanitize_provider_payload

_ALLOWED_COUNTRIES = frozenset({"NG", "GH", "KE"})
_ALLOWED_CURRENCIES = frozenset({"NGN", "GHS", "KES"})
_ACCOUNT_NUMBER_RE = re.compile(r"^\d{10}$")
_PLACEHOLDER_MARKERS = ("replace_me", "your_", "placeholder", "<")

_SANDBOX_LIMIT_MARKERS = (
    "test amount must not be greater than",
    "kyc",
    "whitelist",
)


def kobo_to_novac_amount(
    amount_kobo: int, unit: Literal["naira", "kobo"] = "naira"
) -> int | Decimal:
    """Convert integer kobo to Novac's wire amount (`int` or exact 2-dp `Decimal`)."""
    if isinstance(amount_kobo, bool) or not isinstance(amount_kobo, int):
        raise ValueError("amount_kobo must be an integer.")
    if amount_kobo <= 0:
        raise ValueError("amount_kobo must be greater than zero.")
    if unit == "kobo":
        return amount_kobo
    if unit != "naira":
        raise ValueError(f"Unsupported Novac amount unit: {unit!r}")

    major = Decimal(amount_kobo) / Decimal(100)
    if major == major.to_integral_value():
        return int(major)
    return major.quantize(Decimal("0.01"))


def novac_amount_to_kobo(
    raw_amount: int | str | Decimal | float,
    unit: Literal["naira", "kobo"] = "naira",
) -> int:
    """Convert a Novac wire amount (including comma-formatted strings like '1,000.00') to integer kobo."""
    if raw_amount is None or isinstance(raw_amount, bool):
        raise NovacApiError("Payment provider returned a missing or invalid amount.")

    cleaned = str(raw_amount).replace(",", "").strip()
    if not cleaned:
        raise NovacApiError("Payment provider returned an empty amount.")

    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise NovacApiError("Payment provider returned a non-numeric amount.") from exc

    if not dec.is_finite() or dec < 0:
        raise NovacApiError("Payment provider returned an out-of-range amount.")

    if unit == "kobo":
        if dec != dec.to_integral_value():
            raise NovacApiError("Kobo amount from provider cannot have fractional kobo.")
        return int(dec)
    if unit != "naira":
        raise ValueError(f"Unsupported Novac amount unit: {unit!r}")

    return int((dec * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _json_dumps_exact(payload: dict[str, Any]) -> bytes:
    """Serialize JSON keeping `Decimal` values exact without binary float conversion."""

    def _encode(value: Any) -> str:
        if isinstance(value, Decimal):
            if not value.is_finite():
                raise ValueError("Non-finite Decimal cannot be serialized.")
            return format(value, "f")
        if isinstance(value, dict):
            items = [f"{json.dumps(str(k))}:{_encode(v)}" for k, v in value.items()]
            return "{" + ",".join(items) + "}"
        if isinstance(value, list):
            return "[" + ",".join(_encode(v) for v in value) + "]"
        return json.dumps(value)

    return _encode(payload).encode("utf-8")


def _get_ci(mapping: dict[str, Any], key: str, default: Any = None) -> Any:
    """Case-insensitive dictionary lookup to handle Novac's mixed camel/Pascal envelopes."""
    if key in mapping:
        return mapping[key]
    target = key.lower()
    for k, v in mapping.items():
        if str(k).lower() == target:
            return v
    return default


def _envelope_ok(body: dict[str, Any]) -> bool:
    """Novac uses `status` for checkout/verify/refund and `success` for banks/transfers."""
    status_val = _get_ci(body, "status")
    if isinstance(status_val, bool):
        return status_val
    success_val = _get_ci(body, "success")
    if isinstance(success_val, bool):
        return success_val
    return False


def _validate_base_url(base_url: str, allowed_hosts: tuple[str, ...]) -> str:
    parsed = urlparse(base_url.strip())
    if parsed.scheme.lower() != "https":
        raise ValueError("NOVAC_BASE_URL must use HTTPS.")
    hostname = (parsed.hostname or "").lower()
    if not hostname or hostname not in {h.lower() for h in allowed_hosts}:
        raise ValueError(f"NOVAC_BASE_URL host {hostname!r} is not in allowed_hosts.")
    return base_url.rstrip("/")


def _validate_redirect_url(url: str) -> str:
    cleaned = url.strip()
    if "?" in cleaned or "#" in cleaned:
        raise ValueError("redirect_url must be a clean URL without query parameters or fragments.")
    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https" and host:
        return cleaned
    if scheme == "http" and host in {"localhost", "127.0.0.1"}:
        return cleaned
    raise ValueError("redirect_url must use HTTPS (or http://localhost for local dev).")


def _validate_key(key: str, name: str) -> str:
    cleaned = (key or "").strip()
    if not cleaned or any(marker in cleaned.lower() for marker in _PLACEHOLDER_MARKERS):
        raise ValueError(f"{name} is missing or still set to a placeholder value.")
    return cleaned


def _is_sandbox_limit_rejection(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in _SANDBOX_LIMIT_MARKERS)


class NovacClient:
    """Async HTTP client implementing `NovacGatewayPort` against Novac's REST API."""

    def __init__(
        self,
        *,
        public_key: str,
        secret_key: str,
        base_url: str = "https://api.novacpayment.com",
        amount_unit: Literal["naira", "kobo"] = "naira",
        simulate_settlement_on_sandbox_limit: bool = False,
        allowed_hosts: tuple[str, ...] = ("api.novacpayment.com",),
        timeout_seconds: float = 15.0,
        bank_cache_ttl_seconds: int = 86400,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._public_key = _validate_key(public_key, "NOVAC_PUBLIC_KEY")
        self._secret_key = _validate_key(secret_key, "NOVAC_SECRET_KEY")
        self._base_url = _validate_base_url(base_url, allowed_hosts)
        if amount_unit not in ("naira", "kobo"):
            raise ValueError("NOVAC_AMOUNT_UNIT must be 'naira' or 'kobo'.")
        self._amount_unit: Literal["naira", "kobo"] = amount_unit
        self._is_test_mode = self._secret_key.startswith("nc_testsk_")
        self._simulate_settlement_on_sandbox_limit = bool(
            simulate_settlement_on_sandbox_limit and self._is_test_mode
        )
        self._bank_cache_ttl_seconds = max(0, int(bank_cache_ttl_seconds))
        self._bank_cache: dict[str, tuple[float, list[BankInfo]]] = {}
        self._bank_cache_lock = asyncio.Lock()

        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
            follow_redirects=False,
            verify=True,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            transport=transport,
        )

    def __repr__(self) -> str:
        mode = "test" if self._is_test_mode else "live"
        return f"NovacClient(base_url={self._base_url!r}, mode={mode!r}, unit={self._amount_unit!r})"

    @classmethod
    def from_env(
        cls, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> "NovacClient":
        """Construct a `NovacClient` from environment variables only."""
        unit_raw = os.environ.get("NOVAC_AMOUNT_UNIT", "naira").strip().lower()
        if unit_raw not in ("naira", "kobo"):
            raise ValueError("NOVAC_AMOUNT_UNIT must be 'naira' or 'kobo'.")
        sim_flag = (
            os.environ.get("NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT", "false")
            .strip()
            .lower()
            in {"1", "true", "yes"}
        )
        return cls(
            public_key=os.environ.get("NOVAC_PUBLIC_KEY", ""),
            secret_key=os.environ.get("NOVAC_SECRET_KEY", ""),
            base_url=os.environ.get("NOVAC_BASE_URL", "https://api.novacpayment.com"),
            amount_unit=unit_raw,  # type: ignore[arg-type]
            simulate_settlement_on_sandbox_limit=sim_flag,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "NovacClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        use_public_key: bool = False,
        json_body: dict[str, Any] | None = None,
        allow_4xx_response: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        api_key = self._public_key if use_public_key else self._secret_key
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "Project10-Payments/1.0",
        }
        content: bytes | None = None
        if json_body is not None:
            headers["Content-Type"] = "application/json"
            content = _json_dumps_exact(json_body)

        try:
            response = await self._client.request(
                method=method,
                url=path,
                headers=headers,
                content=content,
            )
        except httpx.TimeoutException as exc:
            raise NovacApiError("Payment provider request timed out.") from exc
        except httpx.RequestError as exc:
            raise NovacApiError("Unable to reach payment provider.") from exc

        try:
            body = response.json()
        except ValueError as exc:
            raise NovacApiError("Payment provider returned an invalid response.") from exc

        if not isinstance(body, dict):
            raise NovacApiError("Payment provider returned an unexpected payload structure.")

        if response.status_code >= 500:
            raise NovacApiError("Payment provider is temporarily unavailable.")

        if response.status_code >= 400 and not allow_4xx_response:
            msg = sanitize_log_value(_get_ci(body, "message") or "Provider rejected request.")
            status_out = 404 if response.status_code == 404 else 502
            raise NovacApiError(msg, status_code=status_out)

        return response.status_code, body

    async def initiate_checkout(self, data: CheckoutInitData) -> CheckoutInitResult:
        """POST /api/v1/initiate using `NOVAC_PUBLIC_KEY` (verified OpenAPI + live probe)."""
        if not (16 <= len(data.novac_reference) <= 50):
            raise ValueError("novac_reference length must be between 16 and 50 characters.")
        redirect_url = _validate_redirect_url(data.redirect_url)
        currency = data.currency.upper()
        if currency not in _ALLOWED_CURRENCIES:
            raise ValueError(f"Unsupported currency: {data.currency!r}")

        payload: dict[str, Any] = {
            "transactionReference": data.novac_reference,
            "amount": kobo_to_novac_amount(data.total_paid_kobo, self._amount_unit),
            "currency": currency,
            "metaData": json.dumps({"order_id": data.order_id}),
            "redirectUrl": redirect_url,
            "allowedPaymentOptions": "CARD,PWBT,USSD",
            "checkoutCustomerData": {
                "email": data.customer_email,
                "firstName": data.customer_first_name,
                "lastName": data.customer_last_name,
                "phoneNumber": "",
            },
            "checkoutCustomizationData": {
                "logoUrl": "",
                "paymentDescription": data.pool_title[:255],
                "checkoutModalTitle": data.pool_title[:100],
            },
        }

        _, body = await self._request_json(
            "POST", "/api/v1/initiate", use_public_key=True, json_body=payload
        )
        if not _envelope_ok(body):
            msg = sanitize_log_value(_get_ci(body, "message") or "Checkout initialization failed.")
            raise NovacApiError(msg)

        resp_data = _get_ci(body, "data")
        if not isinstance(resp_data, dict):
            raise NovacApiError("Checkout initialization missing data payload.")

        redirect_target = str(resp_data.get("paymentRedirectUrl") or "").strip()
        parsed_target = urlparse(redirect_target)
        if parsed_target.scheme.lower() != "https" or not parsed_target.hostname:
            raise NovacApiError("Payment provider returned an invalid checkout redirect URL.")

        returned_ref = str(resp_data.get("transactionReference") or "").strip()
        if returned_ref and returned_ref != data.novac_reference:
            raise NovacApiError("Payment provider reference mismatch during checkout initiation.")

        return CheckoutInitResult(
            novac_reference=data.novac_reference,
            payment_redirect_url=redirect_target,
            public_key=None,
            raw_payload=sanitize_provider_payload(body),
        )

    async def verify_transaction(self, novac_reference: str) -> VerifiedPaymentResult:
        """GET /api/v1/checkout/{transactionRef}/verify using `NOVAC_SECRET_KEY`."""
        ref = (novac_reference or "").strip()
        if not ref:
            raise ValueError("novac_reference must not be empty.")

        encoded_ref = quote(ref, safe="")
        _, body = await self._request_json(
            "GET", f"/api/v1/checkout/{encoded_ref}/verify", use_public_key=False
        )
        if not _envelope_ok(body):
            msg = sanitize_log_value(_get_ci(body, "message") or "Transaction verification failed.")
            raise NovacApiError(msg)

        resp_data = _get_ci(body, "data")
        if not isinstance(resp_data, dict):
            raise NovacApiError("Verification response missing data payload.")

        returned_ref = str(resp_data.get("transactionReference") or "").strip()
        if returned_ref != ref:
            raise NovacApiError("Verified transaction reference mismatch.")

        raw_status = str(resp_data.get("status") or "").strip().lower()
        if raw_status == "successful":
            mapped_status: Literal["SUCCESS", "FAILED", "PENDING"] = "SUCCESS"
        elif raw_status in ("pending", "verification_pending"):
            mapped_status = "PENDING"
        elif raw_status in ("failed", "abandoned", "reversed"):
            mapped_status = "FAILED"
        else:
            raise NovacApiError("Unrecognized transaction status from payment provider.")

        txn_id = resp_data.get("id")
        if txn_id is None or str(txn_id).strip() == "":
            raise NovacApiError("Verification response missing provider transaction id.")

        amount_kobo = novac_amount_to_kobo(resp_data.get("amount"), self._amount_unit)

        return VerifiedPaymentResult(
            novac_reference=ref,
            novac_transaction_id=str(txn_id),
            status=mapped_status,
            amount_kobo=amount_kobo,
            raw_payload=sanitize_provider_payload(body),
        )

    async def list_banks(self, country_code: str = "NG") -> list[BankInfo]:
        """GET /api/v1/banks/{countryCode} with 24h in-memory TTL cache."""
        code = country_code.strip().upper()
        if code not in _ALLOWED_COUNTRIES:
            raise ValueError(f"Unsupported bank list country code: {country_code!r}")

        async with self._bank_cache_lock:
            now = time.monotonic()
            cached = self._bank_cache.get(code)
            if cached is not None:
                cached_at, cached_banks = cached
                if now - cached_at < self._bank_cache_ttl_seconds:
                    return list(cached_banks)

            _, body = await self._request_json(
                "GET", f"/api/v1/banks/{code}", use_public_key=False
            )
            if not _envelope_ok(body):
                msg = sanitize_log_value(_get_ci(body, "message") or "Unable to fetch bank list.")
                raise NovacApiError(msg)

            raw_banks = _get_ci(body, "data")
            if not isinstance(raw_banks, list):
                raise NovacApiError("Bank list response missing bank array.")

            banks: list[BankInfo] = []
            for item in raw_banks:
                if not isinstance(item, dict):
                    continue
                bank_name = str(item.get("bank_name") or "").strip()
                bank_code = str(item.get("bank_code") or "").strip()
                if bank_name and bank_code:
                    banks.append(BankInfo(bank_name=bank_name, bank_code=bank_code))

            self._bank_cache[code] = (time.monotonic(), banks)
            return list(banks)

    async def verify_bank_account(
        self, bank_code: str, account_number: str, currency: str = "NGN"
    ) -> VerifiedBankAccount:
        """POST /api/v1/banks/account/verify using `NOVAC_SECRET_KEY`."""
        cleaned_bank_code = (bank_code or "").strip()
        if not cleaned_bank_code:
            raise ValueError("bank_code must not be empty.")
        if not _ACCOUNT_NUMBER_RE.fullmatch(account_number or ""):
            raise ValueError("account_number must be exactly 10 digits.")
        cleaned_currency = currency.strip().upper()
        if cleaned_currency not in _ALLOWED_CURRENCIES:
            raise ValueError(f"Unsupported currency: {currency!r}")

        _, body = await self._request_json(
            "POST",
            "/api/v1/banks/account/verify",
            use_public_key=False,
            json_body={
                "bank_code": cleaned_bank_code,
                "account_number": account_number,
                "currency": cleaned_currency,
            },
        )
        if not _envelope_ok(body):
            msg = sanitize_log_value(
                _get_ci(body, "message") or "Bank account verification failed."
            )
            raise NovacApiError(msg)

        account_name = _get_ci(body, "data")
        if not isinstance(account_name, str) or not account_name.strip():
            raise NovacApiError("Bank account name could not be resolved.")

        return VerifiedBankAccount(
            bank_code=cleaned_bank_code,
            account_number=account_number,
            verified_account_name=account_name.strip(),
        )

    async def initiate_transfer(self, instruction: PayoutInstruction) -> TransferResult:
        """POST /api/v1/transfers using `NOVAC_SECRET_KEY` (calls real Novac first)."""
        currency = instruction.currency.upper()
        if currency not in _ALLOWED_CURRENCIES:
            raise ValueError(f"Unsupported currency: {instruction.currency!r}")

        payload: dict[str, Any] = {
            "currency": currency,
            "amount": kobo_to_novac_amount(instruction.amount_kobo, self._amount_unit),
            "bankCode": instruction.bank_code,
            "bankName": instruction.bank_name,
            "accountNumber": instruction.account_number,
            "accountName": instruction.account_name,
            "narration": instruction.narration,
            "reference": instruction.payout_reference,
        }

        http_status, body = await self._request_json(
            "POST",
            "/api/v1/transfers",
            use_public_key=False,
            json_body=payload,
            allow_4xx_response=True,
        )
        safe_raw = sanitize_provider_payload(body)
        msg = sanitize_log_value(_get_ci(body, "message") or "")

        if http_status < 400 and _envelope_ok(body):
            resp_data = _get_ci(body, "data")
            provider_status = (
                str(resp_data.get("status") or "pending")
                if isinstance(resp_data, dict)
                else "pending"
            )
            return TransferResult(
                payout_reference=instruction.payout_reference,
                success=True,
                simulated_sandbox_fallback=False,
                provider_status=provider_status,
                message=msg or "Transfer submitted.",
                raw_payload=safe_raw,
            )

        if self._simulate_settlement_on_sandbox_limit and _is_sandbox_limit_rejection(msg):
            return TransferResult(
                payout_reference=instruction.payout_reference,
                success=True,
                simulated_sandbox_fallback=True,
                provider_status="sandbox_simulated",
                message=msg or "Simulated settlement due to Novac Sandbox limit.",
                raw_payload=safe_raw,
            )

        return TransferResult(
            payout_reference=instruction.payout_reference,
            success=False,
            simulated_sandbox_fallback=False,
            provider_status="failed",
            message=msg or "Transfer rejected by payment provider.",
            raw_payload=safe_raw,
        )

    async def initiate_refund(self, instruction: RefundInstruction) -> RefundResult:
        """POST /api/v1/refund using `NOVAC_SECRET_KEY` (checkout `novac_reference`)."""
        payload: dict[str, Any] = {
            "reference": instruction.novac_reference,
            "customer_note": instruction.reason[:250],
            "merchant_note": f"Order {instruction.order_id} ({instruction.refund_reference})",
        }

        http_status, body = await self._request_json(
            "POST",
            "/api/v1/refund",
            use_public_key=False,
            json_body=payload,
            allow_4xx_response=True,
        )
        safe_raw = sanitize_provider_payload(body)
        msg = sanitize_log_value(_get_ci(body, "message") or "")

        if http_status < 400 and _envelope_ok(body):
            resp_data = _get_ci(body, "data")
            if isinstance(resp_data, dict):
                provider_ref = str(
                    _get_ci(resp_data, "refundReference") or instruction.refund_reference
                )
                provider_status = str(_get_ci(resp_data, "status") or "pending")
            else:
                provider_ref = instruction.refund_reference
                provider_status = "pending"
            return RefundResult(
                supply_pool_id=instruction.supply_pool_id,
                order_id=instruction.order_id,
                refund_reference=provider_ref,
                success=True,
                simulated_sandbox_fallback=False,
                provider_status=provider_status,
                message=msg or "Refund submitted.",
                target_pool_status=instruction.target_pool_status,
                raw_payload=safe_raw,
            )

        if self._simulate_settlement_on_sandbox_limit and _is_sandbox_limit_rejection(msg):
            return RefundResult(
                supply_pool_id=instruction.supply_pool_id,
                order_id=instruction.order_id,
                refund_reference=instruction.refund_reference,
                success=True,
                simulated_sandbox_fallback=True,
                provider_status="sandbox_simulated",
                message=msg or "Simulated refund due to Novac Sandbox limit.",
                target_pool_status=instruction.target_pool_status,
                raw_payload=safe_raw,
            )

        return RefundResult(
            supply_pool_id=instruction.supply_pool_id,
            order_id=instruction.order_id,
            refund_reference=instruction.refund_reference,
            success=False,
            simulated_sandbox_fallback=False,
            provider_status="failed",
            message=msg or "Refund rejected by payment provider.",
            target_pool_status=instruction.target_pool_status,
            raw_payload=safe_raw,
        )
