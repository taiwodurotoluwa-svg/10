"""OAU Student Email OTP Auth & Judge 1-Click Sandbox Switcher (`/api/auth`)."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.config import Settings, get_settings
from backend.deps import create_access_token, get_current_actor, get_db, user_to_summary
from backend.errors import AppError, ok_response
from backend.models import BannedIdentifier, User
from backend.schemas import SandboxLoginRequest, StudentOtpRequest, StudentOtpVerifyRequest
from backend.seed import (
    SANDBOX_ADMIN_ID,
    SANDBOX_STUDENT_ID,
    SANDBOX_SUPPLIER_USER_ID,
)
from payments.contracts import AuthenticatedActor

router = APIRouter(prefix="/api/auth", tags=["auth"])

_OAU_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@student\.oauife\.edu\.ng$", re.IGNORECASE)
_OAU_MATRIC_RE = re.compile(r"^[A-Z]{2,4}/\d{4}/\d{3,4}$")


def _hash_otp(email: str, otp: str, secret: str) -> str:
    msg = f"{email.strip().lower()}:{otp.strip()}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


async def _check_banned(db: AsyncSession, *, email: str | None = None, matric: str | None = None) -> None:
    checks: list[tuple[str, str]] = []
    if email:
        checks.append(("EMAIL", email.strip().lower()))
    if matric:
        checks.append(("MATRIC", matric.strip().lower()))
    for id_type, id_val in checks:
        res = await db.execute(
            select(BannedIdentifier).where(
                BannedIdentifier.identifier_type == id_type,
                BannedIdentifier.identifier_value == id_val,
            )
        )
        if res.scalar_one_or_none() is not None:
            raise AppError(
                "IDENTIFIER_BANNED",
                "This email or matric number has been permanently banned from the platform.",
                status_code=403,
            )


@router.post("/student/request-otp")
async def request_student_otp(
    req: StudentOtpRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    email = req.email.strip().lower()
    matric = req.matric_no.strip().upper()
    full_name = " ".join(req.full_name.strip().split())

    if not _OAU_EMAIL_RE.fullmatch(email):
        raise AppError(
            "INVALID_OAU_EMAIL",
            "Only official @student.oauife.edu.ng emails are allowed for student accounts.",
            status_code=400,
        )

    if not _OAU_MATRIC_RE.fullmatch(matric):
        raise AppError(
            "INVALID_MATRIC_FORMAT",
            "Matric number must match OAU format (e.g. CSC/2023/045).",
            status_code=400,
        )

    await _check_banned(db, email=email, matric=matric)

    # Enforce 1-account-per-matric uniqueness
    existing_matric = await db.execute(select(User).where(User.matric_no == matric))
    matric_owner = existing_matric.scalar_one_or_none()
    if matric_owner is not None and matric_owner.email != email:
        raise AppError(
            "INVALID_MATRIC_FORMAT",
            "This OAU matric number is already linked to another student account.",
            status_code=409,
        )

    otp = f"{secrets.randbelow(1_000_000):06d}"
    otp_hash = _hash_otp(email, otp, settings.JWT_SECRET)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is None:
        user = User(
            email=email,
            matric_no=matric,
            full_name=full_name,
            role="STUDENT",
            is_verified=False,
            otp_hash=otp_hash,
            otp_expires_at=expires_at,
            otp_failed_attempts=0,
        )
        db.add(user)
    else:
        # M4: Never overwrite a verified student's matric_no or full_name before OTP check!
        if user.is_verified:
            if user.matric_no and user.matric_no != matric:
                raise AppError(
                    "INVALID_MATRIC_FORMAT",
                    "Submitted matric number does not match the verified student account for this email.",
                    status_code=409,
                )
        else:
            user.matric_no = matric
            user.full_name = full_name
        user.otp_hash = otp_hash
        user.otp_expires_at = expires_at
        user.otp_failed_attempts = 0

    await db.commit()

    payload = {
        "email": email,
        "expires_in_seconds": 300,
    }
    if settings.SANDBOX_SHOW_OTP_HINT:
        payload["demo_otp_hint"] = otp

    return ok_response(payload)


@router.post("/student/verify-otp")
async def verify_student_otp(
    req: StudentOtpVerifyRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    email = req.email.strip().lower()
    res = await db.execute(
        select(User).options(selectinload(User.supplier)).where(User.email == email)
    )
    user = res.scalar_one_or_none()
    if user is None or not user.otp_hash or not user.otp_expires_at:
        raise AppError("OTP_INVALID_OR_EXPIRED", "Invalid or expired OTP code.", status_code=400)

    # M4: Re-check blacklist on OTP verify so a newly-banned user cannot mint a 72h JWT
    await _check_banned(db, email=user.email, matric=user.matric_no)

    expires = user.otp_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise AppError("OTP_INVALID_OR_EXPIRED", "OTP code has expired. Request a new one.", status_code=400)

    expected = _hash_otp(email, req.otp, settings.JWT_SECRET)
    if not hmac.compare_digest(user.otp_hash, expected):
        user.otp_failed_attempts += 1
        if user.otp_failed_attempts >= 5:
            user.otp_hash = None
            user.otp_expires_at = None
        await db.commit()
        raise AppError("OTP_INVALID_OR_EXPIRED", "Invalid OTP code.", status_code=400)

    user.is_verified = True
    user.otp_hash = None
    user.otp_expires_at = None
    user.otp_failed_attempts = 0
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user, settings)
    return ok_response({"access_token": token, "user": user_to_summary(user)})


@router.post("/sandbox-login")
async def sandbox_login(
    req: SandboxLoginRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """1-click Judge Sandbox switcher (Student | Verified Supplier | Admin)."""
    role_to_id = {
        "STUDENT": SANDBOX_STUDENT_ID,
        "SUPPLIER": SANDBOX_SUPPLIER_USER_ID,
        "ADMIN": SANDBOX_ADMIN_ID,
    }
    target_id = role_to_id[req.role]
    res = await db.execute(
        select(User).options(selectinload(User.supplier)).where(User.id == target_id)
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise AppError("NOT_FOUND", f"Sandbox user for role {req.role} is not seeded.", status_code=404)

    token = create_access_token(user, settings)
    return ok_response({"access_token": token, "user": user_to_summary(user)})


@router.get("/me")
async def get_me(
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(User).options(selectinload(User.supplier)).where(User.id == actor.user_id)
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise AppError("UNAUTHORIZED", "User account not found.", status_code=401)
    return ok_response(user_to_summary(user))
