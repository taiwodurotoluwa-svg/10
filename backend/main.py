"""FastAPI application entrypoint mounting backend routers + Goodness's Novac payments router."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from backend.config import Settings, get_settings
from backend.database import create_engine_and_sessionmaker, init_db
from backend.deps import get_current_actor
from backend.errors import AppError, error_response, ok_response
from backend.routers import admin, auth, demand_pools, orders, suppliers, supply_pools
from backend.seed import seed_database
from backend.services.payment_bridge import SQLAlchemyPaymentBridge
from payments.contracts import NovacGatewayPort
from payments.exceptions import NovacApiError
from payments.mock_novac import MockNovacClient
from payments.novac_client import NovacClient
from payments.rate_limit import SlidingWindowRateLimiter
from payments.router import create_payments_router

logger = logging.getLogger("backend.main")


def _build_novac_gateway(settings: Settings) -> tuple[NovacGatewayPort, str]:
    if settings.USE_MOCK_NOVAC or not settings.has_real_novac_keys:
        if not settings.USE_MOCK_NOVAC:
            logger.warning(
                "NOVAC_PUBLIC_KEY / NOVAC_SECRET_KEY missing or placeholder; "
                "falling back to MockNovacClient for local dev."
            )
        return MockNovacClient(), "mock"

    client = NovacClient(
        public_key=settings.NOVAC_PUBLIC_KEY,
        secret_key=settings.NOVAC_SECRET_KEY,
        base_url=settings.NOVAC_BASE_URL,
        amount_unit=settings.NOVAC_AMOUNT_UNIT,
        simulate_settlement_on_sandbox_limit=settings.NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT,
    )
    mode = "live" if settings.is_live_novac_keys else "test"
    return client, mode


def create_app(
    *,
    settings: Settings | None = None,
    novac_client: NovacGatewayPort | None = None,
    engine_override: tuple[AsyncEngine, Any] | None = None,
    auto_seed: bool | None = None,
) -> FastAPI:
    cfg = settings or get_settings()

    if novac_client is not None:
        novac: NovacGatewayPort = novac_client
        novac_mode = "live" if cfg.is_live_novac_keys and not cfg.USE_MOCK_NOVAC else "injected"
    else:
        novac, novac_mode = _build_novac_gateway(cfg)

    should_seed = cfg.AUTO_SEED if auto_seed is None else auto_seed

    # HARD KILL SWITCH — never allow sandbox shortcuts, auto-seed, or simulated settlement with live Novac keys!
    if cfg.is_live_novac_keys or novac_mode == "live":
        if (
            cfg.ENABLE_SANDBOX_LOGIN
            or cfg.SANDBOX_SHOW_OTP_HINT
            or should_seed
            or cfg.NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT
        ):
            raise RuntimeError(
                "SECURITY ABORT: Live Novac keys cannot be used with ENABLE_SANDBOX_LOGIN, "
                "SANDBOX_SHOW_OTP_HINT, AUTO_SEED, or NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT enabled!"
            )

    if cfg.APP_ENV.strip().lower() == "production":
        if cfg.JWT_SECRET.startswith("dev-only") or len(cfg.JWT_SECRET.strip()) < 24:
            raise RuntimeError(
                "Refusing to start in production with default/weak JWT_SECRET. Set a strong JWT_SECRET env var."
            )
        if cfg.DATABASE_URL.strip().lower().startswith("sqlite"):
            logger.critical(
                "APP_ENV=production is running with an ephemeral SQLite DATABASE_URL! "
                "Configure Neon/Supabase PostgreSQL DATABASE_URL."
            )

    if engine_override is not None:
        engine, session_factory = engine_override
    else:
        engine, session_factory = create_engine_and_sessionmaker(cfg.DATABASE_URL)

    domain_port = SQLAlchemyPaymentBridge(session_factory=session_factory, settings=cfg)
    ai_http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(cfg.AI_SORTER_TIMEOUT_SECONDS, connect=2.0),
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await init_db(engine)
        if should_seed:
            async with session_factory() as session:
                await seed_database(session)
        yield
        await ai_http_client.aclose()
        if hasattr(novac, "aclose"):
            await novac.aclose()  # type: ignore[attr-defined]
        await engine.dispose()

    app = FastAPI(
        title="Project 10 — OAU Bulk Buy Platform API",
        version="1.0.2",
        description=(
            "Two-sided OAU campus bulk-buying marketplace (Supply Pools + Demand Pools) "
            "with AI Auto-Sorting and Novac Payment API Escrow."
        ),
        lifespan=lifespan,
    )

    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.novac_client = novac
    app.state.novac_mode = novac_mode
    app.state.domain_port = domain_port
    app.state.ai_http_client = ai_http_client
    app.state.otp_ip_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60.0)
    app.state.otp_email_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60.0)
    app.state.demand_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60.0)
    app.state.apply_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60.0)

    # P2 #18: Auth uses Authorization: Bearer headers (no cookies), so allow_credentials=False
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.code, exc.message, status_code=exc.status_code)

    @app.exception_handler(NovacApiError)
    async def _handle_novac_error(_request: Request, exc: NovacApiError) -> JSONResponse:
        return error_response("NOVAC_API_ERROR", exc.message, status_code=exc.status_code)

    @app.exception_handler(HTTPException)
    async def _handle_http_exc(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return error_response(
                str(exc.detail["code"]),
                str(exc.detail.get("message") or "Request failed."),
                status_code=exc.status_code,
            )
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "CONFLICT",
            422: "VALIDATION_ERROR",
            429: "RATE_LIMITED",
        }
        return error_response(
            code_map.get(exc.status_code, "HTTP_ERROR"),
            str(exc.detail) if isinstance(exc.detail, str) else "Request failed.",
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first_err.get("loc", []))
        msg = first_err.get("msg", "Invalid request payload.")
        return error_response(
            "VALIDATION_ERROR",
            f"{loc}: {msg}" if loc else str(msg),
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def _handle_unhandled(_request: Request, _exc: Exception) -> JSONResponse:
        logger.exception("Unhandled backend exception")
        return error_response("INTERNAL_ERROR", "An unexpected server error occurred.", status_code=500)

    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: cfg

    @app.get("/", tags=["system"])
    async def root():
        return ok_response(
            {
                "service": "OAU BulkBuy Platform API",
                "schema_version": "1.0.2",
                "docs": "/docs",
                "health": "/health",
            }
        )

    @app.get("/health", tags=["system"])
    async def health():
        # P2 #18: Real DB ping so dead Postgres / exhausted pools surface immediately to Render
        try:
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))
        except Exception:
            logger.exception("Healthcheck DB ping failed")
            return error_response("DB_UNAVAILABLE", "Database connectivity check failed.", status_code=503)

        return ok_response(
            {
                "status": "healthy",
                "schema_version": "1.0.2",
                "novac_mode": novac_mode,
                "db_dialect": engine.dialect.name,
            }
        )

    # Mount Backend Domain Routers (Part 2 — Taiwo)
    app.include_router(auth.router)
    app.include_router(suppliers.router)
    app.include_router(demand_pools.router)
    app.include_router(supply_pools.router)
    app.include_router(orders.router)
    app.include_router(admin.router)

    # Mount Novac Payments Router (Part 3 — Goodness; already prefixed with `/api/payments`)
    app.include_router(
        create_payments_router(
            novac=novac,
            domain_port=domain_port,
            auth_dep=get_current_actor,
            webhook_allowed_ip=cfg.NOVAC_WEBHOOK_ALLOWED_IP,
            webhook_secret=cfg.NOVAC_WEBHOOK_SECRET or None,
        )
    )

    return app


def __getattr__(name: str) -> Any:
    """Lazy cached `app` factory accessor (zero side effects on import, single engine on repeated access)."""
    if name == "app":
        cached = create_app()
        globals()["app"] = cached
        return cached
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
