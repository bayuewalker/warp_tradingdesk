"""Postgres-backed auth failure limiter + admin bearer auth (PR-027, §12 rate-limit ingress).

Replaces the in-process FailureLimiter so the limit survives restarts and holds across
machines: every failed attempt is recorded in public.auth_failures, and an AUTH_BLOCK row
is written to the append-only audit_log when a client crosses the failure threshold.
Token rotation is supported: while ADMIN_API_TOKEN_PREVIOUS is set, the previous token
keeps working (recorded as such in the audit details) so operators can rotate without
downtime, then unset it.

The auth_failures table has RLS enabled with no policy and no anon/authenticated grants,
so only the backend owner role can read or write it (§12 least privilege).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.types.json import Jsonb

from warp.core.settings import Settings

MAX_FAILURES = 10
FAILURE_WINDOW_S = 60.0

_bearer = HTTPBearer(auto_error=False)


def client_key(request: Request) -> str:
    # Fly sets Fly-Client-IP at the edge; fall back to the socket peer.
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "unknown")


def _prune_count(conn: Any, key: str) -> int:
    """Delete failures outside the 60 s window; return the remaining in-window count."""
    conn.execute(
        "delete from public.auth_failures where client_key = %s and failed_at < now() - interval '60 seconds'",
        (key,),
    )
    row = conn.execute("select count(*) from public.auth_failures where client_key = %s", (key,)).fetchone()
    return int(row[0]) if row is not None else 0


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    settings: Settings = request.app.state.settings
    if settings.ADMIN_API_TOKEN is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "admin API disabled: ADMIN_API_TOKEN not set")
    pool: Any = request.app.state.pool
    if pool is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database not configured")
    key = client_key(request)
    supplied = credentials.credentials.encode() if credentials and credentials.scheme.lower() == "bearer" else b""
    current = settings.ADMIN_API_TOKEN.get_secret_value().encode()
    previous = settings.ADMIN_API_TOKEN_PREVIOUS
    prev_value = previous.get_secret_value().encode() if previous is not None else b""
    with pool.connection() as conn:
        in_window = _prune_count(conn, key)
        if in_window >= MAX_FAILURES:
            conn.execute(
                "insert into public.audit_log (actor, action, target, details) "
                "values ('admin-api', 'AUTH_BLOCK', %s, %s)",
                (key, Jsonb({"reason": "blocked client attempted admin route", "in_window_failures": in_window})),
            )
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed attempts")
        if supplied and _hmac_eq(supplied, current):
            return "admin"
        if supplied and prev_value and _hmac_eq(supplied, prev_value):
            return "admin:rotated"
        conn.execute("insert into public.auth_failures (client_key) values (%s)", (key,))
        remaining = _prune_count(conn, key)
        if remaining >= MAX_FAILURES:
            conn.execute(
                "insert into public.audit_log (actor, action, target, details) "
                "values ('admin-api', 'AUTH_BLOCK', %s, %s)",
                (key, Jsonb({"reason": "too many failed bearer attempts", "in_window_failures": remaining})),
            )
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed attempts")
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED, "invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"}
    )


def _hmac_eq(supplied: bytes, expected: bytes) -> bool:
    import hmac

    return hmac.compare_digest(supplied, expected)


AdminDep = Annotated[str, Depends(require_admin)]