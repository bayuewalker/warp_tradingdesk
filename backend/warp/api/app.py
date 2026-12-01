"""FastAPI application factory. M0 exposes only health; ingress routes arrive in M1/M2."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from warp import __version__
from warp.core.safety import assert_signals_only
from warp.core.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    assert_signals_only(settings)

    app = FastAPI(title="W.A.R.P API", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def healthz() -> dict[str, object]:
        # Liveness only: no DB or provider dependency in M0.
        return {
            "status": "ok",
            "service": "warp-api",
            "version": __version__,
            "mode": "SIGNALS_ONLY",
            "execution": "DISABLED",
            "database_configured": settings.database_configured,
        }

    dist = settings.FRONTEND_DIST_DIR
    if dist and (Path(dist) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")

    return app
