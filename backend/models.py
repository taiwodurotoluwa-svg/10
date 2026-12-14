"""Hardened 8-table ORM schema matching `docs/shared/01-architecture.md` (v1.0.1).

Invariants enforced at the database layer:
- All money columns are BIGINT integer kobo (`*_kobo`).
- All timestamps are timezone-aware UTC (`DateTime(timezone=True)`).
- Partial unique index on `demand_pools (normalized_item_key) WHERE status = 'OPEN'`.
- Partial unique index on `slot_orders (supply_pool_id, pickup_code) WHERE pickup_code IS NOT NULL`.
- `payout_reference`, `novac_reference`, `refund_reference`, and `escrow_ledger_events.idempotency_key` are UNIQUE.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    matric_no: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="STUDENT")
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    otp_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    otp_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    supplier: Mapped[Supplier | None] = relationship("Supplier", back_populates="user", uselist=False)


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    supplier_type: Mapped[str] = mapped_column(String(32), nullable=False)  # STUDENT_VENDOR | CAMPUS_VENDOR
    business_name: Mapped[str] = mapped_column(String(160), nullable=False)
    whatsapp_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    campus_landmark: Mapped[str] = mapped_column(String(200), nullable=False)
    bank_code: Mapped[str] = mapped_column(String(20), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_number: Mapped[str] = mapped_column(String(20), nullable=False)
    verified_account_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_APPROVAL", index=True
    )  # PENDING_APPROVAL | VERIFIED | BANNED
    strikes_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user: Mapped[User] = relationship("User", back_populates="supplier")
    supply_pools: Mapped[list[SupplyPool]] = relationship("SupplyPool", back_populates="supplier")
    ratings: Mapped[list[SupplierRating]] = relationship("SupplierRating", back_populates="supplier")


class BannedIdentifier(Base):
    __tablename__ = "banned_identifiers"
    __table_args__ = (
        UniqueConstraint("identifier_type", "identifier_value", name="uq_banned_type_value"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    identifier_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # BANK_ACCOUNT | PHONE | EMAIL | MATRIC
    identifier_value: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class DemandPool(Base):
    __tablename__ = "demand_pools"
    __table_args__ = (
        Index(
            "uq_demand_pools_open_item_key",
            "normalized_item_key",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
            sqlite_where=text("status = 'OPEN'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    normalized_item_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    display_title: Mapped[str] = mapped_column(String(160), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    avg_target_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="OPEN", index=True
    )  # OPEN | CONVERTED_TO_SUPPLY
    converted_supply_pool_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("supply_pools.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    requests: Mapped[list[DemandRequest]] = relationship(
        "DemandRequest", back_populates="demand_pool", cascade="all, delete-orphan"
    )


class DemandRequest(Base):
    __tablename__ = "demand_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    demand_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("demand_pools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    raw_item_text: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    target_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ai_source: Mapped[str] = mapped_column(String(16), nullable=False, default="FALLBACK")  # GEMINI | FALLBACK
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    demand_pool: Mapped[DemandPool] = relationship("DemandPool", back_populates="requests")


class SupplyPool(Base):
    __tablename__ = "supply_pools"
    __table_args__ = (
        CheckConstraint(
            "slot_price_kobo > 0 AND slot_price_kobo < solo_price_kobo",
            name="ck_supply_pool_bulk_discount",
        ),
        CheckConstraint(
            "min_slots >= 1 AND min_slots <= max_slots",
            name="ck_supply_pool_slot_bounds",
        ),
        CheckConstraint(
            "paid_slots >= 0 AND paid_slots <= max_slots",
            name="ck_supply_pool_paid_bounds",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    supplier_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    normalized_item_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    image_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pickup_location: Mapped[str] = mapped_column(String(200), nullable=False)
    pickup_window: Mapped[str] = mapped_column(String(200), nullable=False)
    solo_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    slot_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    min_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    max_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confirmed_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    disputed_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="FUNDING", index=True
    )  # FUNDING | ESCROWED_LOCKED | READY_FOR_PICKUP | SETTLED | DISPUTED | EXPIRED_REFUNDED | DEFAULTED_REFUNDED
    payout_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="NONE"
    )  # NONE | IN_PROGRESS | SUCCEEDED | FAILED_RETRYABLE
    payout_reference: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    payout_amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    failed_pickup_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    funding_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    supplier: Mapped[Supplier] = relationship("Supplier", back_populates="supply_pools")
    orders: Mapped[list[SlotOrder]] = relationship("SlotOrder", back_populates="supply_pool")
    ledger_events: Mapped[list[EscrowLedgerEvent]] = relationship(
        "EscrowLedgerEvent", back_populates="supply_pool"
    )


class SlotOrder(Base):
    __tablename__ = "slot_orders"
    __table_args__ = (
        Index(
            "uq_slot_orders_pool_pickup_code",
            "supply_pool_id",
            "pickup_code",
            unique=True,
            postgresql_where=text("pickup_code IS NOT NULL"),
            sqlite_where=text("pickup_code IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    supply_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("supply_pools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fee_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_paid_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    novac_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    novac_transaction_id: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_PAYMENT", index=True
    )  # PENDING_PAYMENT | PAID_IN_ESCROW | CONFIRMED_RECEIVED | DISPUTED | OVERBOOKED_REFUND_PENDING | REFUND_PENDING | REFUNDED | EXPIRED_UNPAID
    pickup_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    refund_reference: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    dispute_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    hold_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    supply_pool: Mapped[SupplyPool] = relationship("SupplyPool", back_populates="orders")
    student: Mapped[User] = relationship("User")
    rating: Mapped[SupplierRating | None] = relationship(
        "SupplierRating", back_populates="slot_order", uselist=False
    )


class SupplierRating(Base):
    __tablename__ = "supplier_ratings"
    __table_args__ = (
        CheckConstraint("stars >= 1 AND stars <= 5", name="ck_supplier_rating_stars"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    supply_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("supply_pools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("slot_orders.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    supplier_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stars: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    supplier: Mapped[Supplier] = relationship("Supplier", back_populates="ratings")
    slot_order: Mapped[SlotOrder] = relationship("SlotOrder", back_populates="rating")
    student: Mapped[User] = relationship("User")


class EscrowLedgerEvent(Base):
    __tablename__ = "escrow_ledger_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    supply_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("supply_pools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_order_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("slot_orders.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    external_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    supply_pool: Mapped[SupplyPool] = relationship("SupplyPool", back_populates="ledger_events")
