from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from tradedesk.agents.graph import GraphAgent
from tradedesk.agents.tools import candles_as_of
from tradedesk.core.clock import FrozenClock, bar_close_time, last_closed_open, weekend_closed
from tradedesk.core.schemas import (
    AgentDecision,
    ComponentScore,
    EntryProposal,
    IndicatorSnapshot,
    ScoredCandidate,
)
from tradedesk.core.settings import Bundle, base_symbols
from tradedesk.data.guards import guard_candles
from tradedesk.data.indicators import ema_last, rsi_last, snapshot
from tradedesk.execution.adapters import Mt5Gateway, NullExecutor, ThreeCommasAdapter
from tradedesk.jobs.cycle import run_cycle
from tradedesk.llm.accounting import CallRecord
from tradedesk.llm.router import Completion, HttpReply, LLMRouter, ProviderError
from tradedesk.notify.formatter import format_signal
from tradedesk.notify.outbox import RecordingSender, deliver
from tradedesk.outcomes.simulator import (
    MAX_SYMBOL_SHARE,
    MIN_CLOSED,
    MIN_EXPECTANCY,
    MIN_PROFIT_FACTOR,
    evaluate_edge,
    simulate,
)
from tradedesk.outcomes.soak import evaluate_soak
from tradedesk.outcomes.track import draft_from_row, track_outcomes
from tradedesk.prefilter.scoring import score_symbol, select_top
from tradedesk.screener.discovery import TradingViewDiscovery
from tradedesk.signals.ranking import rank_key
from tradedesk.store import Repository, init_database
from tradedesk.validator.confidence import confidence_score
from tradedesk.validator.levels import clamp_distance
from tradedesk.validator.rules import SeenSignal, validate

MOMENT = datetime(2026, 1, 7, 15, 0, 30, tzinfo=UTC)


def _snap(**overrides: float) -> IndicatorSnapshot:
    values: dict[str, float] = {
        "ema20": 110,
        "ema50": 100,
        "ema200": 90,
        "rsi14": 60,
        "macd_hist": 1,
        "macd_hist_prev": 0.4,
        "adx14": 28,
        "atr14": 8,
        "atr_percent": 0.35,
        "rel_volume": 1.5,
        "atr_20_avg": 7,
        "atr_percent_p20": 0.1,
        "atr_percent_p80": 0.8,
        "prior_high_20": 100,
        "prior_low_20": 80,
        "close": 112,
    }
    values.update(overrides)
    return IndicatorSnapshot(**values)


def _candidate(symbol: str = "XAU/USD", score: float = 80) -> ScoredCandidate:
    snap = _snap()
    parts = ComponentScore(trend=35, momentum=25, participation=15, volatility=15, structure=10)
    return score_symbol(symbol, "1H", snap, 60) if score == 80 else ScoredCandidate(
        symbol=symbol,
        market="gold" if symbol == "XAU/USD" else "forex",
        timeframe="1H",
        direction="LONG",
        score=score,
        long_score=score,
        short_score=10,
        ambiguous=False,
        components=parts,
        short_components=parts,
        snapshot=snap,
    )


def _decision(**overrides: object) -> AgentDecision:
    decision = AgentDecision(
        action="LONG",
        entry=EntryProposal(type="LIMIT", price=110),
        stop_loss=102,
        take_profit=[124.4, 135.6],
        pm_approved=True,
        risk_votes={"aggressive": "agree", "neutral": "agree", "conservative": "disagree"},
        rationale={"decision": "Pullback inside the trend."},
        mode="full",
        model_path="primary",
    )
    return decision.model_copy(update=overrides)


def _config() -> dict[str, object]:
    return Bundle().validator


def test_universe_covers_three_markets_and_prioritises_gold() -> None:
    bundle = Bundle()
    symbols = base_symbols(bundle.universe)
    assert symbols[0] == "XAU/USD"
    assert "EUR/USD" in symbols
    assert "BTC/USDT" in symbols
    assert set(bundle.universe["base"]) == {"gold", "forex", "crypto"}  # type: ignore[arg-type]


