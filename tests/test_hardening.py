from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import test_pipeline
from tradedesk.agents.graph import GraphAgent
from tradedesk.core.safety import enforce_execution, enforce_worker, production_errors
from tradedesk.core.settings import Settings
from tradedesk.execution.adapters import Mt5Gateway, NullExecutor, ThreeCommasAdapter
from tradedesk.jobs.cycle import run_cycle
from tradedesk.llm.accounting import CallRecord
from tradedesk.llm.router import Completion, HttpReply, LLMRouter, ProviderError
from tradedesk.notify.outbox import deliver
from tradedesk.outcomes.simulator import performance_summary
from tradedesk.store import Repository, init_database
from tradedesk.validator.rules import validate


class _Script:
    def __init__(self, replies: list[tuple[int, dict[str, object]]]) -> None:
        self.replies = list(replies)

    def post(self, url: str, headers: dict[str, str], payload: dict[str, object], timeout: float) -> HttpReply:
        del url, headers, payload, timeout
        status, body = self.replies.pop(0)
        if status == 0:
            raise TimeoutError("slow")
        return HttpReply(status, body, "")


def _ok(content: str = '{"ok": true}') -> dict[str, object]:
    return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}}


def test_production_refuses_stub_and_missing_providers() -> None:
    settings = Settings(
        app_env="production",
        agent_backend="stub",
        nvidia_api_key="",
        openrouter_api_key="",
        admin_api_token="",
        database_url="sqlite:///:memory:",
    )
    errors = production_errors(settings)
    assert any(item.startswith("AGENT_BACKEND") for item in errors)
    assert any(item.startswith("NVIDIA_API_KEY") for item in errors)
    assert any(item.startswith("OPENROUTER_API_KEY") for item in errors)
    with pytest.raises(RuntimeError):
        enforce_worker(settings)


def test_live_execution_flags_cannot_boot() -> None:
    settings = Settings(live_execution_enabled=True, database_url="sqlite:///:memory:")
    with pytest.raises(RuntimeError):
        enforce_execution(settings)
    from tradedesk.api.main import create_app

    with pytest.raises(RuntimeError):
        create_app(settings, init_database("sqlite:///:memory:")[1])
    draft = test_pipeline._decision_draft()
    assert Mt5Gateway().submit(draft).status == "disabled"
    assert ThreeCommasAdapter().submit(draft).accepted is False
    assert NullExecutor().submit(draft).status == "not_sent"


