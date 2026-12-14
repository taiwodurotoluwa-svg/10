"""Async SQLAlchemy database setup hardened for Neon `-pooler` & Supabase PgBouncer (P0 #4, P1, P2, P2 #16)."""

from __future__ import annotations

import ssl as ssl_module
from typing import Any, AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# libpq / Supabase / Neon query parameters unsupported by asyncpg.connect(**kwargs)
_UNSUPPORTED_ASYNCPG_PARAMS = frozenset(
    {
        "channel_binding",
        "pgbouncer",
        "sslrootcert",
        "sslcert",
        "sslkey",
        "gssencmode",
        "target_session_attrs",
        "connection_limit",
        "options",
        "pool_timeout",
        "connect_timeout",
    }
)


def sanitize_database_url(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Convert any Postgres URL to asyncpg-safe form and configure SSL / PgBouncer / Neon `-pooler`."""
    url = (raw_url or "").strip()
    if not url:
        url = "sqlite+aiosqlite:///./oau_bulkbuy_dev.db"

    if url.startswith("sqlite"):
        if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite://"):
            url = url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
        return url, {"check_same_thread": False}

    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    elif url.startswith("postgresql+psycopg2://"):
        url = "postgresql+asyncpg://" + url[len("postgresql+psycopg2://") :]

    parsed = urlparse(url)
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    hostname = (parsed.hostname or "").lower()

    connect_args: dict[str, Any] = {}
    filtered_query: list[tuple[str, str]] = []
    explicit_ssl_disable = False
    # P1: Neon pooled endpoints use `-pooler.` on port 5432 without `?pgbouncer=true`!
    uses_pgbouncer = parsed.port == 6543 or "-pooler." in hostname

    for key, val in query_pairs:
        low_key = key.lower()
        low_val = val.lower()
        if low_key in {"sslmode", "ssl"}:
            if low_val in {"disable", "false", "0"}:
                explicit_ssl_disable = True
            elif low_val in {"verify-full", "verify-ca"}:
                # P0 #4: Preserve full certificate/hostname verification instead of downgrading
                ctx = ssl_module.create_default_context()
                ctx.check_hostname = low_val == "verify-full"
                connect_args["ssl"] = ctx
            else:
                connect_args["ssl"] = "require"
        elif low_key == "pgbouncer":
            if low_val in {"true", "1", "yes"}:
                uses_pgbouncer = True
        elif low_key in _UNSUPPORTED_ASYNCPG_PARAMS:
            continue
        else:
            filtered_query.append((key, val))

    if not explicit_ssl_disable and hostname not in {"localhost", "127.0.0.1", "::1", ""}:
        connect_args.setdefault("ssl", "require")

    # P0 #4 + P1: Disable BOTH asyncpg AND SQLAlchemy asyncpg-adapter prepared statement caches!
    if uses_pgbouncer:
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_cache_size"] = 0

    # P1: Bound socket connect & query execution timeouts so dead Neon sockets never hang Render
    connect_args.setdefault("timeout", 15)
    connect_args.setdefault("command_timeout", 30)

    clean_url = urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(filtered_query),
            parsed.fragment,
        )
    )
    return clean_url, connect_args


def create_engine_and_sessionmaker(
    database_url: str,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    clean_url, connect_args = sanitize_database_url(database_url)
    engine_kwargs: dict[str, Any] = {
        "echo": False,
        "future": True,
        "connect_args": connect_args,
    }
    if not clean_url.startswith("sqlite"):
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 300
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10

    engine = create_async_engine(clean_url, **engine_kwargs)

    if clean_url.startswith("sqlite"):
        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return engine, session_factory


async def init_db(engine: AsyncEngine) -> None:
    """Create tables & indexes serialized via Postgres advisory lock (P2 #16) + safe column upgrades (P2)."""
    import backend.models  # noqa: F401

    async with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            await conn.execute(text("SELECT pg_advisory_xact_lock(902104209)"))
        await conn.run_sync(Base.metadata.create_all)
        if conn.dialect.name == "postgresql":
            # Safe idempotent column & index backfills for pre-existing v1 Neon databases
            for ddl in (
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_failed_attempts INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_banned BOOLEAN NOT NULL DEFAULT FALSE",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_suppliers_active_bank_account "
                "ON suppliers (bank_code, account_number) WHERE status != 'BANNED'",
                "CREATE INDEX IF NOT EXISTS ix_slot_orders_pool_status "
                "ON slot_orders (supply_pool_id, status)",
                "CREATE INDEX IF NOT EXISTS ix_slot_orders_pool_student "
                "ON slot_orders (supply_pool_id, student_id)",
                "CREATE INDEX IF NOT EXISTS ix_ledger_pool_created "
                "ON escrow_ledger_events (supply_pool_id, created_at)",
                "CREATE INDEX IF NOT EXISTS ix_demand_req_pool_created "
                "ON demand_requests (demand_pool_id, created_at)",
            ):
                await conn.execute(text(ddl))


async def session_dependency(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session
