from __future__ import annotations

from datetime import datetime

from tradedesk.core.clock import bar_close_time
from tradedesk.core.schemas import Candle


def candles_as_of(candles: list[Candle], as_of: datetime, timeframe: str) -> list[Candle]:
    """Closed candles only. A tool must refuse anything that closes after as_of."""
    visible = [
        candle for candle in candles
        if bar_close_time(candle.open_time, timeframe) <= as_of
    ]
    visible.sort(key=lambda candle: candle.open_time)
    return visible
