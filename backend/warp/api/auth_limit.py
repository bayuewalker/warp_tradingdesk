"""Postgres-backed auth failure limiter + admin bearer auth (PR-027, §12 "rate-limit ingress").

Every failed bearer attempt is recorded in public.auth_failures, so the block holds across
api machines and restarts (ADR-003: Postgres is the coordination point). A client crossing
MAX_FAILURES inside the 60 s window is blocked fail-closed: the very attempt that crosses the
threshold is refused with 429, and one AUTH_BLOCK row goes to the append-only audit_log.
Repeated attempts from an already-blocked client are refused without further writes (no audit
flooding: audit_log is append-only and triggers desk NOTIFY refreshes).

Token rotation: while ADMIN_API_TOKEN_PREVIOUS is set, the previous token still authenticates
(the dependency returns ``admin:rotated``) so operators can rotate with zero downtime, then
unset the variable.

Correctness rule: all limiter writes must commit before any HTTP error is raised. Raising
inside the pool.connection() block would roll the transaction back and the block would never
persist. The error is raised after the block exits.
"""

from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.types.json import Jsonb

from warp.core.settings import Settings

MAX_FAILURES = 10
FAILURE_WINDOW_S = 60.0  # keep in sync with the interval literal in _prune_count

_bearer = HTTPBearer(auto_error=False)

_OK = "ok"
_ROTATED = "rotated"
_BLOCKED = "blocked"
_BAD = "bad"


def client_key(request: Request) -> str:
    # Fly sets Fly-Client-IP at the edge; fall back to the socket peer.
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "unknown")


def _prune_count(conn: Any, key: str) -> int:
    """Drop failures older than the window (all clients; the table stays tiny) and count this client's."""
    conn.execute("delete from public.auth_failures where failed_at < now() - interval '60 seconds'")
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
    verdict = _BAD
    try:
        with pool.connection() as conn:
            if _prune_count(conn, key) >= MAX_FAILURES:
                verdict = _BLOCKED
            elif supplied and hmac.compare_digest(supplied, current):
                verdict = _OK
            elif supplied and prev_value and hmac.compare_digest(supplied, prev_value):
                verdict = _ROTATED
            else:
                conn.execute("insert into public.auth_failures (client_key) values (%s)", (key,))
                if _prune_count(conn, key) >= MAX_FAILURES:
                    conn.execute(
                        "insert into public.audit_log (actor, action, target, details) "
                        "values ('admin-api', 'AUTH_BLOCK', %s, %s)",
                        (key, Jsonb({"reason": "too many failed bearer attempts", "window_s": FAILURE_WINDOW_S})),
                    )
                    verdict = _BLOCKED
    except Exception:
        # Fail closed (§12): without the limiter store we cannot safely grant admin access.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "auth temporarily unavailable") from None
    if verdict == _OK:
        return "admin"
    if verdict == _ROTATED:
        return "admin:rotated"
    if verdict == _BLOCKED:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed attempts")
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED, "invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"}
    )


AdminDep = Annotated[str, Depends(require_admin)]