"""Binance public market data (ADR-002/008): klines and best bid/ask. No key, no account endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from warp.market.indicators import Candle, validate_series

BASE_URL = "https://api.binance.com"
TIMEOUT_S = 10.0
INTERVALS = {"H1": "1h", "H4": "4h", "D1": "1d", "M15": "15m"}


class BinanceDataError(RuntimeError):
    """Unexpected status or shape from the public API."""


class BinancePublicClient:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(base_url=BASE_URL, timeout=TIMEOUT_S)

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        if not path.startswith("/api/v3/") or path.split("/")[-1] not in {"klines", "bookTicker"}:
            raise BinanceDataError("only public market-data endpoints are allowed")
        r = self._client.get(path, params=params)
        if r.status_code != 200:
            raise BinanceDataError(f"binance HTTP {r.status_code}")
        return r.json()

    def klines(self, symbol: str, timeframe: str, limit: int) -> list[Candle]:
        rows = self._get("/api/v3/klines", {"symbol": symbol, "interval": INTERVALS[timeframe], "limit": limit})
        if not isinstance(rows, list):
            raise BinanceDataError("unexpected klines shape")
        out = []
        for row in rows:
            try:
                out.append(
                    Candle(
                        open_time=datetime.fromtimestamp(int(row[0]) / 1000, UTC),
                        open=float(row[1]),
                        high=float(row[2]),
                        low=float(row[3]),
                        close=float(row[4]),
                        volume=float(row[5]),
                    )
                )
            except (IndexError, TypeError, ValueError) as exc:
                raise BinanceDataError("malformed kline") from exc
        return validate_series(out)

    def book(self, symbol: str) -> tuple[float, float]:
        d = self._get("/api/v3/ticker/bookTicker", {"symbol": symbol})
        try:
            bid, ask = float(d["bidPrice"]), float(d["askPrice"])
        except (KeyError, TypeError, ValueError) as exc:
            raise BinanceDataError("malformed book ticker") from exc
        if bid <= 0 or ask < bid:
            raise BinanceDataError("invalid book ticker")
        return bid, ask
