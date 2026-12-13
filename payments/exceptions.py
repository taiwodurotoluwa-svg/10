"""Payment domain exceptions and payload/log sanitization helpers.

Enforces OWASP ASVS v5.0.0 controls:
- V14.2.6 / V16.2.5: Redact secrets, card data, and provider tokens before logging/storing.
- V16.4.1: Strip CR/LF and control characters to prevent log injection.
- V16.5.1: Return safe, non-leaky error messages to API consumers.
"""

from __future__ import annotations

import re
from typing import Any

_NOVAC_KEY_PATTERN = re.compile(r"nc_(?:test|live)(?:pk|sk)_[A-Za-z0-9_]+")
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x1f\x7f]")

_SENSITIVE_FIELD_NAMES = frozenset(
    {
        "publickey",
        "secretkey",
        "authorization",
        "authorizationcode",
        "token",
        "cvv",
        "cvc",
        "cardpin",
        "cardnumber",
        "pin",
        "pan",
        "encrypteddata",
        "first6digits",
        "last4digits",
    }
)


def sanitize_log_value(value: Any, *, max_length: int = 300) -> str:
    """Return a single-line, secret-redacted string safe for logs and error messages."""
    text = str(value) if value is not None else ""
    text = _CONTROL_CHARS_PATTERN.sub(" ", text)
    text = _NOVAC_KEY_PATTERN.sub("[REDACTED_NOVAC_KEY]", text)
    text = _BEARER_PATTERN.sub(r"\1[REDACTED]", text)
    text = " ".join(text.split())
    if len(text) > max_length:
        return text[: max_length - 3] + "..."
    return text


def sanitize_provider_payload(payload: Any) -> Any:
    """Return a deep-copied payload with secrets, card data, and tokens redacted."""
    if isinstance(payload, str):
        sanitized = _NOVAC_KEY_PATTERN.sub("[REDACTED_NOVAC_KEY]", payload)
        return _BEARER_PATTERN.sub(r"\1[REDACTED]", sanitized)
    if isinstance(payload, list):
        return [sanitize_provider_payload(item) for item in payload]
    if isinstance(payload, dict):
        cleaned: dict[str, Any] = {}
        for key, val in payload.items():
            key_str = str(key)
            if key_str.lower() in _SENSITIVE_FIELD_NAMES:
                cleaned[key_str] = "[REDACTED]"
            else:
                cleaned[key_str] = sanitize_provider_payload(val)
        return cleaned
    return payload


class PaymentError(Exception):
    """Base structured error raised by the payments package."""

    def __init__(
        self,
        message: str = "Payment processing error.",
        *,
        code: str = "PAYMENT_ERROR",
        status_code: int = 502,
    ) -> None:
        safe_message = sanitize_log_value(message) or "Payment processing error."
        super().__init__(safe_message)
        self.code = code
        self.message = safe_message
        self.status_code = status_code


class NovacApiError(PaymentError):
    """Raised when Novac returns an unexpected response, invalid status, or transport error."""

    def __init__(
        self,
        message: str = "Payment provider communication failed.",
        *,
        code: str = "NOVAC_API_ERROR",
        status_code: int = 502,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code)
