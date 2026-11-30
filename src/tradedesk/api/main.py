from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from tradedesk.api.read_model import candle_payload, desk_payload, signal_payload
from tradedesk.core.logging import configure_logging, get_logger
from tradedesk.core.models import CandleRow
from tradedesk.core.safety import enforce_execution
from tradedesk.core.settings import Settings
from tradedesk.store import Repository, init_database

log = get_logger("api")
_SHORT_ID = re.compile(r"^[A-Za-z0-9]{8}$")


def _worker_gate(settings: Settings, heartbeat: str, status: str) -> tuple[bool, str]:
    if not settings.expects_worker():
        return True, "not_required"
    if status in {"stopped", "error"}:
        return False, status
    if not heartbeat:
        return False, "missing"
    try:
        seen = datetime.fromisoformat(heartbeat)
    except ValueError:
        return False, "invalid"
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=UTC)
    age = (datetime.now(UTC) - seen).total_seconds()
    if age > settings.worker_stale_seconds:
        return False, "stale"
    return True, "ok"


def create_app(settings: Settings | None = None, factory: sessionmaker[Session] | None = None) -> FastAPI:
    settings = settings or Settings()
    enforce_execution(settings)
    configure_logging(settings.log_level)
    if factory is None:
        _engine, factory = init_database(settings.database_url)
    app = FastAPI(title="Warp Trading Desk", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins(),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        if isinstance(exc, HTTPException):
            detail = exc.detail if isinstance(exc.detail, str | dict) else "error"
            return JSONResponse(status_code=exc.status_code, content={"detail": detail})
        log.error("request_failed", path=request.url.path, error_type=type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "internal error"})

    def sessions() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    def authorized(authorization: str | None = Header(default=None)) -> None:
        token = settings.token()
        if not token or authorization != f"Bearer {token}":
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(session: Session = Depends(sessions)) -> dict[str, object]:
        try:
            session.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 - readiness must report a down database
            log.error("database_unready", error_type=type(exc).__name__)
            raise HTTPException(status_code=503, detail="database unavailable") from exc
        repo = Repository(session)
        heartbeat = repo.state("worker_heartbeat", "")
        worker_status = repo.state("worker_status", "")
        fresh, worker = _worker_gate(settings, heartbeat, worker_status)
        body: dict[str, object] = {
            "status": "ready" if fresh else "unavailable",
            "database": "ok",
            "worker": worker,
            "worker_heartbeat": heartbeat or None,
            "worker_status": worker_status or None,
        }
        if not fresh:
            raise HTTPException(status_code=503, detail=body)
        return body

    @app.get("/api/desk")
    def desk(session: Session = Depends(sessions)) -> dict[str, object]:
        return desk_payload(Repository(session))

    @app.get("/api/signals/{short_id}")
    def signal_detail(short_id: str, session: Session = Depends(sessions)) -> dict[str, object]:
        if _SHORT_ID.fullmatch(short_id) is None:
            raise HTTPException(status_code=400, detail="invalid id")
        repo = Repository(session)
        row = next((item for item in repo.signals() if item.short_id == short_id.upper()), None)
        if row is None:
            raise HTTPException(status_code=404, detail="not found")
        candles = list(session.scalars(
            select(CandleRow).where(CandleRow.symbol == row.symbol, CandleRow.timeframe == row.timeframe)
        ).all())
        payload = signal_payload(row)
        payload["candles"] = [candle_payload(candle) for candle in candles[-180:]]
        return payload

    @app.post("/admin/pause")
    def pause(session: Session = Depends(sessions), _: None = Depends(authorized)) -> dict[str, bool]:
        from tradedesk.core.clock import SystemClock
        Repository(session).set_state("paused", "1", "api", SystemClock().now())
        session.commit()
        return {"paused": True}

    @app.post("/admin/resume")
    def resume(session: Session = Depends(sessions), _: None = Depends(authorized)) -> dict[str, bool]:
        from tradedesk.core.clock import SystemClock
        Repository(session).set_state("paused", "0", "api", SystemClock().now())
        session.commit()
        return {"paused": False}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics(session: Session = Depends(sessions), _: None = Depends(authorized)) -> PlainTextResponse:
        repo = Repository(session)
        cycles = repo.cycles()
        failed = sum(1 for row in repo.notifications() if row.status == "failed")
        body = "\n".join([
            "# HELP tradedesk_cycles Completed cycles.",
            "# TYPE tradedesk_cycles gauge",
            f"tradedesk_cycles {len(cycles)}",
            "# HELP tradedesk_signals Stored signals.",
            "# TYPE tradedesk_signals gauge",
            f"tradedesk_signals {len(repo.signals())}",
            "# HELP tradedesk_outbox_failed Failed notifications.",
            "# TYPE tradedesk_outbox_failed gauge",
            f"tradedesk_outbox_failed {failed}",
            "",
        ])
        return PlainTextResponse(body)

    @app.websocket("/ws/desk")
    async def desk_socket(socket: WebSocket) -> None:
        if socket.query_params.get("token"):
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            raw = await asyncio.wait_for(socket.receive_json(), timeout=5)
        except Exception:  # noqa: BLE001 - a bad handshake closes the socket
            await socket.close(code=1008)
            return
        token = raw.get("token") if isinstance(raw, dict) else None
        expected = settings.token()
        if not isinstance(token, str) or not expected or token != expected:
            await socket.close(code=1008)
            return
        try:
            while True:
                session = factory()
                try:
                    await socket.send_json(desk_payload(Repository(session)))
                finally:
                    session.close()
                await asyncio.sleep(2)
        except Exception:
            await socket.close()

    return app


app = create_app()
