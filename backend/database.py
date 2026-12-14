"""Async SQLAlchemy database setup with hardened Neon/Supabase `asyncpg` URL sanitization (F7, M10)."""

from __future__ import annotations

from typing import Any, AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# libpq / Supabase / Neon query parameters unsupported by asyncpg.connect(**kwargs) (M10)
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
    """Convert any Postgres URL to asyncpg-safe form and extract SSL / PgBouncer connect_args.

    Fixes F7 + M10:
    - Rewrites `postgres://` / `postgresql://` / `postgresql+psycopg2://` -> `postgresql+asyncpg://`.
    - Strips unsupported libpq/pooler params (`sslmode`, `channel_binding`, `pgbouncer`, `sslrootcert`, etc.).
    - Configures `connect_args["ssl"] = "require"` for remote hosts.
    - Disables prepared statement cache (`statement_cache_size=0`) when PgBouncer or port 6543 is used.
    """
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

    connect_args: dict[str, Any] = {}
    filtered_query: list[tuple[str, str]] = []
    explicit_ssl_disable = False
    uses_pgbouncer = parsed.port == 6543

    for key, val in query_pairs:
        low_key = key.lower()
        low_val = val.lower()
        if low_key in {"sslmode", "ssl"}:
            if low_val in {"disable", "false", "0"}:
                explicit_ssl_disable = True
            else:
                connect_args["ssl"] = "require"
        elif low_key == "pgbouncer":
            if low_val in {"true", "1", "yes"}:
                uses_pgbouncer = True
        elif low_key in _UNSUPPORTED_ASYNCPG_PARAMS:
            continue
        else:
            filtered_query.append((key, val))

    hostname = (parsed.hostname or "").lower()
    if not explicit_ssl_disable and hostname not in {"localhost", "127.0.0.1", "::1", ""}:
        connect_args.setdefault("ssl", "require")

    if uses_pgbouncer:
        connect_args["statement_cache_size"] = 0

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
        engine_kwargs["pool_recycle"] = 300  # M10: Neon serverless scale-to-zero resilience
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
    """Create all tables & partial unique indexes idempotently."""
    import backend.models  # noqa: F401 — ensure ORM metadata is registered

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def session_dependency(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session
