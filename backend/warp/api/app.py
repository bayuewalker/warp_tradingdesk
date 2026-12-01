"""FastAPI application factory: health, readiness (real DB round-trip), versioned API and the dashboard shell."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from warp import __version__
from warp.api.db import database_check, make_pool
from warp.api.routes import router
from warp.api.stream import ChangeHub, PgListener
from warp.core.safety import assert_signals_only
from warp.core.settings import Settings, get_settings

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'"
    ),
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    assert_signals_only(settings)
    pool = make_pool(settings)
    hub = ChangeHub() if pool is not None else None
    listener = PgListener(settings, hub) if hub is not None and settings.REALTIME_LISTEN_ENABLED else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if pool is not None:
            pool.open(wait=False)
        if listener is not None:
            listener.start()
        try:
            yield
        finally:
            if listener is not None:
                listener.stop()
            if pool is not None:
                pool.close()

    app = FastAPI(
        title="W.A.R.P API", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.settings = settings
    app.state.pool = pool
    app.state.hub = hub

    @app.middleware("http")
    async def headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request_id = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        return response

    @app.get("/healthz")
    def healthz() -> dict[str, object]:
        # Liveness only (Fly http_service check): no DB dependency so a DB outage never restarts the api.
        return {
            "status": "ok",
            "service": "warp-api",
            "version": __version__,
            "mode": "SIGNALS_ONLY",
            "execution": "DISABLED",
            "database_configured": settings.database_configured,
        }

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        db = database_check(pool)
        ready = db["status"] == "ok"
        body = {"status": "ready" if ready else "not_ready", "version": __version__, "database": db}
        return JSONResponse(body, status_code=200 if ready else 503)

    app.include_router(router)

    dist = settings.FRONTEND_DIST_DIR
    if dist and (Path(dist) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")

    return app