"""OAU Student Email OTP Auth & Live-Key-Guarded Judge Sandbox (`/api/auth`)."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from backend.config import Settings, get_settings
from backend.deps import create_access_token, get_current_actor, get_db, user_to_summary
from backend.errors import AppError, ok_response
from backend.models import BannedIdentifier, User
from backend.schemas import (
    GoogleStudentAuthRequest,
    SandboxLoginRequest,
    StudentOtpRequest,
    StudentOtpVerifyRequest,
)
from backend.seed import (
    SANDBOX_ADMIN_ID,
    SANDBOX_STUDENT_ID,
    SANDBOX_SUPPLIER_USER_ID,
)
from payments.contracts import AuthenticatedActor
from payments.rate_limit import SlidingWindowRateLimiter
from payments.webhooks import extract_client_ip

router = APIRouter(prefix="/api/auth", tags=["auth"])

_OAU_EMAIL_DOMAIN = "student.oauife.edu.ng"
_OAU_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@student\.oauife\.edu\.ng$", re.IGNORECASE)
_OAU_MATRIC_RE = re.compile(r"^[A-Z]{2,4}/\d{4}/\d{3,4}$")
_GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
_default_otp_ip_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60.0)
_default_otp_email_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60.0)


async def _release_expired_or_unverified_matric(
    db: AsyncSession,
    matric: str,
    email: str,
    *,
    allow_active_reclaim: bool = False,
) -> None:
    """Prevent unverified signups from squatting another OAU student's matric number."""
    existing_matric = await db.execute(select(User).where(User.matric_no == matric))
    matric_owner = existing_matric.scalar_one_or_none()
    if matric_owner is None or matric_owner.email == email:
        return

    if matric_owner.is_verified:
        raise AppError(
            "INVALID_MATRIC_FORMAT",
            "This OAU matric number is already linked to a verified student account.",
            status_code=409,
        )

    now = datetime.now(timezone.utc)
    exp = matric_owner.otp_expires_at
    if exp is not None and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    is_expired = exp is None or exp <= now

    if allow_active_reclaim or is_expired:
        matric_owner.matric_no = None
        matric_owner.otp_hash = None
        matric_owner.otp_expires_at = None
        matric_owner.otp_failed_attempts = 0
        await db.flush()
        return

    raise AppError(
        "INVALID_MATRIC_FORMAT",
        "This matric number has an active verification in progress. Please retry in a few minutes.",
        status_code=409,
    )


