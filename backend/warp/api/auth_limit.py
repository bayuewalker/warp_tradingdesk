"""Postgres-backed auth failure limiter (PR-027, §12 rate-limit ingress).

Replaces the in-process FailureLimiter so the limit survives restarts and holds across
machines: every failed attempt is recorded in public.auth_failures, checked in the same
transaction as the verdict, and an AUTH_BLOCK is written to the audit log when a client
is blocked (or a blocked client keeps trying). The table has no RLS policy and no grants
for anon/authenticated, so only the backend role can read or write it.
"""

from __future__ import annotations

import hmac
import threading
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.types.json import Jsonb

MAX_FAILURES = 10
FAILURE_WINDOW_S = 60.0
BLOCK_S = 300.0

_bearer = HTTPBearer(auto_error=False)


def client_key(request: Request) -> str:
    # Fly sets Fly-Client-IP at the edge; fall back to the socket peer.
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "unknown")


def _prune(conn: Any, key: str) -> int:
    """Delete failures outside the window; return the in-window count for this client."""
    conn.execute("delete from public.auth_failures where client_key = %s and failed_at < now() - interval '60 seconds'", (key,))
    row = conn.execute("select count(*) from public.auth_failures where client_key = %s", (key,)).fetchone()
    return int(row[0]) if row is not None else 0


def _check_failed_auth(conn: Any, key: str) -> None:
    """Called on every auth failure: prune, count, record, block when needed."""
    conn.execute("insert into public.auth_failures (client_key) values (%s)", (key,))
    recent = _prune(conn, key)
    if recent >= MAX_FAILURES:
        conn.execute(
            "insert into public.audit_log (actor, action, target, details) values ('admin-api', 'AUTH_BLOCK', %s, %s)",
            (key, Jsonb({"reason": "too many failed bearer attempts", "recent_failures": recent})),
        )
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed attempts")