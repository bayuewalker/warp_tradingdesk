from __future__ import annotations

from urllib.parse import urlparse

from tradedesk.core.settings import Settings


def _supabase_postgres(url: str) -> bool:
    if not url.startswith("postgresql"):
        return False
    host = (urlparse(url).hostname or "").lower()
    return host.endswith(".supabase.co") or host.endswith(".pooler.supabase.com") or host.endswith(".supabase.com")


def execution_errors(settings: Settings) -> list[str]:
    """Live broker routes stay off. These names are checks, not secret values."""
    errors: list[str] = []
    if settings.live_execution_enabled:
        errors.append("LIVE_EXECUTION_ENABLED must stay false")
    if settings.mt5_execution_enabled:
        errors.append("MT5_EXECUTION_ENABLED must stay false")
    if settings.threecommas_execution_enabled:
        errors.append("THREECOMMAS_EXECUTION_ENABLED must stay false")
    if not settings.paper_trading_enabled:
        errors.append("PAPER_TRADING_ENABLED must stay true")
    return errors


def production_errors(settings: Settings) -> list[str]:
    errors = execution_errors(settings)
    if settings.app_env != "production":
        return errors
    if settings.agent_backend != "graph":
        errors.append("AGENT_BACKEND must be graph in production")
    if not settings.nvidia_api_key:
        errors.append("NVIDIA_API_KEY is required in production")
    if not settings.openrouter_api_key:
        errors.append("OPENROUTER_API_KEY is required in production")
    if not settings.admin_api_token:
        errors.append("ADMIN_API_TOKEN is required in production")
    if not _supabase_postgres(settings.database_url):
        errors.append("DATABASE_URL must be a Supabase Postgres URL in production")
    if not settings.redis_url:
        errors.append("REDIS_URL is required in production")
    return errors


def enforce_execution(settings: Settings) -> None:
    errors = execution_errors(settings)
    if errors:
        raise RuntimeError("; ".join(errors))


def enforce_worker(settings: Settings) -> None:
    errors = production_errors(settings)
    if errors:
        raise RuntimeError("; ".join(errors))