def test_indicators_and_guard() -> None:
    assert ema_last([5, 5, 5, 5], 3) == 5
    assert rsi_last([float(i) for i in range(1, 40)], 14) == 100
    from tradedesk.cli import _book
    book = _book(Bundle(), "1H", MOMENT)
    candles = book[("XAU/USD", "1H")]
    assert snapshot(candles) is not None
    broken = [candle.model_copy(update={"close": -1}) for candle in candles]
    assert guard_candles(broken, "1H", bar_close_time(candles[-1].open_time, "1H")) == "NON_POSITIVE_PRICE"


def test_prefilter_reserves_gold_slot_without_forcing_a_weak_score() -> None:
    strong = _candidate("XAU/USD")
    assert strong.direction == "LONG"
    assert strong.score >= 60
    parts = strong.components
    others = []
    for index, symbol in enumerate(["EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "BTC/USDT"]):
        item = _candidate(symbol, 90 - index)
        item.market = "crypto" if symbol.endswith("USDT") else "forex"  # type: ignore[misc]
        others.append(item)
    weak_gold = _candidate("XAU/USD", 59)
    selected = select_top([weak_gold, *others], 5, 60, "XAU/USD", 1)
    assert all(item.symbol != "XAU/USD" for item in selected)
    selected = select_top([_candidate("XAU/USD", 61), *others], 5, 60, "XAU/USD", 1)
    assert selected[0].symbol == "XAU/USD" or any(item.symbol == "XAU/USD" for item in selected)
    assert len(selected) == 5
    ambiguous = strong.model_copy(update={"ambiguous": True, "direction": None, "long_score": 70, "short_score": 70})
    assert select_top([ambiguous], 5, 60, "XAU/USD", 1) == []
    del parts


def test_validator_levels_confidence_and_caps() -> None:
    now = MOMENT
    bar = last_closed_open(now, "1H")
    result = validate(_candidate(), _decision(), _config(), now, bar, [], 0, 0.3, None, False, False, "ok", "pf-1.0")
    assert result.passed
    assert result.draft is not None
    assert result.draft.schema_version == "1.0"
    assert result.draft.risk_reward >= 1.5
    assert "not an order" in format_signal(result.draft, 1, 1)
    low = validate(
        _candidate(),
        _decision(take_profit=[111, 112]),
        _config(),
        now,
        bar,
        [],
        0,
        0.3,
        None,
        False,
        False,
        "ok",
        "pf-1.0",
    )
    assert "RR_LOW" in low.reason_codes or "AGENT_LEVELS_INVALID" in low.reason_codes
    distance, adjusted, reason = clamp_distance(100, 8, 0.5, 3.0, 50)
    assert reason == "AGENT_LEVELS_INVALID"
    assert adjusted
    del distance
    assert confidence_score(80, 0, 35, 15, 0) is None
    assert confidence_score(80, 2, 35, 15, 5) is not None
    paused = validate(_candidate(), _decision(), _config(), now, bar, [], 0, 0.3, None, True, False, "ok", "pf-1.0")
    assert paused.passed and paused.draft is not None and paused.draft.status == "HELD"
    cooled = validate(
        _candidate(),
        _decision(),
        _config(),
        now,
        bar,
        [SeenSignal("XAU/USD", "LONG", "OPEN", bar)],
        0,
        0.3,
        None,
        False,
        False,
        "ok",
        "pf-1.0",
    )
    assert "COOLDOWN" in cooled.reason_codes


def test_ranking_puts_gold_first_on_a_confidence_tie() -> None:
    gold = SimpleNamespace(symbol="XAU/USD", confidence=70, risk_reward=1.5)
    euro = SimpleNamespace(symbol="EUR/USD", confidence=70, risk_reward=3.0)
    assert rank_key(gold) < rank_key(euro)  # type: ignore[arg-type]


def test_as_of_hides_the_forming_candle() -> None:
    from tradedesk.cli import _book
    candles = _book(Bundle(), "1H", MOMENT)[("XAU/USD", "1H")]
    as_of = bar_close_time(candles[-2].open_time, "1H")
    visible = candles_as_of(candles, as_of, "1H")
    assert visible[-1].open_time == candles[-2].open_time
    assert weekend_closed(datetime(2026, 1, 10, 12, tzinfo=UTC))
    assert not weekend_closed(MOMENT)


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


def test_router_failsover_and_opens_the_circuit() -> None:
    bundle = Bundle()
    config = dict(bundle.llm)
    config["max_retries"] = 2
    clock = FrozenClock(MOMENT)
    router = LLMRouter(config, "nvidia-key", "openrouter-key", _Script([(429, {}), (429, {}), (429, {}), (200, _ok())]), clock)
    done = router.complete("analyst", "sys", "user", True)
    assert done.fallback
    assert done.provider == "openrouter"
    config["max_retries"] = 0
    config["circuit_failures"] = 3
    failing = _Script([(500, {}), (500, {})] * 4)
    router = LLMRouter(config, "nvidia-key", "openrouter-key", failing, clock)
    for _ in range(3):
        try:
            router.complete("analyst", "sys", "user", True)
        except ProviderError:
            pass
    assert not router.breakers["nvidia"].allow(clock.now())


def test_missing_primary_key_does_not_open_the_circuit() -> None:
    bundle = Bundle()
    config = dict(bundle.llm)
    config["circuit_failures"] = 1
    clock = FrozenClock(MOMENT)
    router = LLMRouter(config, "", "openrouter-key", _Script([(200, _ok())]), clock)
    done = router.complete("trader", "sys", "user", True)
    assert done.provider == "openrouter"
    assert done.fallback
    assert router.breakers["nvidia"].allow(clock.now())


def test_spike_accepts_trader_json_and_rejects_a_missing_model() -> None:
    from tradedesk.llm.spike import catalog_has_model, completion_reason

    catalog = {"data": [{"id": "meta-llama/llama-3.3-70b-instruct"}]}
    assert catalog_has_model(catalog, "meta-llama/llama-3.3-70b-instruct")
    assert not catalog_has_model(catalog, "latest")
    raw = '{"action":"LONG","entry_type":"MARKET","entry_price":4376,"stop_loss":4368,"take_profit":[4400],"rationale":"bias"}'
    assert completion_reason(raw) is None
    assert completion_reason("not json") == "json_invalid"
    assert completion_reason('{"action":"LONG","take_profit":[4400]}') == "trader_schema"
    recorded = Bundle().llm["spike"]
    assert recorded["model"] == "meta-llama/llama-3.3-70b-instruct"
    assert recorded["json_mode"] is True
    assert Bundle().llm["verified"]["openrouter"] is True
    assert Bundle().llm["verified"]["nvidia"] is False


def test_graph_returns_structured_decision() -> None:
    prompts: list[tuple[str, str]] = []

    class Fake:
        def complete(self, role: str, system: str, user: str, json_mode: bool) -> Completion:
            del system, json_mode
            prompts.append((role, user))
            if role == "aegis":
                content = json.dumps({
                    "action": "LONG",
                    "entry_type": "LIMIT",
                    "entry_price": 110,
                    "stop_loss": 102,
                    "take_profit": [124, 136],
                    "rationale": "Structured recommendation.",
                    "approved": True,
                })
            elif role == "vantage":
                content = json.dumps({"regime": "trend", "bias": "LONG", "summary": "Trend holds."})
            elif role == "atlas":
                content = json.dumps({"structure": "Pullback.", "entry_price": 110, "stop_loss": 102, "take_profit": [124], "invalidation": "Close below stop."})
            elif role == "oracle":
                content = json.dumps({"status": "ready", "summary": "No headline.", "event_risk": ""})
            elif role == "quant":
                content = json.dumps({"uncertainty": "Small sample.", "sample_note": "One bar.", "confidence_type": "MODEL_CONFIDENCE_NOT_WIN_PROBABILITY"})
            elif role == "sentinel":
                content = json.dumps({"exposure": "agree", "volatility": "agree", "spread": "disagree", "notes": "Spread is wide.", "policy_change": False})
            else:
                content = json.dumps({"ok": True})
            return Completion(content, "nvidia", "meta/llama-3.3-70b-instruct", 2, 2, 5, False, [CallRecord(role, "nvidia", "m", 2, 2, 5, False, 200)])

    decision = GraphAgent(Fake(), mode="full").analyse(_candidate(), "unavailable", "bar")
    assert decision.action == "LONG"
    assert decision.pm_approved
    assert decision.model_path == "primary"
    assert decision.entry is not None
    assert decision.tokens_in > 0
    names = [step["agent"] for step in decision.steps]
    assert names == ["COMMANDER", "VANTAGE", "ATLAS", "ORACLE", "QUANT", "SENTINEL", "AEGIS"]
    assert next(step for step in decision.steps if step["agent"] == "ORACLE")["status"] == "unavailable"
    assert "vantage:" in next(user for role, user in prompts if role == "aegis")
    assert all(role != "oracle" for role, _user in prompts)


class _BoomScanner:
    def scan(self, market: str) -> list[dict[str, object]]:
        del market
        raise TimeoutError("down")


def test_discovery_failure_keeps_the_base_universe() -> None:
    extras, warning = TradingViewDiscovery(_BoomScanner(), 1, 10, 0).discover({"XAU/USD"})
    assert extras == []
    assert warning == "scanner_unavailable"


def test_cycle_publishes_gold_once_and_does_not_send_an_order() -> None:
    _engine, factory = init_database("sqlite:///:memory:")
    session = factory()
    repo = Repository(session)
    bundle = Bundle()
    from tradedesk.cli import _book
    book = _book(bundle, "1H", MOMENT)
    clock = FrozenClock(MOMENT)
    first = run_cycle(repo, clock, bundle, _agent(), lambda symbol, timeframe, as_of: book[(symbol, timeframe)], "1H")
    assert first["status"] == "completed"
    assert int(first["published"]) >= 1
    assert any(row.symbol == "XAU/USD" for row in repo.signals())
    again = run_cycle(repo, clock, bundle, _agent(), lambda symbol, timeframe, as_of: book[(symbol, timeframe)], "1H")
    assert again["status"] == "duplicate"
    sender = RecordingSender()
    assert deliver(repo, sender) == int(first["published"])
    assert deliver(repo, sender) == 0
    assert all("not an order" in text for _chat, text in sender.sent)
    attempts = repo.executions()
    assert attempts
    assert all(row.status == "not_sent" and row.accepted == 0 for row in attempts)
    assert Mt5Gateway().submit(_decision_draft()).status == "disabled"
    assert ThreeCommasAdapter().submit(_decision_draft()).accepted is False
    assert NullExecutor().submit(_decision_draft()).status == "not_sent"


def test_same_candle_stop_wins_and_edge_gate_is_fixed() -> None:
    _engine, factory = init_database("sqlite:///:memory:")
    session = factory()
    repo = Repository(session)
    bundle = Bundle()
    from tradedesk.cli import _book
    book = _book(bundle, "1H", MOMENT)
    run_cycle(repo, FrozenClock(MOMENT), bundle, _agent(), lambda symbol, timeframe, as_of: book[(symbol, timeframe)], "1H")
    row = next(item for item in repo.signals() if item.symbol == "XAU/USD")
    draft = draft_from_row(row)
    start = draft.signal_bar_time + timedelta(hours=1)
    from tradedesk.core.schemas import Candle
    both = Candle(
        symbol="XAU/USD",
        timeframe="1H",
        open_time=start,
        open=draft.entry.price,
        high=draft.take_profit[-1].price + 1,
        low=draft.stop_loss - 1,
        close=draft.stop_loss,
        volume=1,
        source="synthetic",
    )
    result = simulate(draft, [both], 0.3, 24, 0.05)
    assert result["close_reason"] == "CLOSED_SL"
    edge = evaluate_edge([])
    assert edge["pass"] is False
    assert "SAMPLE" in edge["reasons"]
    assert edge["thresholds"]["min_closed"] == MIN_CLOSED
    assert edge["thresholds"]["min_expectancy"] == MIN_EXPECTANCY
    assert edge["thresholds"]["min_profit_factor"] == MIN_PROFIT_FACTOR
    assert edge["thresholds"]["max_symbol_share"] == MAX_SYMBOL_SHARE
    perfect = {
        "cycle_success": 1,
        "p95_minutes": 5,
        "duplicates": 0,
        "lost": 0,
        "classification": 1,
        "structural_validity": 1,
        "signals": 30,
    }
    assert evaluate_soak(perfect) == []
    assert track_outcomes(repo, MOMENT, bundle.validator, lambda symbol: 0.3) >= 0


def test_weekend_gap_is_allowed_only_for_closed_markets() -> None:
    from tradedesk.core.clock import bar_delta
    from tradedesk.data.adapters import static_candles

    start = last_closed_open(MOMENT, "1H") - bar_delta("1H") * 399
    candles = static_candles("XAU/USD", "1H", start, 400, 2300, 8)
    kept = [candle for candle in candles if not weekend_closed(candle.open_time)]
    assert len(kept) >= 210
    as_of = bar_close_time(kept[-1].open_time, "1H")
    assert guard_candles(kept, "1H", as_of, allow_weekend=True) is None
    assert guard_candles(kept, "1H", as_of, allow_weekend=False) == "GAP"
    wednesday = next(candle for candle in candles if candle.open_time.weekday() == 2)
    holed = [candle for candle in candles if candle.open_time != wednesday.open_time]
    assert guard_candles(holed, "1H", bar_close_time(holed[-1].open_time, "1H"), allow_weekend=True) == "GAP"


def test_short_ids_are_eight_characters() -> None:
    from tradedesk.core.schemas import new_id, short_id_from

    assert len(short_id_from(new_id())) == 8


def test_daily_token_budget_carries_into_the_next_router() -> None:
    from tradedesk.jobs.runtime import settle
    from tradedesk.store import Repository, init_database

    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())
    bundle = Bundle()
    config = dict(bundle.llm)
    config["daily_token_budget"] = 7
    clock = FrozenClock(MOMENT)
    first = LLMRouter(config, "nvidia-key", "openrouter-key", _Script([(200, _ok())]), clock)
    first.complete("analyst", "sys", "user", True)
    settle(repo, bundle, first, None)
    key = f"llm_tokens:{datetime.now(UTC).date().isoformat()}"
    assert int(repo.state(key)) == 7
    second = LLMRouter(config, "nvidia-key", "openrouter-key", _Script([(200, _ok())]), clock, spent_tokens=int(repo.state(key)))
    try:
        second.complete("analyst", "sys", "user", True)
        raised = False
    except ProviderError:
        raised = True
    assert raised


def test_settle_drains_the_outbox() -> None:
    from tradedesk.jobs.runtime import settle
    from tradedesk.store import Repository, init_database

    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())
    bundle = Bundle()
    book = __import__("tradedesk.cli", fromlist=["_book"])._book(bundle, "1H", MOMENT)
    run_cycle(repo, FrozenClock(MOMENT), bundle, _agent(), lambda symbol, timeframe, as_of: book[(symbol, timeframe)], "1H")
    sender = RecordingSender()
    settle(repo, bundle, None, sender)
    assert sender.sent
    assert deliver(repo, sender) == 0


def test_executors_have_no_broker_client() -> None:
    from pathlib import Path
    text = Path("src/tradedesk/execution/adapters.py").read_text(encoding="utf-8")
    assert "httpx" not in text
    assert "requests" not in text
    assert "api.3commas.io" not in text


def _agent():
    from tradedesk.agents.graph import StubAgent
    return StubAgent()


def _decision_draft():
    now = MOMENT
    result = validate(_candidate(), _decision(), _config(), now, last_closed_open(now, "1H"), [], 0, 0.3, None, False, False, "ok", "pf-1.0")
    assert result.draft is not None
    return result.draft
