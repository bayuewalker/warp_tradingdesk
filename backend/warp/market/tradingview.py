"""TradingView public scanner (ADR-002): screening context only. Values here are NEVER used as entry/SL/TP prices."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import httpx

from warp.market.registry import Instrument

BASE_URL = "https://scanner.tradingview.com"
TIMEOUT_S = 10.0
COLUMNS = ("Recommend.All|60", "Recommend.MA|60", "RSI|60", "ADX|60", "close", "change")


@dataclass(frozen=True)
class ScanRow:
    recommend_all: float
    recommend_ma: float
    rsi: float
    adx: float
    close: float
    change_pct: float


class ScannerError(RuntimeError):
    """Scanner unavailable or returned an unknown shape (callers fall back to candle-only screening)."""


def _finite(v: Any) -> float:
    if not isinstance(v, int | float) or isinstance(v, bool) or not math.isfinite(v):
        raise ScannerError("non-numeric scanner value")
    return float(v)


def parse(payload: Any, tickers: dict[str, str]) -> dict[str, ScanRow]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ScannerError("unexpected scanner shape")
    out: dict[str, ScanRow] = {}
    for row in payload["data"]:
        if not isinstance(row, dict) or row.get("s") not in tickers or not isinstance(row.get("d"), list):
            continue
        d = row["d"]
        if len(d) != len(COLUMNS):
            raise ScannerError("scanner column count mismatch")
        try:
            vals = [_finite(x) for x in d]
        except ScannerError:
            continue  # one symbol with a null field is skipped, not coerced
        if not -1 <= vals[0] <= 1 or not -1 <= vals[1] <= 1:
            raise ScannerError("recommendation out of range")
        out[tickers[row["s"]]] = ScanRow(*vals)
    return out


class TradingViewScanner:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(
            base_url=BASE_URL, timeout=TIMEOUT_S, headers={"User-Agent": "warp-tradingdesk/0.1 (+screening only)"}
        )

    def scan(self, instruments: list[Instrument]) -> dict[str, ScanRow]:
        groups: dict[str, dict[str, str]] = defaultdict(dict)
        for i in instruments:
            groups[i.tv_screener][i.tv_ticker] = i.symbol
        out: dict[str, ScanRow] = {}
        for screener, tickers in groups.items():
            body = {"symbols": {"tickers": list(tickers)}, "columns": list(COLUMNS)}
            try:
                r = self._client.post(f"/{screener}/scan", json=body)
            except httpx.HTTPError as exc:
                raise ScannerError(f"scanner request failed: {type(exc).__name__}") from exc
            if r.status_code != 200:
                raise ScannerError(f"scanner HTTP {r.status_code}")
            out.update(parse(r.json(), tickers))
        return out
