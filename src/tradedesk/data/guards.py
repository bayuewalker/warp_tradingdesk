from __future__ import annotations

from tradedesk.core.schemas import Candle


def guard_candles(candles: list[Candle], timeframe: str, bar_close: object) -> str | None:
    from datetime import datetime

    from tradedesk.core.clock import BAR_SECONDS, bar_close_time

    if len(candles) < 210:
        return "DATA_SHORT"
    if not isinstance(bar_close, datetime):
        raise TypeError("bar_close must be a datetime")
    for candle in candles:
        if min(candle.open, candle.high, candle.low, candle.close) <= 0:
            return "NON_POSITIVE_PRICE"
        if candle.high < candle.low:
            return "BAD_RANGE"
    step = BAR_SECONDS[timeframe]
    for previous, current in zip(candles, candles[1:], strict=False):
        gap = (current.open_time - previous.open_time).total_seconds()
        if gap > step:
            return "GAP"
    last_close = bar_close_time(candles[-1].open_time, timeframe)
    if (bar_close - last_close).total_seconds() > 2 * step:
        return "DATA_STALE"
    ranges = [candle.high - candle.low for candle in candles[-15:]]
    typical = sum(ranges) / len(ranges)
    last_range = candles[-1].high - candles[-1].low
    if typical > 0 and last_range > 8 * typical:
        return "OUTLIER"
    return None
