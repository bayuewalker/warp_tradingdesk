from __future__ import annotations

from datetime import datetime

from tradedesk.core.clock import bar_close_time
from tradedesk.core.markets import market_of
from tradedesk.core.schemas import Candle, IndicatorSnapshot


def atr_band_reason(snapshot: IndicatorSnapshot, minimum: float, maximum: float) -> str | None:
    if snapshot.atr_percent < minimum:
        return "ATR_DEAD"
    if snapshot.atr_percent > maximum:
        return "ATR_CHAOS"
    return None


def weekend_reason(symbol: str, moment: datetime, closed_markets: set[str], closed: bool) -> str | None:
    if closed and market_of(symbol) in closed_markets:
        return "WEEKEND"
    return None


def freshness_reason(candles: list[Candle], timeframe: str, as_of: datetime) -> str | None:
    if not candles:
        return "DATA_STALE"
    closed = bar_close_time(candles[-1].open_time, timeframe)
    return None if closed == as_of else "DATA_STALE"
