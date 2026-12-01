"""psycopg 3 connections to Supabase Postgres (§3). Never logs the DSN (§12)."""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

from warp.core.settings import Settings

APPLICATION_NAME = "warp"
CONNECT_TIMEOUT_S = 5
STATEMENT_TIMEOUT_MS = 15_000


class DatabaseNotConfiguredError(RuntimeError):
    """DATABASE_URL is not set."""


def dsn(settings: Settings) -> str:
    if not settings.database_configured or settings.DATABASE_URL is None:
        raise DatabaseNotConfiguredError("DATABASE_URL is not configured")
    return settings.DATABASE_URL.get_secret_value()


LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def tls_kwargs(conninfo: str) -> dict[str, Any]:
    """Require TLS for any network host unless the DSN sets sslmode explicitly (§11: TLS to managed Postgres)."""
    params = conninfo_to_dict(conninfo)
    host = str(params.get("host") or "")
    if "sslmode" in params or not host or host.startswith("/") or host in LOCAL_HOSTS:
        return {}
    return {"sslmode": "require"}


def connect_kwargs(group: str) -> dict[str, Any]:
    # prepare_threshold=None keeps us compatible with Supabase's transaction pooler (no server-side prepares).
    return {
        "connect_timeout": CONNECT_TIMEOUT_S,
        "application_name": f"{APPLICATION_NAME}-{group}",
        "prepare_threshold": None,
        "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
    }


def connect(settings: Settings, group: str = "app", *, autocommit: bool = False) -> psycopg.Connection[Any]:
    conninfo = dsn(settings)
    return psycopg.connect(conninfo, autocommit=autocommit, **connect_kwargs(group), **tls_kwargs(conninfo))
