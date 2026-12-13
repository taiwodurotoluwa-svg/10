"""Novac Payment API integration package (Part 3 — Goodness).

Zero SQLAlchemy or backend imports allowed in this package.
Communicate with the backend domain strictly through `payments.contracts.PaymentDomainPort`.
"""

from payments.exceptions import (
    NovacApiError,
    PaymentError,
    sanitize_log_value,
    sanitize_provider_payload,
)
from payments.mock_novac import MockNovacClient
from payments.novac_client import NovacClient, kobo_to_novac_amount, novac_amount_to_kobo
from payments.rate_limit import SlidingWindowRateLimiter
from payments.router import create_payments_router
from payments.webhooks import (
    extract_client_ip,
    process_novac_webhook,
    verify_webhook_signature,
)

__all__ = [
    "MockNovacClient",
    "NovacApiError",
    "NovacClient",
    "PaymentError",
    "SlidingWindowRateLimiter",
    "create_payments_router",
    "extract_client_ip",
    "kobo_to_novac_amount",
    "novac_amount_to_kobo",
    "process_novac_webhook",
    "sanitize_log_value",
    "sanitize_provider_payload",
    "verify_webhook_signature",
]
