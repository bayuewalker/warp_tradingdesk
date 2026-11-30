from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol

BAR_SECONDS = {"1H": 3600, "4H": 14400}


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FrozenClock:
    def __init__(self, moment: datetime) -> None:
        self.moment = _aware(moment)

    def now(self) -> datetime:
        return self.moment


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def floor_bar(moment: datetime, timeframe: str) -> datetime:
    moment = _aware(moment)
    step = BAR_SECONDS[timeframe]
    epoch = int(moment.timestamp())
    floored = epoch - (epoch % step)
    return datetime.fromtimestamp(floored, tz=UTC)


def bar_delta(timeframe: str) -> timedelta:
    return timedelta(seconds=BAR_SECONDS[timeframe])


def last_closed_open(moment: datetime, timeframe: str) -> datetime:
    """Open time of the most recently closed candle."""
    return floor_bar(moment, timeframe) - bar_delta(timeframe)


def bar_close_time(open_time: datetime, timeframe: str) -> datetime:
    return _aware(open_time) + bar_delta(timeframe)


def add_bars(open_time: datetime, timeframe: str, bars: int) -> datetime:
    return _aware(open_time) + bar_delta(timeframe) * bars


def weekend_closed(moment: datetime, start_weekday: int = 4, start_hour: int = 22,
                   end_weekday: int = 6, end_hour: int = 22) -> bool:
    moment = _aware(moment)
    weekday = moment.weekday()
    if weekday == start_weekday and moment.hour >= start_hour:
        return True
    if start_weekday < weekday < end_weekday:
        return True
    if weekday == end_weekday and moment.hour < end_hour:
        return True
    return False
