"""Pydantic v2 request/response schemas & shared formatting helpers (`schema_version: 1.0.1`)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrippedModel(BaseModel):
    """Automatically strips surrounding whitespace so blank strings fail min_length cleanly (422)."""

    model_config = ConfigDict(str_strip_whitespace=True)

CANONICAL_CATEGORIES: tuple[str, ...] = (
    "Foodstuffs & Groceries",
    "Academics & Lab Gear",
    "Hostel & Utilities",
    "Exam-Break Transport",
    "Essentials",
)

DEFAULT_CATEGORY_IMAGES: dict[str, str] = {
    "Foodstuffs & Groceries": "/images/rice-50kg.jpg",
    "Academics & Lab Gear": "/images/past-questions.jpg",
    "Hostel & Utilities": "https://images.unsplash.com/photo-1585771724684-38269d6639fd?auto=format&fit=crop&w=800&q=80",
    "Exam-Break Transport": "/images/charter-bus.jpg",
    "Essentials": "https://images.unsplash.com/photo-1556742049-0cfed4f6a45d?auto=format&fit=crop&w=800&q=80",
}

# NGN 100,000,000 cap in kobo prevents Postgres BIGINT overflow 500s (M10)
MAX_KOBO_AMOUNT = 10_000_000_000


def compute_fee_kobo(slot_price_kobo: int, quantity: int = 1) -> int:
    """Shared FE/BE exact integer fee formula (P2 #15 — zero floats): 2% of principal, min NGN 100."""
    principal = slot_price_kobo * quantity
    return max(10_000, (principal * 2) // 100)


def mask_external_ref(ref: str) -> str:
    """Mask full payment references in public pool ledgers to prevent F1 pickup-code theft."""
    cleaned = (ref or "").strip()
    if len(cleaned) <= 8:
        return "***" + cleaned[-3:] if len(cleaned) >= 3 else "***"
    parts = cleaned.split("-")
    if len(parts) >= 3:
        prefix = "-".join(parts[:2])
        suffix = cleaned[-4:]
        return f"{prefix}-***{suffix}"
    return f"{cleaned[:6]}***{cleaned[-4:]}"


def split_full_name(full_name: str) -> tuple[str, str]:
    """Safely split single- or multi-word names for Novac CheckoutCustomerData (F14)."""
    cleaned = " ".join((full_name or "").strip().split())
    if not cleaned:
        return "OAU", "Student"
    parts = cleaned.split(" ", 1)
    first = parts[0]
    last = parts[1] if len(parts) > 1 and parts[1].strip() else parts[0]
    return first, last


def normalize_ng_phone(phone: str) -> str:
    """Canonicalize Nigerian phone formats (+234/00234/234/803... -> 08031234567) (P2 #17)."""
    digits = re.sub(r"\D+", "", (phone or "").strip())
    if digits.startswith("00234") and len(digits) == 15:
        return "0" + digits[5:]
    if digits.startswith("2340") and len(digits) == 14:
        return "0" + digits[4:]
    if digits.startswith("234") and len(digits) == 13:
        return "0" + digits[3:]
    if len(digits) == 10 and digits[0] in {"7", "8", "9"}:
        return "0" + digits
    return digits


_NAME_NOISE_TOKENS = frozenset(
    {
        "mr",
        "mrs",
        "miss",
        "ms",
        "dr",
        "engr",
        "prof",
        "alh",
        "alhaji",
        "chief",
        "pastor",
        "ltd",
        "limited",
        "plc",
        "nig",
        "ent",
        "enterprises",
        "ventures",
        "global",
        "services",
    }
)


def compute_name_match(student_name: str, bank_account_name: str) -> dict[str, object]:
    """Order-insensitive token overlap between an account's name and its Novac NIBSS bank name."""
    s_tokens = {
        t
        for t in re.findall(r"[a-z]+", (student_name or "").lower())
        if len(t) >= 2 and t not in _NAME_NOISE_TOKENS
    }
    b_tokens = {
        t
        for t in re.findall(r"[a-z]+", (bank_account_name or "").lower())
        if len(t) >= 2 and t not in _NAME_NOISE_TOKENS
    }
    if not s_tokens or not b_tokens:
        return {"status": "MISMATCH", "score_pct": 0, "matched_tokens": 0, "total_tokens": len(s_tokens)}
    overlap = s_tokens & b_tokens
    denom = min(len(s_tokens), len(b_tokens))
    score_pct = round((len(overlap) / denom) * 100)
    if (score_pct >= 80 and len(overlap) >= 2) or (
        len(s_tokens) == 1 and len(b_tokens) == 1 and len(overlap) == 1
    ):
        status = "EXACT"
    elif len(overlap) >= 1:
        status = "PARTIAL"
    else:
        status = "MISMATCH"
    return {
        "status": status,
        "score_pct": score_pct,
        "matched_tokens": len(overlap),
        "total_tokens": denom,
    }


def iso_utc(dt: datetime | None) -> str | None:
    """Serialize both naive (SQLite) and aware (Postgres) UTC datetimes consistently with `Z` (m4)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


# --- Auth Requests ---


class StudentOtpRequest(StrippedModel):
    email: str = Field(..., min_length=5, max_length=255)
    matric_no: str = Field(..., min_length=6, max_length=32)
    full_name: str = Field(..., min_length=2, max_length=120)


class StudentOtpVerifyRequest(StrippedModel):
    email: str = Field(..., min_length=5, max_length=255)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class GoogleStudentAuthRequest(StrippedModel):
    credential: str = Field(..., min_length=20, max_length=4096)
    matric_no: str | None = Field(default=None, min_length=6, max_length=32)


class SandboxLoginRequest(StrippedModel):
    role: Literal["STUDENT", "SUPPLIER", "ADMIN"]


# --- Supply Pool Requests ---


class CreateSupplyPoolRequest(StrippedModel):
    title: str = Field(..., min_length=4, max_length=200)
    description: str = Field(..., min_length=10, max_length=2000)
    image_url: str = Field(default="", max_length=1000)
    pickup_location: str = Field(..., min_length=3, max_length=200)
    pickup_window: str = Field(..., min_length=3, max_length=200)
    solo_price_kobo: int = Field(..., ge=10_100, le=MAX_KOBO_AMOUNT)
    slot_price_kobo: int = Field(..., ge=10_000, le=MAX_KOBO_AMOUNT)  # R7: NGN 100 Novac payout floor
    min_slots: int = Field(..., ge=1, le=500)
    max_slots: int = Field(..., ge=1, le=500)
    funding_deadline_hours: int = Field(default=48, ge=1, le=336)
    demand_pool_id: str | None = None

    @field_validator("image_url")
    @classmethod
    def _validate_image_url(cls, val: str) -> str:
        cleaned = (val or "").strip()
        if cleaned and not cleaned.startswith(("https://", "http://")):
            raise ValueError("image_url must be empty or use http:// or https://.")
        return cleaned


class ConfirmPickupRequest(StrippedModel):
    pickup_code: str = Field(..., min_length=4, max_length=24)


# --- Demand Pool Requests ---


class CreateDemandRequest(StrippedModel):
    raw_item_text: str = Field(..., min_length=3, max_length=300)
    quantity: int = Field(default=1, ge=1, le=50)
    target_price_kobo: int = Field(..., gt=0, le=MAX_KOBO_AMOUNT)


# --- Order Requests ---


class DisputeOrderRequest(StrippedModel):
    reason: str = Field(..., min_length=5, max_length=500)


class RateSupplierRequest(StrippedModel):
    stars: int = Field(..., ge=1, le=5)
    comment: str = Field(default="", max_length=500)


# --- Supplier & Admin Requests ---


class ApplySupplierRequest(StrippedModel):
    supplier_type: Literal["STUDENT_VENDOR", "CAMPUS_VENDOR"]
    business_name: str = Field(..., min_length=3, max_length=160)
    whatsapp_phone: str = Field(..., min_length=10, max_length=32)
    campus_landmark: str = Field(..., min_length=3, max_length=200)
    matric_no: str | None = None
    bank_code: str = Field(..., min_length=2, max_length=20)
    bank_name: str = Field(..., min_length=2, max_length=120)
    account_number: str = Field(..., min_length=10, max_length=10, pattern=r"^\d{10}$")

    @field_validator("whatsapp_phone")
    @classmethod
    def _validate_phone(cls, val: str) -> str:
        norm = normalize_ng_phone(val)
        if not re.fullmatch(r"0[789]\d{9}", norm):
            raise ValueError("Enter a valid 11-digit Nigerian WhatsApp number (e.g. 08031234567).")
        return norm


class BanSupplierRequest(StrippedModel):
    reason: str = Field(..., min_length=3, max_length=500)


class ResolveDisputeRequest(StrippedModel):
    resolution: Literal["REFUND_AND_STRIKE", "RELEASE_TO_SUPPLIER"]
    note: str = Field(default="", max_length=500)


class ReconcilePayoutRequest(StrippedModel):
    action: Literal["MARK_SUCCEEDED", "MARK_RETRYABLE"]
    note: str = Field(default="", max_length=500)
