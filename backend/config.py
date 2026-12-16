"""Application configuration loaded from environment variables / `.env`."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database (Neon / Supabase Postgres in prod; sqlite fallback only if unset locally)
    DATABASE_URL: str = "sqlite+aiosqlite:///./oau_bulkbuy_dev.db"

    # Auth & App URLs
    JWT_SECRET: str = "dev-only-insecure-secret-change-me-in-production-32chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 72
    APP_ENV: str = "development"
    # Optional Google Workspace OAuth Client ID (enables "Continue with OAU Google" for @student.oauife.edu.ng)
    GOOGLE_CLIENT_ID: str = ""
    # Hackathon Judge Sandbox switches (HARD-BLOCKED at startup if live Novac keys are set — P0 #1 / R4!)
    ENABLE_SANDBOX_LOGIN: bool = True
    SANDBOX_SHOW_OTP_HINT: bool = True
    FRONTEND_URL: str = "http://localhost:5173"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # AI Auto-Sorter
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.1-flash-lite"
    AI_SORTER_TIMEOUT_SECONDS: float = 4.5

    # Novac Payment API
    NOVAC_BASE_URL: str = "https://api.novacpayment.com"
    NOVAC_PUBLIC_KEY: str = ""
    NOVAC_SECRET_KEY: str = ""
    NOVAC_AMOUNT_UNIT: Literal["naira", "kobo"] = "naira"
    NOVAC_WEBHOOK_ALLOWED_IP: str = "18.233.137.110"
    NOVAC_WEBHOOK_SECRET: str = ""
    NOVAC_SIMULATE_SETTLEMENT_ON_SANDBOX_LIMIT: bool = False
    USE_MOCK_NOVAC: bool = False

    # Seeding on boot
    AUTO_SEED: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]
        fe = self.FRONTEND_URL.strip().rstrip("/")
        if fe and fe not in origins:
            origins.append(fe)
        return origins

    @property
    def has_real_novac_keys(self) -> bool:
        placeholders = ("replace_me", "your_", "placeholder", "<")
        pk = self.NOVAC_PUBLIC_KEY.strip()
        sk = self.NOVAC_SECRET_KEY.strip()
        if not pk or not sk:
            return False
        if any(m in pk.lower() or m in sk.lower() for m in placeholders):
            return False
        return True

    @property
    def is_live_novac_keys(self) -> bool:
        """Fail-closed live-key detector: explicit live prefixes OR real keys lacking test prefixes."""
        pk = self.NOVAC_PUBLIC_KEY.strip().lower()
        sk = self.NOVAC_SECRET_KEY.strip().lower()
        live_prefixes = ("nc_live", "pk_live_", "sk_live_")
        if pk.startswith(live_prefixes) or sk.startswith(live_prefixes):
            return True
        if self.has_real_novac_keys:
            test_prefixes = ("nc_test", "pk_test_", "sk_test_")
            if not (pk.startswith(test_prefixes) and sk.startswith(test_prefixes)):
                return True
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()
