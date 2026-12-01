"""Market data service (PR-010): fetch vendor candles, validate, persist with provenance, maintain snapshots."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from warp.market import indicators as ind
from warp.market.binance import BinancePublicClient
from warp.market.deriv_client import DerivPublicClient
from warp.market.indicators import Candle
from warp.market.registry import DataSource, Instrument

log = logging.getLogger("warp.market")
Conn = psycopg.Connection[Any]

TIMEFRAME = "H1"
GRANULARITY_S = 3600
HISTORY = 300
DERIV_OVERFETCH = 2  # Deriv counts wall-clock bars; ~2x covers weekend gaps for FX/XAU


@dataclass(frozen=True)
class MarketData:
    instrument: Instrument
    candles: list[Candle]  # includes the still-forming last candle
    bid: float | None
    ask: float | None
    fetched_at: datetime

    @property
    def closed(self) -> list[Candle]:
        """Closed candles only: analysis never uses the forming bar."""
        cutoff = self.fetched_at - timedelta(seconds=GRANULARITY_S)
        return [c for c in self.candles if c.open_time <= cutoff]

    @property
    def last_price(self) -> float:
        return self.candles[-1].close

    @property
    def session_open(self) -> bool:
        # A venue that printed no bar for 2 granularities is closed (FX/XAU weekend); crypto never closes.
        age = (self.fetched_at - self.candles[-1].open_time).total_seconds()
        return age < 2 * GRANULARITY_S

    @property
    def spread(self) -> float | None:
        return None if self.bid is None or self.ask is None else self.ask - self.bid


class MarketDataService:
    def __init__(self, deriv: DerivPublicClient | None = None, binance: BinancePublicClient | None = None) -> None:
        self.deriv = deriv or DerivPublicClient()
        self.binance = binance or BinancePublicClient()

    def fetch(self, instruments: list[Instrument], count: int = HISTORY) -> dict[str, MarketData]:
        now = datetime.now(UTC)
        out: dict[str, MarketData] = {}
        deriv = [i for i in instruments if i.source is DataSource.DERIV]
        if deriv:
            try:
                # Deriv's `count` spans wall-clock bars (weekend gaps included), so ask for more and trim. The
                # first returned bar can be a partial (unaligned open time): drop unaligned bars.
                got = self.deriv.candles_many([i.vendor_symbol for i in deriv], GRANULARITY_S, count * DERIV_OVERFETCH)
                for i in deriv:
                    bars = [c for c in got[i.vendor_symbol] if c.open_time.timestamp() % GRANULARITY_S == 0][-count:]
                    if bars:
                        out[i.symbol] = MarketData(i, bars, None, None, now)
            except Exception as exc:  # one vendor down must not block the other (§4 fallback)
                log.warning("deriv fetch failed", extra={"error": type(exc).__name__})
        for i in (i for i in instruments if i.source is DataSource.BINANCE):
            try:
                candles = self.binance.klines(i.vendor_symbol, TIMEFRAME, count)
                bid, ask = self.binance.book(i.vendor_symbol)
                if candles:
                    out[i.symbol] = MarketData(i, candles, bid, ask, now)
            except Exception as exc:
                log.warning("binance fetch failed", extra={"symbol": i.symbol, "error": type(exc).__name__})
        return out


def _d(v: float | None) -> Decimal | None:
    return None if v is None else Decimal(repr(v))


def persist(conn: Conn, md: MarketData, screen: dict[str, Any] | None = None) -> None:
    """Upsert candles and the instrument snapshot in one transaction."""
    i = md.instrument
    atr = ind.atr(md.closed)
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(
                """insert into public.candles (symbol, timeframe, open_time, open, high, low, close, volume, source)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (symbol, timeframe, open_time) do update
                     set open = excluded.open, high = excluded.high, low = excluded.low, close = excluded.close,
                         volume = excluded.volume, fetched_at = now()""",
                [
                    (
                        i.symbol,
                        TIMEFRAME,
                        c.open_time,
                        _d(c.open),
                        _d(c.high),
                        _d(c.low),
                        _d(c.close),
                        _d(c.volume),
                        i.source.value,
                    )
                    for c in md.candles
                ],
            )
        conn.execute(
            """insert into public.market_snapshots (symbol, market, source, last_price, bid, ask, spread, atr,
                   last_candle_at, as_of, session_open, screen)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, '{}'::jsonb))
               on conflict (symbol) do update set
                 last_price = excluded.last_price, bid = excluded.bid, ask = excluded.ask, spread = excluded.spread,
                 atr = excluded.atr, last_candle_at = excluded.last_candle_at, as_of = excluded.as_of,
                 session_open = excluded.session_open,
                 screen = case when %s::jsonb is null then market_snapshots.screen else excluded.screen end""",
            (
                i.symbol,
                i.market.value,
                i.source.value,
                _d(md.last_price),
                _d(md.bid),
                _d(md.ask),
                _d(md.spread),
                _d(atr),
                md.candles[-1].open_time,
                md.fetched_at,
                md.session_open,
                Jsonb(screen) if screen is not None else None,
                Jsonb(screen) if screen is not None else None,
            ),
        )
        # Keep storage bounded: ~2 weeks of H1 per symbol.
        conn.execute(
            "delete from public.candles where symbol = %s and timeframe = %s "
            "and open_time < now() - interval '21 days'",
            (i.symbol, TIMEFRAME),
        )


def load_candles(conn: Conn, symbol: str, limit: int = HISTORY) -> list[Candle]:
    rows = conn.execute(
        """select open_time, open, high, low, close, volume from public.candles
            where symbol = %s and timeframe = %s order by open_time desc limit %s""",
        (symbol, TIMEFRAME, limit),
    ).fetchall()
    return [
        Candle(r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), None if r[5] is None else float(r[5]))
        for r in reversed(rows)
    ]
