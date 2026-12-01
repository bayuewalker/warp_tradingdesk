"""Pure indicator math on validated candles (no I/O). Floats are fine for screening; levels are re-quantised."""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Candle:
    open_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None


def ema(values: Sequence[float], period: int) -> list[float]:
    if period < 1 or len(values) < period:
        return []
    k = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for v in values[period:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def atr(candles: Sequence[Candle], period: int = 14) -> float | None:
    """Wilder ATR. None until period + 1 candles exist."""
    if len(candles) < period + 1:
        return None
    trs = [max(c.high - c.low, abs(c.high - p.close), abs(c.low - p.close)) for p, c in itertools.pairwise(candles)]
    value = sum(trs[:period]) / period
    for tr in trs[period:]:
        value = (value * (period - 1) + tr) / period
    return value


def rsi(closes: Sequence[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains = [max(b - a, 0.0) for a, b in itertools.pairwise(closes)]
    losses = [max(a - b, 0.0) for a, b in itertools.pairwise(closes)]
    ag, al = sum(gains[:period]) / period, sum(losses[:period]) / period
    for g, lo in zip(gains[period:], losses[period:], strict=False):
        ag, al = (ag * (period - 1) + g) / period, (al * (period - 1) + lo) / period
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def validate_series(candles: Sequence[Candle]) -> list[Candle]:
    """Reject malformed vendor data (§4): non-positive prices, broken OHLC, unsorted or duplicate times."""
    out: list[Candle] = []
    for c in candles:
        if min(c.open, c.high, c.low, c.close) <= 0:
            raise ValueError("non-positive price in candle series")
        if c.low > min(c.open, c.close) or c.high < max(c.open, c.close):
            raise ValueError("inconsistent OHLC in candle series")
        if out and c.open_time <= out[-1].open_time:
            raise ValueError("candle series is not strictly increasing in time")
        out.append(c)
    return out
