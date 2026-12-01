"""Admin bearer-token auth with constant-time comparison and a per-client failure limiter (§12)."""

from __future__ import annotations

import hmac
import threading
import time
from collections import deque
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from warp.core.settings import Settings

MAX_FAILURES = 10
FAILURE_WINDOW_S = 60.0

_bearer = HTTPBearer(auto_error=False)


class FailureLimiter:
    """Blocks a client after MAX_FAILURES bad tokens inside FAILURE_WINDOW_S (in-process; one api machine in M1)."""

    def __init__(self, max_failures: int = MAX_FAILURES, window_s: float = FAILURE_WINDOW_S) -> None:
        self.max_failures = max_failures
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] > self.window_s:
            hits.popleft()
        return hits

    def blocked(self, key: str, now: float | None = None) -> bool:
        with self._lock:
            return len(self._prune(key, now if now is not None else time.monotonic())) >= self.max_failures

    def record(self, key: str, now: float | None = None) -> None:
        with self._lock:
            ts = now if now is not None else time.monotonic()
            self._prune(key, ts).append(ts)


def client_key(request: Request) -> str:
    # Fly sets Fly-Client-IP at the edge; fall back to the socket peer.
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "unknown")


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    settings: Settings = request.app.state.settings
    limiter: FailureLimiter = request.app.state.auth_limiter
    if settings.ADMIN_API_TOKEN is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "admin API disabled: ADMIN_API_TOKEN not set")
    key = client_key(request)
    if limiter.blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed attempts")
    expected = settings.ADMIN_API_TOKEN.get_secret_value().encode()
    supplied = credentials.credentials.encode() if credentials and credentials.scheme.lower() == "bearer" else b""
    if not supplied or not hmac.compare_digest(supplied, expected):
        limiter.record(key)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"}
        )
    return "admin"


AdminDep = Annotated[str, Depends(require_admin)]
