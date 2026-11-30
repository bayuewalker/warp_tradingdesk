from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from tradedesk.core.markets import bybit_symbol, canonical_symbol, twelve_symbol
from tradedesk.core.schemas import Candle, NewsItem

INTERVALS = {"1H": "60", "4H": "240"}
TWELVE_INTERVALS = {"1H": "1h", "4H": "4h"}


class HttpGet(Protocol):
    def get(self, url: str, params: dict[str, str], timeout: float) -> tuple[int, dict[str, object]]: ...


class BybitAdapter:
    name = "bybit"

    def __init__(self, transport: HttpGet) -> None:
        self.transport = transport

    def fetch_candles(
        self,
        symbol: str,
        timeframe: str,
        since: datetime | None,
        limit: int,
    ) -> list[Candle]:
        params = {
            "category": "spot",
            "symbol": bybit_symbol(symbol),
            "interval": INTERVALS[timeframe],
            "limit": str(limit),
        }
        if since is not None:
            params["start"] = str(int(since.timestamp() * 1000))
        status, body = self.transport.get("https://api.bybit.com/v5/market/kline", params, 15)
        if status != 200:
            raise RuntimeError(f"bybit {status}")
        result = body.get("result", {})
        rows = result.get("list", []) if isinstance(result, dict) else []
        if not isinstance(rows, list):
            return []
        candles: list[Candle] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            opened = datetime.fromtimestamp(int(str(row[0])) / 1000, tz=UTC)
            candles.append(Candle(
                symbol=canonical_symbol(symbol),
                timeframe=timeframe,
                open_time=opened,
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                volume=float(row[5]),
                source=self.name,
            ))
        candles.sort(key=lambda candle: candle.open_time)
        return candles


class TwelveDataAdapter:
    name = "twelvedata"

    def __init__(self, transport: HttpGet, api_key: str, sleeper: Callable[[float], None] | None = None) -> None:
        self.transport = transport
        self.api_key = api_key
        self._sleeper = sleeper
        self._last: datetime | None = None

    def fetch_candles(
        self,
        symbol: str,
        timeframe: str,
        since: datetime | None,
        limit: int,
    ) -> list[Candle]:
        self._throttle()
        params = {
            "symbol": twelve_symbol(symbol),
            "interval": TWELVE_INTERVALS[timeframe],
            "outputsize": str(limit),
            "order": "ASC",
            "apikey": self.api_key,
        }
        if since is not None:
            params["start_date"] = since.strftime("%Y-%m-%d %H:%M:%S")
        status, body = self.transport.get("https://api.twelvedata.com/time_series", params, 20)
        if status != 200:
            raise RuntimeError(f"twelvedata {status}")
        values = body.get("values", [])
        if not isinstance(values, list):
            return []
        candles: list[Candle] = []
        for row in values:
            if not isinstance(row, dict):
                continue
            opened = datetime.fromisoformat(str(row["datetime"])).replace(tzinfo=UTC)
            candles.append(Candle(
                symbol=canonical_symbol(symbol),
                timeframe=timeframe,
                open_time=opened,
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("volume") or 0),
                source=self.name,
            ))
        candles.sort(key=lambda candle: candle.open_time)
        return candles

    def _throttle(self) -> None:
        now = datetime.now(UTC)
        if self._last is not None and self._sleeper is not None:
            wait = 10 - (now - self._last).total_seconds()
            if wait > 0:
                self._sleeper(wait)
        self._last = datetime.now(UTC)


class EmptyNews:
    def fetch(self, symbol: str, since: datetime) -> list[NewsItem]:
        del symbol, since
        return []


def drop_forming(candles: list[Candle], as_of: datetime, timeframe: str) -> list[Candle]:
    from tradedesk.core.clock import bar_close_time
    return [candle for candle in candles if bar_close_time(candle.open_time, timeframe) <= as_of]


def static_candles(symbol: str, timeframe: str, start: datetime, bars: int, price: float, step: float) -> list[Candle]:
    from tradedesk.core.clock import bar_delta
    candles: list[Candle] = []
    for index in range(bars):
        open_ = price + index * step
        close = open_ + step * 0.8
        high = close + abs(step) * 0.15
        low = open_ - abs(step) * 0.05
        candles.append(Candle(
            symbol=symbol,
            timeframe=timeframe,
            open_time=start + bar_delta(timeframe) * index,
            open=open_,
            high=max(high, open_, close),
            low=min(low, open_, close),
            close=close,
            volume=1000 + index,
            source="synthetic",
        ))
    return candles
