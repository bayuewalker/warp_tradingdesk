"""Canonical symbol registry (§4, PR-009): the MVP universe and where each instrument's data comes from (ADR-008)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from warp.contracts.base import Market


class DataSource(StrEnum):
    DERIV = "DERIV"  # public WS, market data only (warp.market.deriv)
    BINANCE = "BINANCE"  # public REST klines / book ticker


@dataclass(frozen=True)
class Instrument:
    symbol: str
    market: Market
    source: DataSource
    vendor_symbol: str
    tv_ticker: str
    tv_screener: str
    decimals: int
    unit: str
    # Max acceptable spread as a fraction of ATR (risk rule SPREAD_TOO_WIDE). Deriv candles carry no spread.
    max_spread_atr: Decimal = Decimal("0.25")

    def fmt(self, value: Decimal | float) -> str:
        return f"{Decimal(str(value)):.{self.decimals}f}"


UNIVERSE: Final[tuple[Instrument, ...]] = (
    Instrument("XAUUSD", Market.METAL, DataSource.DERIV, "frxXAUUSD", "OANDA:XAUUSD", "cfd", 2, "oz"),
    Instrument("EURUSD", Market.FOREX, DataSource.DERIV, "frxEURUSD", "FX:EURUSD", "forex", 5, "lot"),
    Instrument("GBPUSD", Market.FOREX, DataSource.DERIV, "frxGBPUSD", "FX:GBPUSD", "forex", 5, "lot"),
    Instrument("USDJPY", Market.FOREX, DataSource.DERIV, "frxUSDJPY", "FX:USDJPY", "forex", 3, "lot"),
    Instrument("BTCUSDT", Market.CRYPTO_SPOT, DataSource.BINANCE, "BTCUSDT", "BINANCE:BTCUSDT", "crypto", 2, "BTC"),
    Instrument("ETHUSDT", Market.CRYPTO_SPOT, DataSource.BINANCE, "ETHUSDT", "BINANCE:ETHUSDT", "crypto", 2, "ETH"),
    Instrument("SOLUSDT", Market.CRYPTO_SPOT, DataSource.BINANCE, "SOLUSDT", "BINANCE:SOLUSDT", "crypto", 3, "SOL"),
)

BY_SYMBOL: Final[dict[str, Instrument]] = {i.symbol: i for i in UNIVERSE}


def get(symbol: str) -> Instrument:
    try:
        return BY_SYMBOL[symbol]
    except KeyError:
        raise KeyError(f"{symbol} is not in the configured universe") from None
