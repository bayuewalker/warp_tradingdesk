from __future__ import annotations

import asyncio
from collections.abc import Iterator

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session, sessionmaker

from tradedesk.api.read_model import candle_payload, desk_payload, signal_payload
from tradedesk.core.logging import configure_logging
from tradedesk.core.models import CandleRow
from tradedesk.core.settings import Settings
from tradedesk.store import Repository, init_database


def create_app(settings: Settings | None = None, factory: sessionmaker[Session] | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    if factory is None:
        _engine, factory = init_database(settings.database_url)
    app = FastAPI(title="Warp Trading Desk", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.desk_origin, "http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
    def readyz(session: Session = Depends(sessions)) -> dict[str, str]:
        session.connection()
        return {"status": "ready"}

    @app.get("/api/desk")
    def desk(session: Session = Depends(sessions), _: None = Depends(authorized)) -> dict[str, object]:
        return desk_payload(Repository(session))

    @app.get("/api/signals/{short_id}")
    def signal_detail(short_id: str, session: Session = Depends(sessions), _: None = Depends(authorized)) -> dict[str, object]:
        repo = Repository(session)
        row = next((item for item in repo.signals() if item.short_id == short_id), None)
        if row is None:
            raise HTTPException(status_code=404, detail="not found")
        from sqlalchemy import select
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
        token = socket.query_params.get("token", "")
        expected = settings.token()
        if not expected or token != expected:
            await socket.close(code=1008)
            return
        await socket.accept()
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
