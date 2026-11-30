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
    origins = Settings(app_env="production", desk_origin="http://127.0.0.1:5173", database_url="sqlite:///:memory:").allowed_origins()
    assert "http://127.0.0.1:5173" not in origins
    assert "https://bayuewalker.github.io" in origins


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
