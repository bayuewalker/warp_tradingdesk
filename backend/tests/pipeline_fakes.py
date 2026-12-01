"""Test doubles for the M2 pipeline: synthetic vendor candles and scripted LLM clients (no network)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from warp.contracts.agents import Provider
from warp.market.indicators import Candle
from warp.market.registry import Instrument
from warp.market.service import MarketData
from warp.providers.llm import ProviderError


def hour_floor(t: datetime) -> datetime:
    return t.replace(minute=0, second=0, microsecond=0)


def uptrend(n: int = 300, now: datetime | None = None, base: float = 100.0, pullback: int = 10) -> list[Candle]:
    """Steady rise then a shallow pullback; last element is the forming bar of the current hour."""
    now = now or datetime.now(UTC)
    start = hour_floor(now) - timedelta(hours=n - 1)
    out, price = [], base
    for i in range(n):
        step = 1.0 if i < n - pullback else -1.5
        o, c = price, price + step
        out.append(Candle(start + timedelta(hours=i), o, max(o, c) + 1.5, min(o, c) - 1.5, c, 10.0))
        price = c
    return out


def downtrend(n: int = 300, now: datetime | None = None) -> list[Candle]:
    up = uptrend(n, now, base=1000.0)
    # mirror prices around 1000 to get the symmetric bearish structure
    return [Candle(c.open_time, 2000 - c.open, 2000 - c.low, 2000 - c.high, 2000 - c.close, c.volume) for c in up]


class FakeMarket:
    def __init__(self, series: dict[str, list[Candle]], instruments: dict[str, Instrument]) -> None:
        self.series = series
        self.instruments = instruments
        self.calls = 0

    def fetch(self, instruments: list[Instrument], count: int = 300) -> dict[str, MarketData]:
        self.calls += 1
        now = datetime.now(UTC)
        return {
            i.symbol: MarketData(i, self.series[i.symbol][-count:], None, None, now)
            for i in instruments
            if i.symbol in self.series
        }


class ScriptedClient:
    """Returns canned JSON per agent (keyed by the agent name in the system prompt)."""

    def __init__(self, provider: Provider, answers: dict[str, Any] | None = None, fail: bool = False) -> None:
        self.provider = provider
        self.model = "test/model-" + provider.value.lower()
        self.answers = answers or {}
        self.fail = fail
        self.calls: list[str] = []

    def complete(self, system: str, user: str) -> tuple[str, int, int]:
        name = system.split("You are ")[1].split(",")[0]
        self.calls.append(name)
        if self.fail:
            raise ProviderError(f"{self.provider} HTTP 503")
        ans = self.answers.get(name, {"recommendation": "LONG", "confidence": 75, "summary": f"{name} agrees."})
        return (ans if isinstance(ans, str) else "```json\n" + json.dumps(ans) + "\n```"), 100, 40
