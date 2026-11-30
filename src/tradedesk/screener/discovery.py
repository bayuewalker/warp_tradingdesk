from __future__ import annotations

from typing import Any, Protocol

from tradedesk.core.markets import canonical_symbol, market_of


class Scanner(Protocol):
    def scan(self, market: str) -> list[dict[str, Any]]: ...


class TradingViewDiscovery:
    """Discovery only. Any scanner failure returns no extras and leaves the base universe intact."""

    def __init__(self, scanner: Scanner, min_volume: float, max_crypto: int, max_forex: int) -> None:
        self.scanner = scanner
        self.min_volume = min_volume
        self.max_crypto = max_crypto
        self.max_forex = max_forex

    def discover(self, base: set[str]) -> tuple[list[str], str | None]:
        found: list[str] = []
        try:
            for market in ("crypto", "forex", "cfd"):
                for row in self.scanner.scan(market):
                    symbol = canonical_symbol(str(row.get("symbol", "")))
                    raw_volume = row.get("volume") or 0
                    volume = float(raw_volume) if isinstance(raw_volume, (int, float)) else 0.0
                    if symbol in base or symbol in found:
                        continue
                    group = market_of(symbol)
                    if group == "crypto" and volume >= self.min_volume and _count(found, "crypto") < self.max_crypto:
                        found.append(symbol)
                    elif group == "forex" and _count(found, "forex") < self.max_forex:
                        found.append(symbol)
        except Exception:
            return [], "scanner_unavailable"
        return found, None


def _count(symbols: list[str], market: str) -> int:
    return sum(1 for symbol in symbols if market_of(symbol) == market)


def cross_check(local: float, remote: float, tolerance: float = 0.10) -> bool:
    if local == 0:
        return remote == 0
    return abs(remote - local) / abs(local) <= tolerance
