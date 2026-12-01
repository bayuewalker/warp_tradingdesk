"""Vendor clients, indicators and provider routing (no network: MockTransport / fake sockets)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pipeline_fakes import ScriptedClient, uptrend

from warp.contracts.agents import Provider
from warp.core.settings import Settings
from warp.market import deriv_client, indicators, registry, tradingview
from warp.market.binance import BinanceDataError, BinancePublicClient
from warp.market.deriv import DerivForbiddenRequestError
from warp.market.deriv_client import DerivDataError, DerivPublicClient, parse_candles
from warp.market.indicators import Candle
from warp.market.service import MarketData, MarketDataService
from warp.providers import llm
from warp.providers.llm import OpenAICompatClient, ProviderError, ProvidersUnavailableError, Router, extract_json
from warp.runtime.scheduler import pipeline_jobs


def test_indicators_basic() -> None:
    assert indicators.ema([1, 2, 3], 5) == []
    assert indicators.ema([2.0] * 10, 3)[-1] == pytest.approx(2.0)
    c = uptrend(40)
    assert indicators.atr(c[:5]) is None
    assert indicators.atr(c) == pytest.approx(4.0, rel=0.2)
    assert indicators.rsi([1.0] * 3) is None
    assert indicators.rsi([float(i) for i in range(30)]) == 100.0
    assert 0 < (indicators.rsi([c.close for c in c]) or 0) < 100


@pytest.mark.parametrize(
    "bad",
    [
        [Candle(datetime(2026, 1, 1, tzinfo=UTC), 1, 2, 0, 1)],
        [Candle(datetime(2026, 1, 1, tzinfo=UTC), 1, 1.5, 1.2, 1.1)],
        [Candle(datetime(2026, 1, 1, tzinfo=UTC), 1, 2, 0.5, 1)] * 2,
    ],
)
def test_validate_series_rejects_bad_vendor_data(bad: list[Candle]) -> None:
    with pytest.raises(ValueError, match=r"price|OHLC|increasing"):
        indicators.validate_series(bad)


def test_deriv_parse() -> None:
    msg = {"msg_type": "candles", "candles": [{"epoch": 1796126400, "open": 1, "high": 2, "low": 0.5, "close": 1.5}]}
    assert parse_candles(msg)[0].close == 1.5
    with pytest.raises(DerivDataError):
        parse_candles({"msg_type": "history"})
    with pytest.raises(DerivDataError):
        parse_candles({"msg_type": "candles", "candles": [{"epoch": "x"}]})


class FakeWS:
    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self.replies = replies
        self.sent: list[dict[str, Any]] = []

    def __enter__(self) -> FakeWS:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def send(self, data: str) -> None:
        self.sent.append(json.loads(data))

    def recv(self, timeout: float) -> str:
        return json.dumps(self.replies.pop(0))


def test_deriv_client_guards_every_request(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = {"msg_type": "candles", "candles": [{"epoch": 1796126400, "open": 1, "high": 2, "low": 0.5, "close": 1}]}
    ws = FakeWS([reply, reply])
    monkeypatch.setattr(deriv_client, "connect", lambda url, **kw: ws)
    out = DerivPublicClient().candles_many(["frxXAUUSD", "frxEURUSD"], 3600, 10)
    assert set(out) == {"frxXAUUSD", "frxEURUSD"}
    assert all(m["style"] == "candles" for m in ws.sent)
    with pytest.raises(DerivForbiddenRequestError):
        DerivPublicClient()._exchange([{"buy": 1, "price": 10}])
    with pytest.raises(DerivForbiddenRequestError):
        DerivPublicClient("wss://ws.derivws.com/websockets/v3")
    monkeypatch.setattr(deriv_client, "connect", lambda url, **kw: FakeWS([{"error": {"code": "RateLimit"}}]))
    with pytest.raises(DerivDataError, match="RateLimit"):
        DerivPublicClient().candles_many(["frxXAUUSD"], 3600, 10)


def _binance(handler: Any) -> BinancePublicClient:
    return BinancePublicClient(httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)))


def test_binance_client() -> None:
    def ok(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("klines"):
            return httpx.Response(200, json=[[1796126400000, "1", "2", "0.5", "1.5", "10"]])
        return httpx.Response(200, json={"bidPrice": "1.0", "askPrice": "1.1"})

    c = _binance(ok)
    assert c.klines("BTCUSDT", "H1", 1)[0].volume == 10.0
    assert c.book("BTCUSDT") == (1.0, 1.1)
    with pytest.raises(BinanceDataError):
        c._get("/api/v3/order", {})
    bad = _binance(lambda r: httpx.Response(418))
    with pytest.raises(BinanceDataError):
        bad.klines("BTCUSDT", "H1", 1)
    shape = _binance(lambda r: httpx.Response(200, json={"bidPrice": "2", "askPrice": "1"}))
    with pytest.raises(BinanceDataError):
        shape.book("BTCUSDT")


def test_tradingview_parse_and_client() -> None:
    tickers = {"FX:EURUSD": "EURUSD", "FX:GBPUSD": "GBPUSD"}
    payload = {
        "data": [
            {"s": "FX:EURUSD", "d": [0.5, 0.6, 55, 22, 1.08, 0.1]},
            {"s": "FX:GBPUSD", "d": [None, 0.6, 55, 22, 1.3, 0.1]},
            {"s": "FX:UNKNOWN", "d": [0, 0, 0, 0, 0, 0]},
        ]
    }
    rows = tradingview.parse(payload, tickers)
    assert set(rows) == {"EURUSD"}
    with pytest.raises(tradingview.ScannerError):
        tradingview.parse({"nope": 1}, tickers)
    with pytest.raises(tradingview.ScannerError):
        tradingview.parse({"data": [{"s": "FX:EURUSD", "d": [3, 0, 0, 0, 1, 0]}]}, tickers)
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.path)
        return httpx.Response(200, json={"data": []})

    sc = tradingview.TradingViewScanner(httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)))
    sc.scan(list(registry.UNIVERSE))
    assert sorted(seen) == ["/cfd/scan", "/crypto/scan", "/forex/scan"]
    down = tradingview.TradingViewScanner(
        httpx.Client(base_url="https://x", transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    )
    with pytest.raises(tradingview.ScannerError):
        down.scan(list(registry.UNIVERSE))


def test_registry() -> None:
    assert registry.get("XAUUSD").vendor_symbol == "frxXAUUSD"
    assert registry.get("XAUUSD").fmt(3638.1) == "3638.10"
    with pytest.raises(KeyError):
        registry.get("DOGEUSDT")
    assert all(i.vendor_symbol.startswith("frx") for i in registry.UNIVERSE if i.source.value == "DERIV")


def test_market_service_isolates_vendor_failures() -> None:
    class BoomDeriv:
        def candles_many(self, *a: Any) -> Any:
            raise DerivDataError("down")

    class OkBinance:
        def klines(self, *a: Any) -> list[Candle]:
            return uptrend(5)

        def book(self, *a: Any) -> tuple[float, float]:
            return 1.0, 1.1

    svc = MarketDataService(BoomDeriv(), OkBinance())  # type: ignore[arg-type]
    out = svc.fetch(list(registry.UNIVERSE))
    assert set(out) == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}
    md = out["BTCUSDT"]
    assert md.spread == pytest.approx(0.1)
    assert md.session_open is True
    old = MarketData(md.instrument, uptrend(5, datetime.now(UTC) - timedelta(days=2)), None, None, datetime.now(UTC))
    assert old.session_open is False
    assert old.spread is None


def test_extract_json() -> None:
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    for bad in ("", "no json", "{not json}", "[1, 2]"):
        with pytest.raises(ProviderError):
            extract_json(bad)


def test_openai_compat_client() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        assert req.headers["authorization"] == "Bearer k"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"x":1}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    http = httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler))
    c = OpenAICompatClient(
        Provider.NVIDIA, "https://x", "k", "m", {"chat_template_kwargs": {"enable_thinking": False}}, http
    )
    assert c.complete("s", "u") == ('{"x":1}', 5, 2)
    assert bodies[0]["chat_template_kwargs"] == {"enable_thinking": False}
    for resp in (httpx.Response(429), httpx.Response(200, json={"choices": []})):
        bad = OpenAICompatClient(
            Provider.NVIDIA,
            "https://x",
            "k",
            "m",
            http=httpx.Client(base_url="https://x", transport=httpx.MockTransport(lambda r, x=resp: x)),
        )
        with pytest.raises(ProviderError):
            bad.complete("s", "u")

    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("t")

    t = OpenAICompatClient(
        Provider.NVIDIA,
        "https://x",
        "k",
        "m",
        http=httpx.Client(base_url="https://x", transport=httpx.MockTransport(boom)),
    )
    with pytest.raises(ProviderError, match="transport"):
        t.complete("s", "u")


def test_build_clients_and_router() -> None:
    assert llm.build_clients(Settings()) == []
    s = Settings(
        NVIDIA_API_KEY="a",
        NVIDIA_MODEL_DEFAULT="nvidia/x",
        OPENROUTER_API_KEY="b",  # type: ignore[arg-type]
        OPENROUTER_MODEL_DEFAULT="deepseek/y",
    )
    clients = llm.build_clients(s)
    assert [c.provider for c in clients] == [Provider.NVIDIA, Provider.OPENROUTER]
    with pytest.raises(ProvidersUnavailableError, match="no provider"):
        Router([], s).complete_json("You are X, a", "u")
    r = Router([ScriptedClient(Provider.NVIDIA, fail=True), ScriptedClient(Provider.OPENROUTER)], s)
    comp = r.complete_json("You are VANTAGE, a", "u")
    assert comp.provider is Provider.OPENROUTER
    assert comp.fallback_used
    assert comp.fallback_reason is not None


def test_pipeline_job_cadence() -> None:
    t = datetime(2026, 12, 1, 14, 2, 30, tzinfo=UTC)
    a, b = pipeline_jobs(t)
    assert a.idempotency_key.startswith("refresh:")
    assert b.idempotency_key.startswith("screen:")
    assert pipeline_jobs(t + timedelta(seconds=20))[1].idempotency_key == b.idempotency_key
    assert pipeline_jobs(t + timedelta(minutes=15))[1].idempotency_key != b.idempotency_key


def test_logging_scrubs_telegram_token_and_quiets_http_clients() -> None:
    import logging

    from warp.core.logging import JsonFormatter, configure_logging

    secret = "AA" + "x" * 30
    rec = logging.LogRecord(
        "httpx", logging.INFO, "", 0, "POST https://api.telegram.org/bot123:%s/sendMessage", (secret,), None
    )
    out = JsonFormatter().format(rec)
    assert secret not in out
    assert "/bot[REDACTED]/sendMessage" in out
    configure_logging("INFO")
    assert logging.getLogger("httpx").level == logging.WARNING