async def verify_google_id_token(
    credential: str,
    expected_client_id: str,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Verify a Google Identity Services ID token and enforce @student.oauife.edu.ng Workspace hd claim."""
    url = "https://oauth2.googleapis.com/tokeninfo"
    try:
        if http_client is not None:
            resp = await http_client.get(url, params={"id_token": credential}, timeout=5.0)
        else:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url, params={"id_token": credential})
    except httpx.HTTPError as exc:
        raise AppError(
            "AUTH_PROVIDER_ERROR",
            "Could not reach Google to verify your OAU account. Please try again.",
            status_code=502,
        ) from exc

    if resp.status_code != 200:
        raise AppError("UNAUTHORIZED", "Invalid or expired Google sign-in token.", status_code=401)

    claims = resp.json() if resp.content else {}
    if not isinstance(claims, dict):
        raise AppError("UNAUTHORIZED", "Malformed Google token response.", status_code=401)

    aud = str(claims.get("aud") or "").strip()
    iss = str(claims.get("iss") or "").strip()
    if aud != expected_client_id or iss not in _GOOGLE_ISSUERS:
        raise AppError("UNAUTHORIZED", "Google token audience or issuer mismatch.", status_code=401)

    exp_raw = claims.get("exp")
    if exp_raw is None or str(exp_raw).strip() == "":
        raise AppError("UNAUTHORIZED", "Google sign-in token is missing expiry claim.", status_code=401)
    try:
        if int(exp_raw) <= int(datetime.now(timezone.utc).timestamp()):
            raise AppError("UNAUTHORIZED", "Google sign-in token has expired.", status_code=401)
    except (TypeError, ValueError) as exc:
        raise AppError("UNAUTHORIZED", "Invalid Google token expiry claim.", status_code=401) from exc

    email = str(claims.get("email") or "").strip().lower()
    email_verified = str(claims.get("email_verified") or "").strip().lower() == "true"
    hd = str(claims.get("hd") or "").strip().lower()
    if not email_verified or not email:
        raise AppError("FORBIDDEN", "Your Google account email must be verified.", status_code=403)
    if hd not in (_OAU_EMAIL_DOMAIN, "oauife.edu.ng") or not _OAU_EMAIL_RE.fullmatch(email):
        raise AppError(
            "INVALID_OAU_EMAIL",
            "Only official @student.oauife.edu.ng Google Workspace accounts are allowed.",
            status_code=403,
        )

    return claims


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


@router.get("/config")
async def get_auth_config(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    """Public auth capability discovery so the frontend activates Google SSO automatically when configured."""
    client_id = settings.GOOGLE_CLIENT_ID.strip()
    if client_id and any(m in client_id.lower() for m in ("replace", "placeholder", "your_")):
        client_id = ""
    novac_mode = getattr(request.app.state, "novac_mode", "mock")
    return ok_response(
        {
            "allowed_email_domain": _OAU_EMAIL_DOMAIN,
            "google_enabled": bool(client_id),
            "google_client_id": client_id or None,
            "sandbox_login_enabled": bool(settings.ENABLE_SANDBOX_LOGIN and novac_mode != "live"),
            "otp_hint_enabled": bool(settings.SANDBOX_SHOW_OTP_HINT and novac_mode != "live"),
        }
    )


@router.post("/student/google")
async def google_student_auth(
    req: GoogleStudentAuthRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Verify a real @student.oauife.edu.ng Google Workspace ID token (zero SMTP needed!)."""
    client_id = settings.GOOGLE_CLIENT_ID.strip()
    if not client_id or any(m in client_id.lower() for m in ("replace", "placeholder", "your_")):
        raise AppError(
            "AUTH_NOT_CONFIGURED",
            "OAU Google Sign-In is not configured on this server.",
            status_code=503,
        )

    client_ip = extract_client_ip(request) or "unknown"
    ip_limiter: SlidingWindowRateLimiter = getattr(
        request.app.state, "otp_ip_limiter", _default_otp_ip_limiter
    )
    if not await ip_limiter.check(f"google_auth:{client_ip}"):
        raise AppError("RATE_LIMITED", "Too many sign-in attempts. Please wait a minute.", status_code=429)

    # Verify with Google BEFORE opening any DB transaction
    http_client = getattr(request.app.state, "ai_http_client", None)
    claims = await verify_google_id_token(req.credential, client_id, http_client=http_client)

    email = str(claims["email"]).strip().lower()
    raw_name = str(claims.get("name") or "").strip()
    google_name = " ".join(raw_name.split())[:120] or email.split("@", 1)[0].replace(".", " ").title()

    await _check_banned(db, email=email)

    res = await db.execute(
        select(User).options(joinedload(User.supplier)).where(User.email == email)
    )
    user = res.scalar_one_or_none()
    if user is not None:
        if user.is_banned or (user.supplier is not None and user.supplier.status == "BANNED"):
            raise AppError(
                "IDENTIFIER_BANNED",
                "This account has been permanently banned from the platform.",
                status_code=403,
            )
        if user.role != "STUDENT":
            raise AppError(
                "FORBIDDEN",
                "OAU Google student sign-in is only available for student accounts.",
                status_code=403,
            )

    submitted_matric = (req.matric_no or "").strip().upper() or None
    if submitted_matric and not _OAU_MATRIC_RE.fullmatch(submitted_matric):
        raise AppError(
            "INVALID_MATRIC_FORMAT",
            "Matric number must match OAU format (e.g. CSC/2023/045).",
            status_code=400,
        )

    if user is not None and user.is_verified and user.matric_no:
        if submitted_matric and submitted_matric != user.matric_no:
            raise AppError(
                "INVALID_MATRIC_FORMAT",
                "Submitted matric number does not match the verified student account for this email.",
                status_code=409,
            )
        await _check_banned(db, matric=user.matric_no)
        user.is_verified = True
        user.auth_provider = "GOOGLE"
        if raw_name:
            user.full_name = google_name
        user.otp_hash = None
        user.otp_expires_at = None
        user.otp_failed_attempts = 0
    else:
        if not submitted_matric:
            return ok_response({"needs_matric": True, "email": email, "full_name": google_name})
        await _check_banned(db, matric=submitted_matric)
        # Cryptographically verified Google Workspace owner immediately reclaims unverified squatters
        await _release_expired_or_unverified_matric(
            db, submitted_matric, email, allow_active_reclaim=True
        )
        if user is None:
            user = User(
                email=email,
                matric_no=submitted_matric,
                full_name=google_name,
                role="STUDENT",
                is_verified=True,
                auth_provider="GOOGLE",
            )
            db.add(user)
        else:
            user.matric_no = submitted_matric
            user.full_name = google_name
            user.is_verified = True
            user.auth_provider = "GOOGLE"
            user.otp_hash = None
            user.otp_expires_at = None
            user.otp_failed_attempts = 0

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            "INVALID_MATRIC_FORMAT",
            "Account email or matric number conflict; please retry.",
            status_code=409,
        ) from exc

    refreshed = await db.execute(
        select(User).options(joinedload(User.supplier)).where(User.id == user.id)
    )
    user = refreshed.scalar_one()
    token = create_access_token(user, settings)
    return ok_response({"needs_matric": False, "access_token": token, "user": user_to_summary(user)})


