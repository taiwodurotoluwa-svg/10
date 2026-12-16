"""Hardened 8-table ORM schema (`schema_version: 1.0.2` — RESTRICT financial FKs, composite indexes, ban flags)."""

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
    auth_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="OTP")  # OTP | GOOGLE | SANDBOX
    is_banned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # P1 #8 / R3
    otp_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    otp_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    supplier: Mapped[Supplier | None] = relationship("Supplier", back_populates="user", uselist=False)


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        # P1 #8: Prevent pre-ban alt accounts from registering the same bank account twice
        Index(
            "uq_suppliers_active_bank_account",
            "bank_code",
            "account_number",
            unique=True,
            postgresql_where=text("status != 'BANNED'"),
            sqlite_where=text("status != 'BANNED'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    supplier_type: Mapped[str] = mapped_column(String(32), nullable=False)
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
    identifier_type: Mapped[str] = mapped_column(String(32), nullable=False)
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
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN", index=True)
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
    __table_args__ = (
        Index("ix_demand_req_pool_created", "demand_pool_id", "created_at"),  # P3
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    demand_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("demand_pools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    raw_item_text: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    target_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ai_source: Mapped[str] = mapped_column(String(16), nullable=False, default="FALLBACK")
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
        CheckConstraint(
            "confirmed_slots >= 0 AND confirmed_slots <= paid_slots",
            name="ck_supply_pool_confirmed_bounds",
        ),
        CheckConstraint(
            "disputed_slots >= 0 AND disputed_slots <= paid_slots",
            name="ck_supply_pool_disputed_bounds",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    # P0 #5: RESTRICT prevents accidental cascade deletion of pools & accounting history
    supplier_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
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
    )
    # NONE | IN_PROGRESS | SUCCEEDED | FAILED_RETRYABLE | REFUND_IN_PROGRESS
    payout_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NONE")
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
        CheckConstraint("quantity >= 1", name="ck_slot_order_qty_pos"),
        CheckConstraint(
            "total_paid_kobo = unit_price_kobo * quantity + fee_kobo",
            name="ck_slot_order_total_exact",
        ),
        Index(
            "uq_slot_orders_pool_pickup_code",
            "supply_pool_id",
            "pickup_code",
            unique=True,
            postgresql_where=text("pickup_code IS NOT NULL"),
            sqlite_where=text("pickup_code IS NOT NULL"),
        ),
        Index("ix_slot_orders_pool_status", "supply_pool_id", "status"),  # P3
        Index("ix_slot_orders_pool_student", "supply_pool_id", "student_id"),  # P3
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    # P0 #5: RESTRICT protects immutable financial payment records from accidental cascade deletion!
    supply_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("supply_pools.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fee_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_paid_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    novac_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    novac_transaction_id: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_PAYMENT", index=True
    )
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
        String(64), ForeignKey("supply_pools.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    slot_order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("slot_orders.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    supplier_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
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
    __table_args__ = (
        Index("ix_ledger_pool_created", "supply_pool_id", "created_at"),  # P3
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    # P0 #5: RESTRICT protects immutable ledger audit events!
    supply_pool_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("supply_pools.id", ondelete="RESTRICT"), nullable=False, index=True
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
