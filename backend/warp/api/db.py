"""Connection pool for the api process and the readiness round-trip (§11 health checks)."""

from __future__ import annotations

import time
from typing import Any

from psycopg_pool import ConnectionPool

from warp.core.settings import Settings
from warp.db.connection import connect_kwargs, dsn, tls_kwargs
from warp.db.migrate import discover

POOL_MAX = 4
POOL_TIMEOUT_S = 5.0


def make_pool(settings: Settings) -> ConnectionPool[Any] | None:
    if not settings.database_configured:
        return None
    conninfo = dsn(settings)
    return ConnectionPool(
        conninfo,
        kwargs={**connect_kwargs("web"), **tls_kwargs(conninfo)},
        min_size=1,
        max_size=POOL_MAX,
        timeout=POOL_TIMEOUT_S,
        open=False,
        name="warp-web",
    )


def expected_schema_version() -> int:
    return max((m.version for m in discover()), default=0)


def database_check(pool: ConnectionPool[Any] | None) -> dict[str, Any]:
    """Real round-trip: server time + applied schema version. Never includes the DSN or error internals."""
    if pool is None:
        return {"status": "not_configured"}
    expected = expected_schema_version()
    started = time.perf_counter()
    try:
        with pool.connection(timeout=POOL_TIMEOUT_S) as conn:
            row = conn.execute(
                "select now(), (select coalesce(max(version), 0) from public.warp_schema_migrations)"
            ).fetchone()
    except Exception as exc:  # health must report, not raise
        return {"status": "error", "error": type(exc).__name__}
    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    if row is None:
        return {"status": "error", "error": "EmptyResult"}
    applied = int(row[1])
    return {
        "status": "ok" if applied >= expected else "schema_behind",
        "latency_ms": latency_ms,
        "server_time": row[0].isoformat(),
        "schema_version": applied,
        "expected_schema_version": expected,
    }
