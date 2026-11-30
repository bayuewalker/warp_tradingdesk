from __future__ import annotations

from tradedesk.core.markets import market_of
from tradedesk.core.schemas import ComponentScore, Direction, IndicatorSnapshot, ScoredCandidate


def _trend(snap: IndicatorSnapshot, direction: str) -> float:
    if direction == "LONG":
        aligned = snap.ema20 > snap.ema50 > snap.ema200
        above = snap.close > snap.ema50
    else:
        aligned = snap.ema20 < snap.ema50 < snap.ema200
        above = snap.close < snap.ema50
    return (20.0 if aligned else 0.0) + (5.0 if above else 0.0) + (10.0 if snap.adx14 >= 20 else 0.0)


def _momentum(snap: IndicatorSnapshot, direction: str) -> float:
    if direction == "LONG":
        rsi_ok = 50 <= snap.rsi14 <= 70
        macd_ok = snap.macd_hist > 0 and snap.macd_hist > snap.macd_hist_prev
    else:
        rsi_ok = 30 <= snap.rsi14 <= 50
        macd_ok = snap.macd_hist < 0 and snap.macd_hist < snap.macd_hist_prev
    return (15.0 if rsi_ok else 0.0) + (10.0 if macd_ok else 0.0)


def _participation(snap: IndicatorSnapshot, market: str) -> float:
    if market == "crypto":
        return 15.0 if snap.rel_volume >= 1.2 else 0.0
    return 15.0 if snap.atr14 >= snap.atr_20_avg else 0.0


def _volatility(snap: IndicatorSnapshot) -> float:
    if snap.atr_percent_p20 <= snap.atr_percent <= snap.atr_percent_p80:
        return 15.0
    return 0.0


def _structure(snap: IndicatorSnapshot, direction: str) -> float:
    if direction == "LONG":
        breakout = snap.close > snap.prior_high_20
        pullback = snap.ema20 > snap.ema50 > snap.ema200 and abs(snap.close - snap.ema20) <= 0.5 * snap.atr14
    else:
        breakout = snap.close < snap.prior_low_20
        pullback = snap.ema20 < snap.ema50 < snap.ema200 and abs(snap.close - snap.ema20) <= 0.5 * snap.atr14
    if breakout:
        return 10.0
    if pullback:
        return 7.0
    return 0.0


def score_direction(snap: IndicatorSnapshot, market: str, direction: str) -> ComponentScore:
    return ComponentScore(
        trend=_trend(snap, direction),
        momentum=_momentum(snap, direction),
        participation=_participation(snap, market),
        volatility=_volatility(snap),
        structure=_structure(snap, direction),
    )


def score_symbol(
    symbol: str,
    timeframe: str,
    snap: IndicatorSnapshot,
    pass_score: float,
    discovery: bool = False,
) -> ScoredCandidate:
    market = market_of(symbol)
    long_parts = score_direction(snap, market, "LONG")
    short_parts = score_direction(snap, market, "SHORT")
    long_score = long_parts.total
    short_score = short_parts.total
    ambiguous = long_score >= pass_score and short_score >= pass_score
    direction: Direction | None
    if ambiguous or (long_score < pass_score and short_score < pass_score):
        direction = None
        chosen = long_parts if long_score >= short_score else short_parts
        score = max(long_score, short_score)
    elif long_score >= short_score:
        direction = "LONG"
        chosen = long_parts
        score = long_score
    else:
        direction = "SHORT"
        chosen = short_parts
        score = short_score
    return ScoredCandidate(
        symbol=symbol,
        market=market,
        timeframe=timeframe,
        direction=direction,
        score=score,
        long_score=long_score,
        short_score=short_score,
        ambiguous=ambiguous,
        components=chosen,
        short_components=short_parts,
        snapshot=snap,
        discovery=discovery,
    )


def select_top(
    scored: list[ScoredCandidate],
    top_n: int,
    pass_score: float,
    priority_symbol: str,
    reserved_slots: int,
) -> list[ScoredCandidate]:
    eligible = [
        item for item in scored
        if item.direction is not None and not item.ambiguous and item.score >= pass_score
    ]
    eligible.sort(key=lambda item: item.score, reverse=True)
    priority = [item for item in eligible if item.symbol == priority_symbol]
    others = [item for item in eligible if item.symbol != priority_symbol]
    selected: list[ScoredCandidate] = []
    if reserved_slots > 0 and priority:
        selected.extend(priority[:reserved_slots])
    for item in others:
        if len(selected) >= top_n:
            break
        selected.append(item)
    return selected[:top_n]
