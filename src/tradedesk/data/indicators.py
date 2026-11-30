from __future__ import annotations

from tradedesk.core.schemas import Candle, IndicatorSnapshot


def ema_series(values: list[float], period: int) -> list[float]:
    if len(values) < period or period < 1:
        return []
    seed = sum(values[:period]) / period
    k = 2 / (period + 1)
    out = [seed]
    for value in values[period:]:
        out.append(value * k + out[-1] * (1 - k))
    return out


def ema_last(values: list[float], period: int) -> float | None:
    series = ema_series(values, period)
    if not series:
        return None
    return series[-1]


def rsi_last(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    gains: list[float] = []
    losses: list[float] = []
    for previous, current in zip(closes, closes[1:], strict=False):
        delta = current - previous
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:], strict=False):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def macd_hist_pair(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[float, float] | None:
    slow_series = ema_series(closes, slow)
    fast_series = ema_series(closes, fast)
    if len(slow_series) < signal + 1 or len(fast_series) < signal + 1:
        return None
    offset = len(fast_series) - len(slow_series)
    macd_line = [fast_series[index + offset] - slow_series[index] for index in range(len(slow_series))]
    signal_line = ema_series(macd_line, signal)
    if len(signal_line) < 2:
        return None
    hist = [macd_line[len(macd_line) - len(signal_line) + index] - signal_line[index] for index in range(len(signal_line))]
    return hist[-1], hist[-2]


def true_ranges(candles: list[Candle]) -> list[float]:
    ranges: list[float] = []
    previous_close = candles[0].close
    for candle in candles[1:]:
        ranges.append(max(
            candle.high - candle.low,
            abs(candle.high - previous_close),
            abs(candle.low - previous_close),
        ))
        previous_close = candle.close
    return ranges


def wilder(values: list[float], period: int) -> list[float]:
    if len(values) < period:
        return []
    current = sum(values[:period])
    out = [current]
    for value in values[period:]:
        current = current - (current / period) + value
        out.append(current)
    return out


def atr_series(candles: list[Candle], period: int = 14) -> list[float]:
    smoothed = wilder(true_ranges(candles), period)
    return [value / period for value in smoothed]


def adx_last(candles: list[Candle], period: int = 14) -> float | None:
    if len(candles) < period * 2 + 1:
        return None
    tr_list: list[float] = []
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    for previous, current in zip(candles, candles[1:], strict=False):
        up = current.high - previous.high
        down = previous.low - current.low
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr_list.append(max(
            current.high - current.low,
            abs(current.high - previous.close),
            abs(current.low - previous.close),
        ))
    tr_s = wilder(tr_list, period)
    plus_s = wilder(plus_dm, period)
    minus_s = wilder(minus_dm, period)
    dx: list[float] = []
    for tr_value, plus, minus in zip(tr_s, plus_s, minus_s, strict=False):
        if tr_value == 0:
            dx.append(0.0)
            continue
        plus_di = 100 * plus / tr_value
        minus_di = 100 * minus / tr_value
        total = plus_di + minus_di
        dx.append(0.0 if total == 0 else 100 * abs(plus_di - minus_di) / total)
    smoothed = wilder(dx, period)
    if not smoothed:
        return None
    return smoothed[-1] / period


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def snapshot(candles: list[Candle]) -> IndicatorSnapshot | None:
    if len(candles) < 210:
        return None
    closes = [candle.close for candle in candles]
    ema20 = ema_last(closes, 20)
    ema50 = ema_last(closes, 50)
    ema200 = ema_last(closes, 200)
    rsi = rsi_last(closes, 14)
    macd = macd_hist_pair(closes)
    adx = adx_last(candles, 14)
    atrs = atr_series(candles, 14)
    if None in {ema20, ema50, ema200, rsi, adx} or macd is None or len(atrs) < 20:
        return None
    assert ema20 is not None and ema50 is not None and ema200 is not None
    assert rsi is not None and adx is not None
    atr = atrs[-1]
    close = closes[-1]
    atr_percent = 0.0 if close == 0 else atr / close * 100
    recent_percent = []
    for candle, value in zip(candles[-len(atrs):], atrs, strict=False):
        recent_percent.append(0.0 if candle.close == 0 else value / candle.close * 100)
    window = recent_percent[-100:]
    volumes = [candle.volume for candle in candles]
    baseline = volumes[-21:-1]
    rel_volume = volumes[-1] / (sum(baseline) / len(baseline)) if baseline and sum(baseline) else 0.0
    prior = candles[-21:-1]
    return IndicatorSnapshot(
        ema20=ema20,
        ema50=ema50,
        ema200=ema200,
        rsi14=rsi,
        macd_hist=macd[0],
        macd_hist_prev=macd[1],
        adx14=adx,
        atr14=atr,
        atr_percent=atr_percent,
        rel_volume=rel_volume,
        atr_20_avg=sum(atrs[-20:]) / 20,
        atr_percent_p20=percentile(window, 0.20),
        atr_percent_p80=percentile(window, 0.80),
        prior_high_20=max(candle.high for candle in prior),
        prior_low_20=min(candle.low for candle in prior),
        close=close,
    )
