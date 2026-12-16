"""FastAPI dependencies: JWT auth returning `AuthenticatedActor`, DB sessions, and role guards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import AsyncIterator

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from backend.config import Settings, get_settings
from backend.errors import AppError
from backend.models import User
from payments.contracts import AuthenticatedActor, NovacGatewayPort, PaymentDomainPort

_bearer = HTTPBearer(auto_error=False)


def create_access_token(user: User, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def user_to_actor(user: User) -> AuthenticatedActor:
    supplier = user.supplier
    return AuthenticatedActor(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,  # type: ignore[arg-type]
        matric_no=user.matric_no,
        supplier_id=supplier.id if supplier else None,
        supplier_status=supplier.status if supplier else None,  # type: ignore[arg-type]
    )


def user_to_summary(user: User) -> dict:
    supplier = user.supplier
    return {
        "id": user.id,
        "email": user.email,
        "matric_no": user.matric_no,
        "full_name": user.full_name,
        "role": user.role,
        "is_verified": user.is_verified,
        "auth_provider": getattr(user, "auth_provider", "OTP") or "OTP",
        "supplier_id": supplier.id if supplier else None,
        "supplier_status": supplier.status if supplier else None,
    }


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


def get_novac(request: Request) -> NovacGatewayPort:
    return request.app.state.novac_client


def get_domain_port(request: Request) -> PaymentDomainPort:
    return request.app.state.domain_port


async def _resolve_actor_from_token(
    token: str,
    db: AsyncSession,
    settings: Settings,
) -> AuthenticatedActor:
    try:
        decoded = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        user_id = str(decoded.get("sub") or "")
    except jwt.PyJWTError as exc:
        raise AppError("UNAUTHORIZED", "Invalid or expired access token.", status_code=401) from exc

    if not user_id:
        raise AppError("UNAUTHORIZED", "Token missing subject claim.", status_code=401)

    # Perf 1: joinedload(User.supplier) cuts auth DB round-trips from 2 -> 1 on EVERY authenticated route!
    res = await db.execute(
        select(User).options(joinedload(User.supplier)).where(User.id == user_id)
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise AppError("UNAUTHORIZED", "Account no longer exists.", status_code=401)

    # P1 #8 / R3: Immediately revoke banned users & banned STUDENT_VENDOR JWTs (zero extra queries!)
    if user.is_banned or (user.supplier is not None and user.supplier.status == "BANNED"):
        raise AppError(
            "IDENTIFIER_BANNED",
            "This account has been permanently banned from the platform.",
            status_code=403,
        )

    return user_to_actor(user)


async def get_current_actor(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedActor:
    """Strict auth dependency using a short-lived DB session (zero IDLE IN TRANSACTION during HTTP I/O)."""
    if creds is None or not creds.credentials:
        raise AppError("UNAUTHORIZED", "Authorization Bearer token required.", status_code=401)
    async with request.app.state.session_factory() as db:
        return await _resolve_actor_from_token(creds.credentials, db, settings)


async def get_optional_actor(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedActor | None:
    if creds is None or not creds.credentials:
        return None
    try:
        async with request.app.state.session_factory() as db:
            return await _resolve_actor_from_token(creds.credentials, db, settings)
    except AppError:
        return None


def require_student_buyer(actor: AuthenticatedActor = Depends(get_current_actor)) -> AuthenticatedActor:
    """Allows verified OAU students AND Student Vendors (F10)."""
    if actor.role != "STUDENT" and not actor.matric_no:
        raise AppError(
            "FORBIDDEN",
            "Only verified OAU students can perform this student action.",
            status_code=403,
        )
    return actor


def require_verified_supplier(
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> AuthenticatedActor:
    """Gates supplier actions on `supplier_status == 'VERIFIED'` so STUDENT_VENDOR works (F10)."""
    if not actor.supplier_id or actor.supplier_status != "VERIFIED":
        raise AppError(
            "FORBIDDEN",
            "Verified supplier approval is required for this action.",
            status_code=403,
        )
    return actor


def require_admin(actor: AuthenticatedActor = Depends(get_current_actor)) -> AuthenticatedActor:
    if actor.role != "ADMIN":
        raise AppError("FORBIDDEN", "Admin privileges required.", status_code=403)
    return actor