@router.post("/student/request-otp")
async def request_student_otp(
    req: StudentOtpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    novac_mode = getattr(request.app.state, "novac_mode", "mock")
    if not settings.SANDBOX_SHOW_OTP_HINT or novac_mode == "live":
        raise AppError(
            "AUTH_NOT_CONFIGURED",
            "Email OTP delivery is not configured in this environment. Please sign in with OAU Google.",
            status_code=503,
        )

    client_ip = extract_client_ip(request) or "unknown"
    email = req.email.strip().lower()
    ip_limiter: SlidingWindowRateLimiter = getattr(
        request.app.state, "otp_ip_limiter", _default_otp_ip_limiter
    )
    email_limiter: SlidingWindowRateLimiter = getattr(
        request.app.state, "otp_email_limiter", _default_otp_email_limiter
    )
    if not await ip_limiter.check(f"otp_ip:{client_ip}") or not await email_limiter.check(
        f"otp_email:{email}"
    ):
        raise AppError("RATE_LIMITED", "Too many OTP requests. Please wait a minute.", status_code=429)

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
    await _release_expired_or_unverified_matric(db, matric, email, allow_active_reclaim=False)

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
        if user.is_banned:
            raise AppError(
                "IDENTIFIER_BANNED",
                "This account has been permanently banned from the platform.",
                status_code=403,
            )
        if user.role != "STUDENT":
            raise AppError(
                "FORBIDDEN",
                "Student OTP login is only available for student accounts.",
                status_code=403,
            )
        if user.is_verified:
            if user.auth_provider == "GOOGLE":
                raise AppError(
                    "FORBIDDEN",
                    "This OAU student account is linked to Google Sign-In. Please use 'Continue with OAU Google'.",
                    status_code=403,
                )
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

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            "INVALID_MATRIC_FORMAT",
            "Account email or matric number conflict; please retry.",
            status_code=409,
        ) from exc

    payload: dict[str, object] = {
        "email": email,
        "expires_in_seconds": 300,
    }
    if settings.SANDBOX_SHOW_OTP_HINT and getattr(request.app.state, "novac_mode", "mock") != "live":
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
        select(User).options(joinedload(User.supplier)).where(User.email == email)
    )
    user = res.scalar_one_or_none()
    if user is None or not user.otp_hash or not user.otp_expires_at or not user.matric_no:
        raise AppError("OTP_INVALID_OR_EXPIRED", "Invalid or expired OTP code.", status_code=400)

    if user.is_banned or (user.supplier and user.supplier.status == "BANNED"):
        raise AppError("IDENTIFIER_BANNED", "This account has been permanently banned.", status_code=403)
    await _check_banned(db, email=user.email, matric=user.matric_no)

    now = datetime.now(timezone.utc)
    expires = user.otp_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        raise AppError("OTP_INVALID_OR_EXPIRED", "OTP code has expired. Request a new one.", status_code=400)

    expected = _hash_otp(email, req.otp, settings.JWT_SECRET)
    if not hmac.compare_digest(user.otp_hash, expected):
        # P1 #11 / R6: Atomic SQL counter increment & auto-invalidation at >= 5 wrong tries
        await db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                otp_failed_attempts=User.otp_failed_attempts + 1,
                otp_hash=case((User.otp_failed_attempts + 1 >= 5, None), else_=User.otp_hash),
                otp_expires_at=case((User.otp_failed_attempts + 1 >= 5, None), else_=User.otp_expires_at),
            )
        )
        await db.commit()
        raise AppError("OTP_INVALID_OR_EXPIRED", "Invalid OTP code.", status_code=400)

    # P1 #11: Atomic single-use OTP consumption so concurrent replay cannot succeed twice
    consume = await db.execute(
        update(User)
        .where(User.id == user.id, User.otp_hash == expected, User.matric_no.is_not(None))
        .values(
            is_verified=True,
            otp_hash=None,
            otp_expires_at=None,
            otp_failed_attempts=0,
        )
    )
    if int(consume.rowcount or 0) == 0:
        raise AppError("OTP_INVALID_OR_EXPIRED", "OTP code already used or expired.", status_code=400)

    await db.commit()
    await db.refresh(user)

    token = create_access_token(user, settings)
    return ok_response({"access_token": token, "user": user_to_summary(user)})


@router.post("/sandbox-login")
async def sandbox_login(
    req: SandboxLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """1-click Judge Sandbox switcher (P0 #1 / R4: HARD-BLOCKED if disabled or live Novac keys!)."""
    if not settings.ENABLE_SANDBOX_LOGIN or getattr(request.app.state, "novac_mode", "mock") == "live":
        raise AppError(
            "FORBIDDEN",
            "Sandbox login is disabled in live payment mode.",
            status_code=403,
        )

    role_to_id = {
        "STUDENT": SANDBOX_STUDENT_ID,
        "SUPPLIER": SANDBOX_SUPPLIER_USER_ID,
        "ADMIN": SANDBOX_ADMIN_ID,
    }
    target_id = role_to_id[req.role]
    res = await db.execute(
        select(User).options(joinedload(User.supplier)).where(User.id == target_id)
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
        select(User).options(joinedload(User.supplier)).where(User.id == actor.user_id)
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise AppError("UNAUTHORIZED", "User account not found.", status_code=401)
    return ok_response(user_to_summary(user))
