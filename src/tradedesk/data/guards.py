from __future__ import annotations

from tradedesk.core.schemas import Candle


def guard_candles(candles: list[Candle], timeframe: str, bar_close: object, allow_weekend: bool = False) -> str | None:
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
        if gap > step and not (allow_weekend and _scheduled_closure(previous.open_time, current.open_time, timeframe)):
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


def _scheduled_closure(previous_open: object, next_open: object, timeframe: str) -> bool:
    """True when every skipped bar sits inside the Friday 22:00 to Sunday 22:00 UTC close."""
    from datetime import datetime

    from tradedesk.core.clock import bar_delta, weekend_closed

    if not isinstance(previous_open, datetime) or not isinstance(next_open, datetime):
        return False
    cursor = previous_open + bar_delta(timeframe)
    skipped = False
    while cursor < next_open:
        if not weekend_closed(cursor):
            return False
        skipped = True
        cursor += bar_delta(timeframe)
    return skipped
