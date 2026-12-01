"""Dashboard read model + realtime push (M5): real rows only, no secrets/chat ids, NOTIFY -> SSE."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_pipeline import _published, _settings, _tg

from warp.api.app import create_app
from warp.api.stream import ChangeHub, event_stream
from warp.core.settings import Settings
from warp.delivery import telegram

Conn = psycopg.Connection[Any]


def _client(db_dsn: str, **kw: Any) -> TestClient:
    kw.setdefault("REALTIME_LISTEN_ENABLED", False)
    return TestClient(create_app(Settings(DATABASE_URL=db_dsn, **kw)))  # type: ignore[arg-type]


def test_desk_snapshot_empty_database_has_no_invented_data(db_dsn: str) -> None:
    with _client(db_dsn) as c:
        body = c.get("/api/v1/desk").json()
    assert body["mode"] == "SIGNALS_ONLY"
    for key in ("candidates", "signals", "agents", "trace", "providers", "outbox", "decisions", "rejections"):
        assert body[key] == [], key
    assert len(body["markets"]) == 7
    assert all(m["snapshot"] is None for m in body["markets"])
    assert body["counts"]["signals_total"] == 0
    assert body["kill_switch"]["enabled"] is False
    assert body["flags"]["LIVE_EXECUTION_ENABLED"] is False
    assert body["realtime"] == {"listening": False, "seq": 0}


def test_desk_snapshot_and_signal_detail_reflect_pipeline_rows(db: Conn, db_dsn: str) -> None:
    _, oid = _published(db)
    s = _settings(TELEGRAM_DELIVERY_ENABLED=True, TELEGRAM_BOT_TOKEN="123:abc")
    assert telegram.deliver(db, oid, s, _tg([])) == "SENT"
    with _client(db_dsn, TELEGRAM_ALLOWED_CHAT_IDS="-1002105724508") as c:
        body = c.get("/api/v1/desk").json()
        raw = json.dumps(body)
        assert "-1002105724508" not in raw  # chat ids never leave the server
        assert "123:abc" not in raw
        sig = body["signals"][0]
        assert sig["state"] == "PUBLISHED"
        assert sig["instrument"] == "XAUUSD"
        assert body["counts"]["published_total"] == 1
        assert body["outbox"][0]["status"] == "SENT"
        assert body["outbox"][0]["provider_message_id"] == "4242"
        assert {a["agent"] for a in body["agents"]} >= {"VANTAGE", "ATLAS", "AEGIS", "COMMANDER"}
        assert body["trace"]
        assert body["decisions"][0]["verdict"] == "APPROVED"
        assert body["telegram"] == {"configured": False, "chats": 1, "min_interval_s": 5.0, "max_per_hour": 12}
        assert any(t["kind"] == "signal" for t in body["timeline"])
        xau = next(m for m in body["markets"] if m["symbol"] == "XAUUSD")
        assert xau["snapshot"]["last_price"] > 0

        d = c.get(f"/api/v1/signals/{sig['signal_id']}").json()
        assert [e["to_state"] for e in d["events"]][-1] == "PUBLISHED"
        assert d["decision"]["verdict"] == "APPROVED"
        assert "XAUUSD" in d["outbox"][0]["text"]
        assert "-1002105724508" not in json.dumps(d)
        assert c.get(f"/api/v1/signals/{uuid.uuid4()}").status_code == 404

        cd = c.get("/api/v1/candles/XAUUSD?limit=50").json()
        assert len(cd["candles"]) == 50
        assert cd["candles"][0][0] < cd["candles"][-1][0]
        assert c.get("/api/v1/candles/xau-usd").status_code == 422


def test_desk_routes_need_a_database() -> None:
    with TestClient(create_app(Settings())) as c:
        assert c.get("/api/v1/desk").status_code == 503
        assert c.get("/api/v1/stream").status_code == 503


def test_listener_receives_notify_from_desk_tables(db: Conn, db_dsn: str) -> None:
    app = create_app(Settings(DATABASE_URL=db_dsn))  # type: ignore[arg-type]
    seen: list[str] = []
    with TestClient(app):
        hub: ChangeHub = app.state.hub
        hub.publish = seen.append  # type: ignore[method-assign]
        deadline = time.time() + 10
        while not hub.listening and time.time() < deadline:
            time.sleep(0.05)
        assert hub.listening
        db.execute("insert into audit_log (actor, action) values ('test', 'PING')")
        while "audit_log" not in seen and time.time() < deadline:
            time.sleep(0.05)
    assert "audit_log" in seen


def test_event_stream_debounces_changes_and_pings() -> None:
    async def run() -> list[str]:
        hub = ChangeHub()
        q = hub.subscribe()
        assert q is not None
        out: list[str] = []
        calls = {"n": 0}

        async def disconnected() -> bool:
            calls["n"] += 1
            return calls["n"] > 3

        gen = event_stream(hub, q, disconnected, ping_s=0.01, max_events=1)
        out.append(await gen.__anext__())  # hello
        out.append(await gen.__anext__())  # ping (nothing queued)
        hub.publish("signals")
        hub.publish("signal_events")
        hub.publish("signals")
        await asyncio.sleep(0)
        out.append(await gen.__anext__())
        with pytest.raises(StopAsyncIteration):
            await gen.__anext__()
        assert hub.subscribers == 0
        return out

    hello, ping, change = asyncio.run(run())
    assert hello.startswith("retry: 3000\nevent: hello")
    assert ping.startswith(": ping")
    assert "event: status" in ping
    data = json.loads(change.split("data: ", 1)[1])
    assert data == {"tables": ["signal_events", "signals"], "seq": 3}


def test_hub_caps_subscribers(monkeypatch: pytest.MonkeyPatch) -> None:
    from warp.api import stream

    monkeypatch.setattr(stream, "MAX_SUBSCRIBERS", 2)

    async def run() -> None:
        hub = ChangeHub()
        a, b = hub.subscribe(), hub.subscribe()
        assert a is not None
        assert b is not None
        assert hub.subscribe() is None
        hub.unsubscribe(a)
        assert hub.subscribe() is not None

    asyncio.run(run())


def test_table_payload_parsing() -> None:
    from warp.api.stream import _table

    assert _table('{"t":"signals","op":"INSERT"}') == "signals"
    assert _table("not json") == "unknown"


def test_admin_scan_queues_one_screen_job(db: Conn, db_dsn: str) -> None:
    token = "t" * 40
    with _client(db_dsn, ADMIN_API_TOKEN=token) as c:
        assert c.post("/api/v1/admin/scan").status_code == 401
        h = {"Authorization": f"Bearer {token}"}
        assert c.post("/api/v1/admin/scan", headers=h).json()["queued"] is True
        second = c.post("/api/v1/admin/scan", headers=h).json()
    rows = db.execute("select job_type from jobs").fetchall()
    assert [r[0] for r in rows] == ["SCREEN_UNIVERSE"]
    assert second["idempotency_key"].startswith("manual-screen:")
