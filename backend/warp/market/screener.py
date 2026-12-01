"""Screening rules (§4, PR-012): TradingView scanner context + vendor-candle trend structure -> scored candidates.

Score 0..100 (threshold 65). Scanner values only shape the score; every price used later comes from vendor candles.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import psycopg
from psycopg.types.json import Jsonb

from warp.contracts.base import DirectionHint
from warp.contracts.jobs import Correlation, EntityType, JobEnvelope, JobType
from warp.market import indicators as ind
from warp.market.indicators import Candle
from warp.market.service import TIMEFRAME
from warp.market.tradingview import ScanRow
from warp.queue import postgres as queue

Conn = psycopg.Connection[Any]

THRESHOLD: Final = 65
MIN_BARS: Final = 210  # EMA200 + margin
COOLDOWN: Final = timedelta(hours=6)
OPEN_STATES: Final = ("DETECTED", "ANALYZING", "VALIDATING", "APPROVED", "PUBLISHED")


@dataclass(frozen=True)
class ScreenResult:
    symbol: str
    bias: DirectionHint
    score: int
    setup: str
    components: dict[str, int]
    bar_time: datetime

    @property
    def passed(self) -> bool:
        return self.bias is not DirectionHint.NEUTRAL and self.score >= THRESHOLD


def screen(symbol: str, closed: list[Candle], scan: ScanRow | None) -> ScreenResult | None:
    if len(closed) < MIN_BARS:
        return None
    closes = [c.close for c in closed]
    e20, e50, e200 = ind.ema(closes, 20)[-1], ind.ema(closes, 50)[-1], ind.ema(closes, 200)[-1]
    atr = ind.atr(closed) or 0.0
    rsi = ind.rsi(closes) or 50.0
    last = closes[-1]
    bull_stack, bear_stack = e20 > e50 > e200 and last > e50, e20 < e50 < e200 and last < e50
    rec = scan.recommend_all if scan else 0.0
    if bull_stack and rec >= 0:
        bias = DirectionHint.BULLISH
    elif bear_stack and rec <= 0:
        bias = DirectionHint.BEARISH
    elif scan and abs(rec) >= 0.5:
        bias = DirectionHint.BULLISH if rec > 0 else DirectionHint.BEARISH
    else:
        bias = DirectionHint.NEUTRAL
    sign = 1 if bias is DirectionHint.BULLISH else -1
    c: dict[str, int] = {}
    if bias is not DirectionHint.NEUTRAL:
        c["ema_stack"] = 30 if (bull_stack if sign > 0 else bear_stack) else 0
        c["tv_recommend"] = round(30 * max(0.0, sign * rec))
        c["tv_ma_agree"] = 10 if scan and sign * scan.recommend_ma > 0.3 else 0
        c["trend_strength"] = 15 if scan and scan.adx >= 25 else 8 if scan and scan.adx >= 20 else 0
        c["rsi_room"] = 10 if (45 <= rsi <= 68 if sign > 0 else 32 <= rsi <= 55) else 0
        dist = abs(last - e20) / atr if atr else 99.0
        c["pullback_to_ema20"] = 5 if dist <= 0.6 else 0
    score = min(100, sum(c.values()))
    if bias is DirectionHint.NEUTRAL:
        setup = "No directional structure"
    elif c.get("pullback_to_ema20"):
        setup = "EMA 20/50/200 trend pullback to EMA20"
    elif c.get("ema_stack"):
        setup = "EMA 20/50/200 trend continuation"
    else:
        setup = "Scanner momentum without EMA alignment"
    return ScreenResult(symbol, bias, score, setup, c, closed[-1].open_time)


def record(conn: Conn, res: ScreenResult, market: str, now: datetime | None = None) -> uuid.UUID | None:
    """Persist the screener hit and, if it passes the gate and no cooldown applies, a DETECTED signal + analysis job.

    Returns the new signal id, or None. Idempotent per symbol and closed bar (dedupe key)."""
    now = now or datetime.now(UTC)
    if res.bias is DirectionHint.NEUTRAL:
        return None
    key = f"scan:{res.symbol}:{TIMEFRAME}:{res.bar_time.isoformat()}"
    with conn.transaction():
        blocked = None
        if res.passed:
            row = conn.execute(
                """select state from public.signals where instrument = %s and
                     (state = any(%s) or (published_at is not null and published_at > %s))
                   order by created_at desc limit 1""",
                (res.symbol, list(OPEN_STATES), now - COOLDOWN),
            ).fetchone()
            blocked = row[0] if row else None
        gate = "PASSED" if res.passed and not blocked else ("COOLDOWN" if res.passed else "BELOW_THRESHOLD")
        event_id = uuid.uuid4()
        inserted = conn.execute(
            """insert into public.candidate_events (event_id, source, symbol, market, timeframe, event_type,
                   direction_hint, event_timestamp, received_timestamp, dedupe_key, raw_payload)
               values (%s, 'TRADINGVIEW_SCANNER', %s, %s, %s, 'SCREENER_HIT', %s, %s, %s, %s, %s)
               on conflict (dedupe_key) do nothing returning event_id""",
            (
                event_id,
                res.symbol,
                market,
                TIMEFRAME,
                res.bias.value,
                res.bar_time,
                now,
                key,
                Jsonb(
                    {
                        "score": res.score,
                        "setup": res.setup,
                        "gate": gate,
                        "threshold": THRESHOLD,
                        "components": res.components,
                    }
                ),
            ),
        ).fetchone()
        if inserted is None or gate != "PASSED":
            return None
        signal_id = conn.execute(
            """insert into public.signals (candidate_event_id, instrument, market, timeframe, setup, confidence_score)
               values (%s, %s, %s, %s, %s, null) returning signal_id""",
            (event_id, res.symbol, market, TIMEFRAME, res.setup),
        ).fetchone()
        assert signal_id is not None  # noqa: S101 - insert ... returning always yields a row
        sid: uuid.UUID = signal_id[0]
        queue.enqueue(
            conn,
            JobEnvelope(
                job_id=uuid.uuid4(),
                job_type=JobType.ANALYZE_CANDIDATE,
                entity_type=EntityType.SIGNAL,
                entity_id=sid,
                idempotency_key=f"analyze:{sid}",
                max_attempts=2,
                priority=3,
                created_at=now,
                available_at=now,
                correlation=Correlation(event_id=event_id, signal_id=sid),
            ),
            {"score": res.score, "bias": res.bias.value, "components": res.components},
        )
        return sid


def as_dict(res: ScreenResult) -> dict[str, Any]:
    d = asdict(res)
    d["bias"] = res.bias.value
    d["bar_time"] = res.bar_time.isoformat()
    return d