def test_nvidia_is_primary_and_openrouter_handles_timeout_and_bad_json() -> None:
    bundle = test_pipeline.Bundle()
    clock = test_pipeline.FrozenClock(test_pipeline.MOMENT)
    config = dict(bundle.llm)
    config["max_retries"] = 0
    primary = LLMRouter(config, "nvidia-key", "openrouter-key", _Script([(200, _ok())]), clock)
    done = primary.complete("aegis", "sys", "user", True)
    assert done.provider == "nvidia"
    assert done.fallback is False

    timed = LLMRouter(config, "nvidia-key", "openrouter-key", _Script([(0, {}), (200, _ok())]), clock)
    failed_over = timed.complete("aegis", "sys", "user", True)
    assert failed_over.provider == "openrouter"
    assert failed_over.fallback is True

    config["max_retries"] = 1
    bad = {"choices": [{"message": {"content": "not-json"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    malformed = LLMRouter(config, "nvidia-key", "openrouter-key", _Script([(200, bad), (200, bad), (200, _ok('{"ok": true}'))]), clock)
    repaired = malformed.complete("aegis", "sys", "user", True)
    assert repaired.provider == "openrouter"
    assert repaired.content == '{"ok": true}'


def test_sentinel_cannot_change_policy_and_aegis_cannot_skip_risk() -> None:
    class Fake:
        def complete(self, role: str, system: str, user: str, json_mode: bool) -> Completion:
            del system, user, json_mode
            if role == "sentinel":
                content = json.dumps({"exposure": "agree", "volatility": "agree", "spread": "agree", "notes": "Wide book.", "policy_change": True})
            elif role == "aegis":
                content = json.dumps({
                    "action": "LONG",
                    "entry_type": "LIMIT",
                    "entry_price": 110,
                    "stop_loss": 109.9,
                    "take_profit": [110.1],
                    "rationale": "Approved by the model.",
                    "approved": True,
                })
            elif role == "vantage":
                content = json.dumps({"regime": "trend", "bias": "LONG", "summary": "Trend."})
            elif role == "atlas":
                content = json.dumps({"structure": "Level.", "entry_price": 110, "stop_loss": 100, "take_profit": [130], "invalidation": "Below 100."})
            elif role == "quant":
                content = json.dumps({"uncertainty": "Thin sample.", "sample_note": "n=1", "confidence_type": "MODEL_CONFIDENCE_NOT_WIN_PROBABILITY"})
            else:
                content = json.dumps({"status": "ready", "summary": "Headline.", "event_risk": ""})
            return Completion(content, "nvidia", "meta/llama-3.3-70b-instruct", 1, 1, 4, False, [CallRecord(role, "nvidia", "m", 1, 1, 4, False, 200)])

    decision = GraphAgent(Fake()).analyse(test_pipeline._candidate(), "ok", "bar")
    sentinel = next(step for step in decision.steps if step["agent"] == "SENTINEL")
    assert sentinel["error"] == "policy_change_ignored"
    quant = next(step for step in decision.steps if step["agent"] == "QUANT")
    assert str(quant["summary"]).startswith("Backend R:R")
    now = test_pipeline.MOMENT
    result = validate(
        test_pipeline._candidate(),
        decision,
        test_pipeline._config(),
        now,
        test_pipeline.last_closed_open(now, "1H"),
        [],
        0,
        0.3,
        None,
        False,
        False,
        "ok",
        "pf-1.0",
    )
    assert decision.pm_approved is True
    assert result.passed is False
    assert result.draft is None


def test_performance_uses_only_supplied_closes() -> None:
    summary = performance_summary([
        {"symbol": "XAU/USD", "timeframe": "1H", "realised_r": 1.5, "close_reason": "CLOSED_TP", "at": "2026-01-01T00:00:00+00:00"},
        {"symbol": "XAU/USD", "timeframe": "1H", "realised_r": -1.0, "close_reason": "CLOSED_SL", "at": "2026-01-02T00:00:00+00:00"},
        {"symbol": "EUR/USD", "timeframe": "4H", "realised_r": 0.5, "close_reason": "CLOSED_TP", "at": "2026-01-03T00:00:00+00:00"},
    ])
    assert summary["count"] == 3
    assert summary["realised_r"] == 1.0
    assert summary["partial_realised_r"] is None
    assert summary["unrealised_r"] is None
    assert [point["equity_r"] for point in summary["equity_curve"]] == [1.5, 0.5, 1.0]
    assert summary["by_symbol"][1]["name"] == "XAU/USD"
    assert summary["by_timeframe"][0]["name"] == "1H"
    assert len(summary["trades"]) == 3
    empty = performance_summary([])
    assert empty["count"] == 0
    assert empty["equity_curve"] == []
    assert empty["realised_r"] is None


def test_notification_retry_sends_once() -> None:
    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())
    bundle = test_pipeline.Bundle()
    from tradedesk.cli import _book

    book = _book(bundle, "1H", test_pipeline.MOMENT)
    run_cycle(
        repo,
        test_pipeline.FrozenClock(test_pipeline.MOMENT),
        bundle,
        test_pipeline._agent(),
        lambda symbol, timeframe, as_of: book[(symbol, timeframe)],
        "1H",
    )

    pending = len(repo.pending_notifications())
    assert pending >= 1

    class Flaky:
        def __init__(self, fails: int) -> None:
            self.left = fails
            self.sent: list[str] = []

        def send(self, chat_id: str, text: str) -> str:
            del chat_id
            if self.left:
                self.left -= 1
                raise TimeoutError("down")
            self.sent.append(text)
            return "m1"

    sender = Flaky(pending)
    assert deliver(repo, sender) == 0
    assert deliver(repo, sender) == pending
    assert deliver(repo, sender) == 0
    assert len(sender.sent) == pending
    assert all(row.status == "sent" and row.sent_message_id for row in repo.notifications())


def test_public_reads_stay_open_and_private_routes_stay_closed() -> None:
    _engine, factory = init_database("sqlite:///:memory:")
    from tradedesk.api.main import create_app

    client = TestClient(create_app(Settings(app_env="local", admin_api_token="test-token", database_url="sqlite:///:memory:"), factory))
    assert client.get("/api/desk").status_code == 200
    assert client.get("/api/signals/short").status_code == 400
    assert client.get("/api/signals/AAAAAAAA").status_code == 404
    assert client.get("/metrics").status_code == 401
    assert client.post("/admin/pause").status_code == 401
    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["database"] == "ok"
    assert ready.json()["worker"] == "not_required"
    origins = Settings(app_env="production", desk_origin="http://127.0.0.1:5173", database_url="sqlite:///:memory:").allowed_origins()
    assert "http://127.0.0.1:5173" not in origins
    assert "https://bayuewalker.github.io" in origins


def test_equity_curve_follows_close_time_and_runs_are_newest_first() -> None:
    from datetime import UTC, datetime

    from tradedesk.core.schemas import Candle, Entry, SignalDraft, TakeProfit, new_id, short_id_from

    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())

    def draft(symbol: str, created: datetime, bar: datetime) -> SignalDraft:
        signal_id = new_id()
        return SignalDraft(
            signal_id=signal_id,
            short_id=short_id_from(signal_id),
            created_at=created,
            symbol=symbol,
            timeframe="1H",
            direction="LONG",
            signal_bar_time=bar,
            reference_price=100,
            atr=2,
            entry=Entry(type="MARKET", price=100),
            stop_loss=98,
            take_profit=[TakeProfit(price=104, r=2)],
            risk_reward=2,
            confidence=80,
            prefilter_score=70,
            prefilter_version="test",
            agent_mode="full",
            model_path="primary",
            risk_votes={"exposure": "agree"},
            flags={},
            rationale={},
            status="PUBLISHED",
        )

    created_a = datetime(2026, 1, 1, tzinfo=UTC)
    created_b = datetime(2026, 1, 2, tzinfo=UTC)
    first = draft("EUR/USD", created_a, created_a)
    second = draft("XAU/USD", created_b, created_b)
    repo.insert_signal(first, "cycle", "private", "not an order")
    repo.insert_signal(second, "cycle", "private", "not an order")
    close_b = datetime(2026, 1, 10, tzinfo=UTC)
    close_a = datetime(2026, 1, 20, tzinfo=UTC)
    row_a = next(row for row in repo.signals() if row.symbol == "EUR/USD")
    row_b = next(row for row in repo.signals() if row.symbol == "XAU/USD")
    repo.transition(row_b, "CLOSED_TP", "tracker", close_b, {})
    repo.transition(row_a, "CLOSED_TP", "tracker", close_a, {})
    repo.save_outcome(row_b.id, "CLOSED_TP", 2.0, 0.0, [], close_b, 100)
    repo.save_outcome(row_a.id, "CLOSED_TP", 1.0, 0.0, [], close_a, 100)
    repo.session.flush()
    from tradedesk.api.read_model import performance_payload

    curve = performance_payload(repo)["equity_curve"]
    assert isinstance(curve, list)
    assert curve[0]["at"].startswith("2026-01-10")
    assert curve[0]["equity_r"] == 2.0
    assert curve[1]["at"].startswith("2026-01-20")
    assert curve[1]["equity_r"] == 3.0

    repo.upsert_candles([
        Candle(symbol="XAU/USD", timeframe="1H", open_time=close_b, open=100, high=104, low=100, close=104, volume=1, source="test"),
    ])
    row_b.status = "TP1_HIT"
    repo.save_outcome(row_b.id, "TP1_HIT", None, 0.0, [{"price": 104, "share": 0.5, "reason": "TP1"}], close_b, 100)
    repo.session.flush()
    payload = performance_payload(repo)
    open_row = next(item for item in payload["records"] if isinstance(item, dict) and item.get("symbol") == "XAU/USD")
    assert open_row["partial_realised_r"] == 1.0
    assert open_row["unrealised_r"] == 1.0
    assert payload["count"] == 1
    assert payload["realised_r"] == 2.0
    assert payload["partial_realised_r"] == 1.0
    assert [trade["symbol"] for trade in payload["trades"]] == ["EUR/USD"]

    early = datetime(2026, 1, 1, tzinfo=UTC)
    later = datetime(2026, 1, 3, tzinfo=UTC)
    repo.add_agent_run("c1", "full", "ok", early, 1, 0, 0, "primary", {"steps": [{"agent": "VANTAGE", "status": "completed"}]}, None)
    newest = repo.add_agent_run("c2", "full", "ok", later, 1, 0, 0, "primary", {"steps": [{"agent": "AEGIS", "status": "failed"}]}, None)
    assert repo.runs()[0].id == newest.id


def test_open_tp1_keeps_partial_realised_out_of_closed_totals() -> None:
    from datetime import UTC, datetime

    from tradedesk.api.read_model import performance_payload
    from tradedesk.core.schemas import Candle, Entry, SignalDraft, TakeProfit, new_id, short_id_from

    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())
    created = datetime(2026, 2, 1, tzinfo=UTC)
    signal_id = new_id()
    repo.insert_signal(SignalDraft(
        signal_id=signal_id,
        short_id=short_id_from(signal_id),
        created_at=created,
        symbol="XAU/USD",
        timeframe="1H",
        direction="LONG",
        signal_bar_time=created,
        reference_price=100,
        atr=2,
        entry=Entry(type="MARKET", price=100),
        stop_loss=98,
        take_profit=[TakeProfit(price=104, r=2)],
        risk_reward=2,
        confidence=80,
        prefilter_score=70,
        prefilter_version="test",
        agent_mode="full",
        model_path="primary",
        risk_votes={"exposure": "agree"},
        flags={},
        rationale={},
        status="PUBLISHED",
    ), "cycle", "private", "not an order")
    row = next(item for item in repo.signals() if item.symbol == "XAU/USD")
    repo.transition(row, "TP1_HIT", "tracker", created, {})
    repo.save_outcome(row.id, "TP1_HIT", None, 0.1, [{"price": 104, "share": 0.5, "reason": "TP1"}], created, 100)
    repo.session.flush()
    booked = performance_payload(repo)
    assert booked["count"] == 0
    assert booked["realised_r"] == 0.9
    assert booked["partial_realised_r"] == 0.9
    assert booked["unrealised_r"] is None
    assert booked["equity_curve"] == []
    assert booked["trades"] == []

    repo.upsert_candles([
        Candle(symbol="XAU/USD", timeframe="1H", open_time=created, open=100, high=104, low=100, close=104, volume=1, source="test"),
    ])
    marked = performance_payload(repo)
    assert marked["realised_r"] == 0.9
    assert marked["partial_realised_r"] == 0.9
    assert marked["unrealised_r"] == 1.0
    assert marked["count"] == 0
    assert marked["equity_curve"] == []

    closed_at = datetime(2026, 2, 2, tzinfo=UTC)
    repo.transition(row, "CLOSED_TP", "tracker", closed_at, {})
    repo.save_outcome(row.id, "CLOSED_TP", 1.4, 0.1, [{"price": 104, "share": 0.5, "reason": "TP1"}], closed_at, 100)
    repo.session.flush()
    closed = performance_payload(repo)
    assert closed["count"] == 1
    assert closed["realised_r"] == 1.4
    assert closed["partial_realised_r"] is None
    assert closed["unrealised_r"] is None
    assert closed["equity_curve"][0]["equity_r"] == 1.4


def test_required_worker_must_have_a_fresh_heartbeat() -> None:
    from datetime import UTC, datetime, timedelta

    from tradedesk.api.main import create_app

    _engine, factory = init_database("sqlite:///:memory:")
    settings = Settings(
        app_env="production",
        worker_required=True,
        worker_stale_seconds=60,
        admin_api_token="test-token",
        database_url="sqlite:///:memory:",
    )
    client = TestClient(create_app(settings, factory))
    missing = client.get("/readyz")
    assert missing.status_code == 503
    assert missing.json()["detail"]["worker"] == "missing"
    repo = Repository(factory())
    now = datetime.now(UTC)
    repo.set_state("worker_heartbeat", (now - timedelta(seconds=120)).isoformat(), "worker", now)
    repo.set_state("worker_status", "idle", "worker", now)
    repo.commit()
    stale = client.get("/readyz")
    assert stale.status_code == 503
    assert stale.json()["detail"]["worker"] == "stale"
    repo.set_state("worker_heartbeat", now.isoformat(), "worker", now)
    repo.set_state("worker_status", "stopped", "worker", now)
    repo.commit()
    stopped = client.get("/readyz")
    assert stopped.status_code == 503
    assert stopped.json()["detail"]["worker"] == "stopped"
    repo.set_state("worker_status", "idle", "worker", now)
    repo.commit()
    fresh = client.get("/readyz")
    assert fresh.status_code == 200
    assert fresh.json()["worker"] == "ok"


def test_expired_telegram_claim_can_be_sent_again() -> None:
    from datetime import UTC, datetime, timedelta

    from tradedesk.core.models import NotificationRow
    from tradedesk.core.schemas import new_id

    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())
    row = NotificationRow(
        id=new_id(),
        signal_id="signal",
        chat_id="chat",
        kind="signal",
        payload={"text": "not an order"},
        status="pending",
        attempts=0,
    )
    repo.session.add(row)
    repo.session.flush()
    assert repo.claim_notification(row, datetime.now(UTC), lease_seconds=120)
    assert repo.recover_expired_claims(datetime.now(UTC)) == 0
    assert row.status == "sending"
    assert repo.recover_expired_claims(datetime.now(UTC) + timedelta(seconds=121)) == 1
    assert row.status == "pending"

    class Once:
        def __init__(self) -> None:
            self.sent = 0

        def send(self, chat_id: str, text: str) -> str:
            del chat_id, text
            self.sent += 1
            return "m1"

    sender = Once()
    assert deliver(repo, sender) == 1
    assert deliver(repo, sender) == 0
    assert sender.sent == 1
    assert row.sent_message_id == "m1"


def test_provider_failure_is_recorded_on_each_specialist() -> None:
    class Down:
        def complete(self, role: str, system: str, user: str, json_mode: bool) -> Completion:
            del role, system, user, json_mode
            raise ProviderError("nvidia:down")

    decision = GraphAgent(Down()).analyse(test_pipeline._candidate(), "unavailable", "bar")
    assert decision.action == "NO_TRADE"
    failed = [step["agent"] for step in decision.steps if step["status"] == "failed"]
    assert failed[:1] == ["VANTAGE"]
    assert "AEGIS" in failed
    assert next(step for step in decision.steps if step["agent"] == "ORACLE")["status"] == "unavailable"
