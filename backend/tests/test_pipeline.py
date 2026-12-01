"""M2 pipeline integration tests on local Postgres: screening -> COMMANDER graph -> Risk Engine -> outbox -> Telegram.
No network: vendors and LLM providers are scripted doubles; Telegram is an httpx MockTransport."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
from pipeline_fakes import FakeMarket, ScriptedClient, downtrend, uptrend

from warp.contracts.agents import Provider
from warp.contracts.jobs import JobType
from warp.core.settings import Settings
from warp.delivery import telegram
from warp.market import registry
from warp.market.service import persist
from warp.market.tradingview import ScannerError, ScanRow
from warp.providers.llm import Router
from warp.queue.postgres import ClaimedJob
from warp.runtime.pipeline import Pipeline

Conn = psycopg.Connection[Any]
XAU = registry.get("XAUUSD")
BTC = registry.get("BTCUSDT")
BULL_SCAN = ScanRow(recommend_all=0.6, recommend_ma=0.8, rsi=58.0, adx=28.0, close=1.0, change_pct=0.3)


class FakeScanner:
    def __init__(self, rows: dict[str, ScanRow] | None = None, fail: bool = False) -> None:
        self.rows = rows or {}
        self.fail = fail

    def scan(self, instruments: list[Any]) -> dict[str, ScanRow]:
        if self.fail:
            raise ScannerError("scanner HTTP 503")
        return self.rows


def _settings(**kw: Any) -> Settings:
    base: dict[str, Any] = {"TELEGRAM_ALLOWED_CHAT_IDS": "-1002105724508"}
    base.update(kw)
    return Settings(**base)


def _job(job_type: JobType, entity: uuid.UUID | None = None) -> ClaimedJob:
    return ClaimedJob(
        uuid.uuid4(), job_type, "SCHEDULE_TICK", entity or uuid.uuid4(), "k" * 10, 1, 2, datetime.now(UTC), {}, {}
    )


def _pipeline(
    series: dict[str, Any], clients: list[Any], scan: FakeScanner | None = None, settings: Settings | None = None
) -> Pipeline:
    s = settings or _settings()
    return Pipeline(
        s,
        market=FakeMarket(series, registry.BY_SYMBOL),  # type: ignore[arg-type]
        scanner=scan or FakeScanner({"XAUUSD": BULL_SCAN}),  # type: ignore[arg-type]
        router_factory=lambda conn: Router(clients, s, conn),
    )


def _signal(db: Conn) -> tuple[uuid.UUID, str]:
    row = db.execute("select signal_id, state from signals order by created_at desc limit 1").fetchone()
    assert row is not None
    return row[0], row[1]


def _screen_and_analyze(db: Conn, p: Pipeline) -> tuple[uuid.UUID, str]:
    p.screen(db, _job(JobType.SCREEN_UNIVERSE))
    sid, state = _signal(db)
    assert state == "DETECTED"
    p.analyze(db, _job(JobType.ANALYZE_CANDIDATE, sid))
    return _signal(db)


def test_screen_creates_candidates_and_gated_signal(db: Conn) -> None:
    p = _pipeline({"XAUUSD": uptrend(), "BTCUSDT": uptrend(base=50000)}, [ScriptedClient(Provider.NVIDIA)])
    p.screen(db, _job(JobType.SCREEN_UNIVERSE))
    events = db.execute("select symbol, raw_payload from candidate_events order by symbol").fetchall()
    gates = {s: r["gate"] for s, r in events}
    assert gates == {"BTCUSDT": "BELOW_THRESHOLD", "XAUUSD": "PASSED"}  # BTC has no scanner support
    assert db.execute("select count(*) from signals").fetchone() == (1,)
    assert db.execute("select count(*) from jobs where job_type = 'ANALYZE_CANDIDATE'").fetchone() == (1,)
    snap = db.execute("select screen, session_open from market_snapshots where symbol = 'XAUUSD'").fetchone()
    assert snap is not None
    assert snap[0]["score"] >= 65
    assert snap[1] is True
    assert db.execute("select count(*) from candles where symbol = 'XAUUSD'").fetchone() == (300,)
    # same closed bar again: dedupe, no second signal
    p.screen(db, _job(JobType.SCREEN_UNIVERSE))
    assert db.execute("select count(*) from signals").fetchone() == (1,)


def test_scanner_outage_falls_back_to_candles_only(db: Conn) -> None:
    p = _pipeline({"XAUUSD": uptrend()}, [ScriptedClient(Provider.NVIDIA)], FakeScanner(fail=True))
    p.screen(db, _job(JobType.SCREEN_UNIVERSE))
    row = db.execute("select raw_payload from candidate_events").fetchone()
    assert row is not None
    assert row[0]["gate"] == "BELOW_THRESHOLD"  # EMA stack alone cannot pass the gate


def test_full_cycle_publishes_and_queues_telegram(db: Conn) -> None:
    nv = ScriptedClient(Provider.NVIDIA)
    p = _pipeline({"XAUUSD": uptrend()}, [nv])
    sid, state = _screen_and_analyze(db, p)
    assert state == "PUBLISHED", db.execute("select reason from signal_events order by id").fetchall()
    events = [
        r[0]
        for r in db.execute(
            "select to_state from signal_events where signal_id = %s order by sequence", (sid,)
        ).fetchall()
    ]
    assert events == ["ANALYZING", "VALIDATING", "APPROVED", "PUBLISHED"]
    agents = {r[0]: r[1] for r in db.execute("select agent, provider from agent_runs").fetchall()}
    assert agents == {
        "ORACLE": "NONE",
        "VANTAGE": "NVIDIA",
        "ATLAS": "NVIDIA",
        "QUANT": "NONE",
        "SENTINEL": "NONE",
        "AEGIS": "NVIDIA",
        "COMMANDER": "NONE",
    }
    sig = db.execute("select side, stop_loss, take_profits, risk_reward, rank from signals").fetchone()
    assert sig is not None
    assert sig[0] == "LONG"
    assert sig[3][0] >= 2
    dec = db.execute("select verdict, reason_codes from risk_decisions").fetchone()
    assert dec == ("APPROVED", [])
    ob = db.execute("select status, payload from outbox_messages").fetchone()
    assert ob is not None
    assert ob[0] == "PENDING"
    assert ob[1]["mode"] == "SIGNALS_ONLY"
    assert db.execute("select count(*) from jobs where job_type = 'DELIVER_OUTBOX'").fetchone() == (1,)
    # retried job is a no-op (idempotent graph)
    p.analyze(db, _job(JobType.ANALYZE_CANDIDATE, sid))
    assert db.execute("select count(*) from agent_runs").fetchone() == (7,)


def test_short_side_from_downtrend(db: Conn) -> None:
    bear = ScanRow(-0.6, -0.8, 42.0, 28.0, 1.0, -0.3)
    short = {"recommendation": "SHORT", "confidence": 72, "summary": "Bearish structure holds."}
    nv = ScriptedClient(Provider.NVIDIA, {"VANTAGE": short, "ATLAS": short, "AEGIS": short})
    p = _pipeline({"XAUUSD": downtrend()}, [nv], FakeScanner({"XAUUSD": bear}))
    _, state = _screen_and_analyze(db, p)
    assert state == "PUBLISHED"
    assert db.execute("select side from signals").fetchone() == ("SHORT",)


def test_aegis_wait_is_rejected_for_disagreement(db: Conn) -> None:
    nv = ScriptedClient(
        Provider.NVIDIA, {"AEGIS": {"recommendation": "WAIT", "confidence": 40, "summary": "Mixed evidence, wait."}}
    )
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, [nv]))
    assert state == "REJECTED"
    codes = db.execute("select reason_codes from risk_decisions").fetchone()
    assert codes is not None
    assert "AGENT_DISAGREEMENT" in codes[0]
    assert db.execute("select count(*) from outbox_messages").fetchone() == (0,)


def test_low_rr_is_rejected(db: Conn) -> None:
    # deep pullback: target (72-bar high) is close relative to the stop -> R:R < 2
    series = uptrend(pullback=4)
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": series}, [ScriptedClient(Provider.NVIDIA)]))
    codes = db.execute("select reason_codes, risk_reward from risk_decisions").fetchone()
    assert codes is not None
    assert state == "REJECTED"
    assert "RR_BELOW_MIN" in codes[0]
    assert codes[1][0] < 2


def test_kill_switch_rejects(db: Conn) -> None:
    db.execute("update system_controls set enabled = true where key = 'PUBLICATION_KILL_SWITCH'")
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, [ScriptedClient(Provider.NVIDIA)]))
    assert state == "REJECTED"
    codes = db.execute("select reason_codes from risk_decisions").fetchone()
    assert codes is not None
    assert "KILL_SWITCH_ACTIVE" in codes[0]


def test_nvidia_down_falls_back_to_openrouter(db: Conn) -> None:
    nv, orr = ScriptedClient(Provider.NVIDIA, fail=True), ScriptedClient(Provider.OPENROUTER)
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, [nv, orr]))
    assert state == "PUBLISHED"
    rows = db.execute(
        "select provider, fallback_used, fallback_reason from agent_runs where provider <> 'NONE'"
    ).fetchall()
    assert {r[0] for r in rows} == {"OPENROUTER"}
    assert all(r[1] and "503" in r[2] for r in rows)


def test_all_providers_down_fails_closed(db: Conn) -> None:
    clients = [ScriptedClient(Provider.NVIDIA, fail=True), ScriptedClient(Provider.OPENROUTER, fail=True)]
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, clients))
    assert state == "EXPIRED"
    assert db.execute("select stop_loss from signals").fetchone() == (None,)
    failed = db.execute("select count(*) from agent_runs where status = 'FAILED'").fetchone()
    assert failed == (3,)


def test_invalid_model_json_is_never_coerced(db: Conn) -> None:
    bad = ScriptedClient(Provider.NVIDIA, {"VANTAGE": "I think gold goes up!", "ATLAS": {"recommendation": "UP"}})
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, [bad]))
    assert state == "EXPIRED"


def test_openrouter_daily_cap_is_enforced(db: Conn) -> None:
    s = _settings(LLM_OPENROUTER_DAILY_CALLS=0)
    clients = [ScriptedClient(Provider.NVIDIA, fail=True), ScriptedClient(Provider.OPENROUTER)]
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, clients, settings=s))
    assert state == "EXPIRED"
    assert clients[1].calls == []


def test_hourly_analysis_cap(db: Conn) -> None:
    s = _settings(LLM_MAX_ANALYSES_PER_HOUR=0)
    _, state = _screen_and_analyze(db, _pipeline({"XAUUSD": uptrend()}, [ScriptedClient(Provider.NVIDIA)], settings=s))
    assert state == "EXPIRED"


def _published(db: Conn) -> tuple[Pipeline, uuid.UUID]:
    p = _pipeline({"XAUUSD": uptrend()}, [ScriptedClient(Provider.NVIDIA)])
    _screen_and_analyze(db, p)
    row = db.execute("select outbox_id from outbox_messages").fetchone()
    assert row is not None
    return p, row[0]


def _tg(calls: list[dict[str, Any]], ok: bool = True) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(json.loads(req.content))
        if not ok:
            return httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 4242}})

    return httpx.Client(base_url=telegram.API, transport=httpx.MockTransport(handler))


def test_telegram_delivery_sends_once(db: Conn) -> None:
    _, oid = _published(db)
    s = _settings(TELEGRAM_DELIVERY_ENABLED=True, TELEGRAM_BOT_TOKEN="123:abc")
    calls: list[dict[str, Any]] = []
    assert telegram.deliver(db, oid, s, _tg(calls)) == "SENT"
    assert telegram.deliver(db, oid, s, _tg(calls)) == "SENT"  # dedupe
    assert len(calls) == 1
    assert calls[0]["chat_id"] == "-1002105724508"
    text = calls[0]["text"]
    assert "XAUUSD" in text
    assert "R:R (backend)" in text
    assert "no order was placed" in text
    row = db.execute("select status, provider_message_id from outbox_messages").fetchone()
    assert row == ("SENT", "-1002105724508:4242")


def test_telegram_held_by_kill_switch_and_disabled_flag(db: Conn) -> None:
    _, oid = _published(db)
    calls: list[dict[str, Any]] = []
    assert telegram.deliver(db, oid, _settings(), _tg(calls)) == telegram.DEFERRED  # delivery disabled
    db.execute("update system_controls set enabled = true where key = 'PUBLICATION_KILL_SWITCH'")
    s = _settings(TELEGRAM_DELIVERY_ENABLED=True, TELEGRAM_BOT_TOKEN="123:abc")
    assert telegram.deliver(db, oid, s, _tg(calls)) == telegram.DEFERRED
    assert calls == []
    assert db.execute("select status from outbox_messages").fetchone() == ("PENDING",)


def test_telegram_rate_limit_and_failure(db: Conn) -> None:
    _, oid = _published(db)
    s = _settings(TELEGRAM_DELIVERY_ENABLED=True, TELEGRAM_BOT_TOKEN="123:abc")
    calls: list[dict[str, Any]] = []
    assert telegram.deliver(db, oid, s, _tg(calls, ok=False)) == "FAILED"
    row = db.execute("select status, attempts, last_error from outbox_messages").fetchone()
    assert row is not None
    assert row[:2] == ("FAILED", 1)
    assert "chat not found" in row[2]
    db.execute("update outbox_messages set status = 'SENT', sent_at = now() where outbox_id <> %s", (oid,))
    other = uuid.uuid4()
    db.execute(
        "insert into outbox_messages (outbox_id, idempotency_key, payload, status, sent_at) "
        "values (%s, 'rate-test-key', '{}', 'SENT', now())",
        (other,),
    )
    assert telegram.deliver(db, oid, s, _tg(calls)) == telegram.DEFERRED


def test_expiry_sweep_invalidates_and_expires(db: Conn) -> None:
    _published(db)
    db.execute("update market_snapshots set last_price = 1 where symbol = 'XAUUSD'")
    from warp.signals import expiry

    assert expiry.sweep(db)["invalidated"] == 1
    assert db.execute("select state from signals").fetchone() == ("INVALIDATED",)
    calls: list[dict[str, Any]] = []
    oid = db.execute("select outbox_id from outbox_messages").fetchone()
    assert oid is not None
    s = _settings(TELEGRAM_DELIVERY_ENABLED=True, TELEGRAM_BOT_TOKEN="123:abc")
    assert telegram.deliver(db, oid[0], s, _tg(calls)) == "DEAD"  # stale signal is never sent
    assert calls == []


def test_expiry_sweep_expires_after_window(db: Conn) -> None:
    _published(db)
    db.execute("alter table signals disable trigger signals_guard_state")
    db.execute("update signals set valid_until = now() - interval '1 minute'")
    db.execute("alter table signals enable trigger signals_guard_state")
    from warp.signals import expiry

    assert expiry.sweep(db)["expired"] == 1


def test_refresh_job_updates_snapshots_and_retries_outbox(db: Conn) -> None:
    p, _oid = _published(db)
    p.refresh(db, _job(JobType.REFRESH_MARKET))
    row = db.execute("select last_error from outbox_messages").fetchone()
    assert row is not None
    assert "not enabled" in row[0]


def test_persist_is_idempotent(db: Conn) -> None:
    from warp.market.service import MarketData, load_candles

    md = MarketData(BTC, uptrend(50, base=50000), 49990.0, 50010.0, datetime.now(UTC) + timedelta(seconds=1))
    persist(db, md)
    persist(db, md)
    assert len(load_candles(db, "BTCUSDT")) == 50
    snap = db.execute("select spread, bid, ask from market_snapshots where symbol = 'BTCUSDT'").fetchone()
    assert snap is not None
    assert float(snap[0]) == pytest.approx(20.0)


def test_pipeline_handlers_cover_job_types() -> None:
    p = _pipeline({}, [])
    assert set(p.handlers()) == {
        JobType.REFRESH_MARKET,
        JobType.SCREEN_UNIVERSE,
        JobType.ANALYZE_CANDIDATE,
        JobType.DELIVER_OUTBOX,
    }
