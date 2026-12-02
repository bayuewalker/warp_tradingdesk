"""Typed runtime settings using the Blueprint §17 environment names (minus REDIS_URL, ADR-003)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_PREFIX = "<"
ADMIN_TOKEN_MIN_LEN = 32


class Settings(BaseSettings):
    """Process settings. Secrets are ``SecretStr`` so they never render in reprs or logs."""

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=True,
        extra="ignore",
        frozen=True,
    )

    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Optional in M0: the API boots without a database (M1 PR-005 wires it).
    DATABASE_URL: SecretStr | None = None

    NVIDIA_API_KEY: SecretStr | None = None
    NVIDIA_BASE_URL: str | None = None
    NVIDIA_MODEL_DEFAULT: str | None = None
    OPENROUTER_API_KEY: SecretStr | None = None
    OPENROUTER_MODEL_DEFAULT: str | None = None

    # M2 pipeline switches (both default off so tests and local runs never touch the network or Telegram).
    PIPELINE_ENABLED: bool = False
    TELEGRAM_DELIVERY_ENABLED: bool = False
    # api: LISTEN for desk-table NOTIFY and push SSE to the dashboard (falls back to polling when off).
    REALTIME_LISTEN_ENABLED: bool = True
    # LLM budget caps (ADR-009). OpenRouter is the paid fallback (account credit limit 50): hard daily caps.
    LLM_NVIDIA_DAILY_CALLS: int = 600
    LLM_OPENROUTER_DAILY_CALLS: int = 50
    LLM_OPENROUTER_DAILY_TOKENS: int = 150_000
    LLM_MAX_ANALYSES_PER_HOUR: int = 8

    TELEGRAM_BOT_TOKEN: SecretStr | None = None
    TELEGRAM_ALLOWED_CHAT_IDS: str | None = None

    TRADINGVIEW_WEBHOOK_SECRET: SecretStr | None = None

    # Deriv (ADR-008): optional and intentionally UNUSED. M2 reads XAU/FX candles from the unauthenticated public
    # WebSocket only; the token sees a REAL account and must never be sent (see warp.market.deriv).
    DERIV_API_TOKEN: SecretStr | None = None
    DERIV_APP_ID: str | None = None

    # Execution flags: every one must stay false in the signals-only MVP (ADR-005).
    PAPER_TRADING_ENABLED: bool = False
    LIVE_EXECUTION_ENABLED: bool = False
    MT5_EXECUTION_ENABLED: bool = False
    THREECOMMAS_EXECUTION_ENABLED: bool = False

    # Bearer token for /api/v1/admin/* (§12 least privilege). Admin routes are disabled (503) while unset.
    ADMIN_API_TOKEN: SecretStr | None = None
    # PR-027 rotation: while set, the previous admin token is still accepted (no-downtime rotation).
    ADMIN_API_TOKEN_PREVIOUS: SecretStr | None = None

    # Non-secret: directory holding the built dashboard shell, served by the api when present.
    FRONTEND_DIST_DIR: str | None = None

    @property
    def model_ids_verified(self) -> bool:
        """False until both default model ids are set to non-placeholder values (ADR-006)."""
        ids = (self.NVIDIA_MODEL_DEFAULT, self.OPENROUTER_MODEL_DEFAULT)
        return all(i is not None and i.strip() != "" and not i.startswith(PLACEHOLDER_PREFIX) for i in ids)

    @field_validator("ADMIN_API_TOKEN", "ADMIN_API_TOKEN_PREVIOUS")
    @classmethod
    def _admin_token_strength(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < ADMIN_TOKEN_MIN_LEN:
            raise ValueError(f"admin tokens must be at least {ADMIN_TOKEN_MIN_LEN} characters")
        return value

    @property
    def admin_enabled(self) -> bool:
        return self.ADMIN_API_TOKEN is not None

    @property
    def database_configured(self) -> bool:
        return self.DATABASE_URL is not None and self.DATABASE_URL.get_secret_value().strip() != ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()