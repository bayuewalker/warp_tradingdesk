from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from tradedesk.bot.handlers import dispatch
from tradedesk.core.clock import FrozenClock
from tradedesk.core.settings import Bundle, Settings
from tradedesk.jobs.cycle import run_cycle
from tradedesk.store import Repository, init_database


def _client() -> tuple[TestClient, Repository]:
    _engine, factory = init_database("sqlite:///:memory:")
    session = factory()
    settings = Settings(app_env="local", admin_api_token="test-token", database_url="sqlite:///:memory:")
    from tradedesk.api.main import create_app
    app = create_app(settings, factory)
    return TestClient(app), Repository(session)


def test_project_pages_origin_is_allowed() -> None:
    client, _repo = _client()
    response = client.get("/healthz", headers={"Origin": "https://bayuewalker.github.io"})
    assert response.headers["access-control-allow-origin"] == "https://bayuewalker.github.io"


def test_health_and_desk_round_trip() -> None:
    client, repo = _client()
    assert client.get("/healthz").json()["status"] == "ok"
    empty = client.get("/api/desk")
    assert empty.status_code == 200
    assert empty.json()["signals"] == []
    moment = datetime(2026, 1, 7, 15, 0, 30, tzinfo=UTC)
    from tradedesk.agents.graph import StubAgent
    from tradedesk.cli import _book
    bundle = Bundle()
    book = _book(bundle, "1H", moment)
    run_cycle(
        repo,
        FrozenClock(moment),
        bundle,
        StubAgent(),
        lambda symbol, timeframe, as_of: book[(symbol, timeframe)],
        "1H",
    )
    response = client.get("/api/desk")
    assert response.status_code == 200
    body = response.json()
    assert any(row["symbol"] == "XAU/USD" for row in body["signals"])
    assert "edge" in body["performance"]
    short_id = next(row["short_id"] for row in body["signals"] if row["symbol"] == "XAU/USD")
    detail = client.get(f"/api/signals/{short_id}")
    assert detail.status_code == 200
    assert detail.json()["candles"]
    assert client.post("/admin/pause").status_code == 401
    assert client.get("/metrics").status_code == 401
    paused = client.post("/admin/pause", headers={"Authorization": "Bearer test-token"})
    assert paused.json()["paused"] is True


def test_websocket_rejects_an_unset_production_token() -> None:
    from starlette.websockets import WebSocketDisconnect

    from tradedesk.api.main import create_app

    _engine, factory = init_database("sqlite:///:memory:")
    settings = Settings(app_env="production", admin_api_token="", database_url="sqlite:///:memory:")
    client = TestClient(create_app(settings, factory))
    try:
        with client.websocket_connect("/ws/desk") as socket:
            socket.send_json({"token": ""})
            socket.receive_text()
        rejected = False
    except WebSocketDisconnect:
        rejected = True
    assert rejected
    try:
        with client.websocket_connect("/ws/desk?token=secret") as socket:
            socket.receive_text()
        query_rejected = False
    except WebSocketDisconnect:
        query_rejected = True
    assert query_rejected

    allowed = Settings(app_env="production", admin_api_token="secret", database_url="sqlite:///:memory:")
    client = TestClient(create_app(allowed, factory))
    with client.websocket_connect("/ws/desk") as socket:
        socket.send_json({"token": "secret"})
        payload = socket.receive_json()
    assert "signals" in payload
    _engine, factory = init_database("sqlite:///:memory:")
    session = factory()
    repo = Repository(session)
    settings = Settings(
        telegram_allowed_user_ids="7,9",
        telegram_admin_ids="9",
        app_env="test",
    )
    now = datetime(2026, 1, 7, tzinfo=UTC)
    assert dispatch("/signals", 3, repo, settings, now) is None
    assert dispatch("/pause", 7, repo, settings, now) is None
    assert "paused" in (dispatch("/pause", 9, repo, settings, now) or "")
    assert repo.state("paused") == "1"
    assert dispatch("/start", 7, repo, settings, now) is not None
