from __future__ import annotations

from datetime import datetime
from typing import Any

from tradedesk.core.schemas import Candle, SignalDraft


def _risk(direction: str, entry: float, stop: float) -> float:
    value = (entry - stop) if direction == "LONG" else (stop - entry)
    return value if value > 0 else 0.0


def _hits(candle: Candle, price: float) -> bool:
    return candle.low <= price <= candle.high


def simulate(
    draft: SignalDraft,
    future: list[Candle],
    spread: float,
    time_stop_bars: int,
    slippage_atr: float,
) -> dict[str, Any]:
    """Conservative paper fill. A candle that touches the stop and a target is a stop."""
    ordered = [candle for candle in future if candle.open_time > draft.signal_bar_time]
    ordered.sort(key=lambda candle: candle.open_time)
    if draft.status == "HELD":
        return {"close_reason": "HELD", "realised_r": None, "cost_r": 0.0, "exit_legs": []}

    risk = _risk(draft.direction, draft.entry.price, draft.stop_loss)
    if risk <= 0:
        return {"close_reason": "INVALIDATED", "realised_r": None, "cost_r": 0.0, "exit_legs": []}
    cost_r = spread / risk
    valid_until = draft.entry.valid_until
    entry_price: float | None = None
    entry_time: datetime | None = None
    stop = draft.stop_loss
    targets = list(draft.take_profit)
    remaining = 1.0
    realised = 0.0
    legs: list[dict[str, Any]] = []
    tp1_done = False
    bars_open = 0

    for candle in ordered:
        if entry_price is None:
            if valid_until is not None and candle.open_time >= valid_until:
                return _done("EXPIRED", None, cost_r, legs, None, None)
            if draft.entry.type == "LIMIT":
                if _stopped_before_fill(draft.direction, candle, draft.stop_loss):
                    return _done("INVALIDATED", None, cost_r, legs, None, None)
                if _hits(candle, draft.entry.price):
                    entry_price = draft.entry.price
                    entry_time = candle.open_time
                else:
                    continue
            else:
                slip = slippage_atr * draft.atr
                entry_price = candle.open + slip if draft.direction == "LONG" else candle.open - slip
                entry_time = candle.open_time
                risk = _risk(draft.direction, entry_price, stop)
                if risk <= 0:
                    return _done("INVALIDATED", None, 0.0, legs, entry_time, entry_price)
                cost_r = spread / risk

        bars_open += 1
        stop_hit = _hits(candle, stop)
        target_hit = None
        for target in targets:
            if _hits(candle, target.price):
                target_hit = target
                break
        if stop_hit:
            leg_r = _r(draft.direction, entry_price, stop, stop)
            realised += remaining * leg_r
            legs.append({"price": stop, "share": remaining, "reason": "SL" if not tp1_done else "BE"})
            reason = "CLOSED_BE" if tp1_done and abs(stop - entry_price) < 1e-9 else "CLOSED_SL"
            if tp1_done and abs(stop - entry_price) < 1e-9:
                reason = "CLOSED_BE"
            return _done(reason, realised - cost_r, cost_r, legs, entry_time, entry_price)
        if target_hit is not None and not tp1_done:
            realised += 0.5 * target_hit.r
            remaining = 0.5
            tp1_done = True
            stop = entry_price
            legs.append({"price": target_hit.price, "share": 0.5, "reason": "TP1"})
            targets = [item for item in targets if item.price != target_hit.price]
            if not targets:
                return _done("CLOSED_TP", realised - cost_r, cost_r, legs, entry_time, entry_price)
            continue
        if target_hit is not None and tp1_done:
            realised += remaining * target_hit.r
            legs.append({"price": target_hit.price, "share": remaining, "reason": "TP2"})
            return _done("CLOSED_TP", realised - cost_r, cost_r, legs, entry_time, entry_price)
        if bars_open >= time_stop_bars:
            unit = _risk(draft.direction, draft.entry.price, draft.stop_loss) or risk
            close_r = _signed(draft.direction, candle.close, entry_price) / unit
            realised += remaining * close_r
            legs.append({"price": candle.close, "share": remaining, "reason": "TIME"})
            return _done("CLOSED_TIME", realised - cost_r, cost_r, legs, entry_time, entry_price)

    if entry_price is None:
        return _done("PENDING_ENTRY", None, cost_r, legs, None, None)
    return {
        "close_reason": "OPEN" if not tp1_done else "TP1_HIT",
        "realised_r": None,
        "cost_r": cost_r,
        "exit_legs": legs,
        "entry_fill_time": entry_time,
        "entry_fill_price": entry_price,
        "live_stop": stop,
    }


def _signed(direction: str, exit_price: float, entry: float) -> float:
    return (exit_price - entry) if direction == "LONG" else (entry - exit_price)


def _r(direction: str, entry: float, stop: float, exit_price: float) -> float:
    risk = _risk(direction, entry, stop)
    if risk == 0:
        return 0.0
    return _signed(direction, exit_price, entry) / risk


def _stopped_before_fill(direction: str, candle: Candle, stop: float) -> bool:
    if direction == "LONG":
        return candle.close < stop
    return candle.close > stop


def _done(
    reason: str,
    realised: float | None,
    cost_r: float,
    legs: list[dict[str, Any]],
    entry_time: datetime | None,
    entry_price: float | None,
) -> dict[str, Any]:
    return {
        "close_reason": reason,
        "realised_r": None if realised is None else round(realised, 4),
        "cost_r": round(cost_r, 4),
        "exit_legs": legs,
        "entry_fill_time": entry_time,
        "entry_fill_price": entry_price,
    }


def expectancy(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def profit_factor(values: list[float]) -> float:
    gains = sum(value for value in values if value > 0)
    losses = abs(sum(value for value in values if value < 0))
    if losses == 0:
        return gains if gains else 0.0
    return gains / losses


def max_drawdown(values: list[float]) -> float:
    equity = 0.0
    peak = 0.0
    worst = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        worst = min(worst, equity - peak)
    return abs(worst)


def bootstrap_mean_ci(values: list[float], iterations: int = 1000, seed: int = 7) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    state = seed
    means: list[float] = []
    count = len(values)
    for _ in range(iterations):
        total = 0.0
        for _ in range(count):
            state = (1103515245 * state + 12345) % (2**31)
            total += values[state % count]
        means.append(total / count)
    means.sort()
    low = means[int(0.025 * (iterations - 1))]
    high = means[int(0.975 * (iterations - 1))]
    return low, high


# Registered before any soak result is inspected. Do not tune these to a result.
MIN_CLOSED = 100
MIN_EXPECTANCY = 0.15
MIN_PROFIT_FACTOR = 1.3
MAX_SYMBOL_SHARE = 0.40
MIN_POSITIVE_GROUPS = 2


def evaluate_edge(records: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [row for row in records if isinstance(row.get("realised_r"), float)]
    reasons: list[str] = []
    if len(closed) < MIN_CLOSED:
        reasons.append("SAMPLE")
    values = [float(row["realised_r"]) for row in closed]
    expect = expectancy(values)
    factor = profit_factor(values)
    if len(closed) >= MIN_CLOSED and expect < MIN_EXPECTANCY:
        reasons.append("EXPECTANCY")
    if len(closed) >= MIN_CLOSED and factor < MIN_PROFIT_FACTOR:
        reasons.append("PROFIT_FACTOR")
    by_symbol: dict[str, float] = {}
    by_group: dict[str, float] = {}
    net = sum(values)
    for row, value in zip(closed, values, strict=False):
        symbol = str(row.get("symbol", ""))
        group = str(row.get("market", ""))
        by_symbol[symbol] = by_symbol.get(symbol, 0.0) + value
        by_group[group] = by_group.get(group, 0.0) + value
    if net > 0:
        for symbol, share in by_symbol.items():
            if share / net > MAX_SYMBOL_SHARE:
                reasons.append(f"CONCENTRATION:{symbol}")
                break
    positive_groups = sum(1 for total in by_group.values() if total > 0)
    if len(closed) >= MIN_CLOSED and positive_groups < MIN_POSITIVE_GROUPS:
        reasons.append("GROUPS")
    low, high = bootstrap_mean_ci(values)
    return {
        "pass": not reasons and len(closed) >= MIN_CLOSED,
        "reasons": reasons,
        "closed": len(closed),
        "expectancy": expect,
        "profit_factor": factor,
        "max_drawdown": max_drawdown(values),
        "mean_ci": [low, high],
        "thresholds": {
            "min_closed": MIN_CLOSED,
            "min_expectancy": MIN_EXPECTANCY,
            "min_profit_factor": MIN_PROFIT_FACTOR,
            "max_symbol_share": MAX_SYMBOL_SHARE,
            "min_positive_groups": MIN_POSITIVE_GROUPS,
        },
    }


def _group(records: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    buckets: dict[str, list[float]] = {}
    for row in records:
        name = str(row.get(key, ""))
        value = row.get("realised_r")
        if not isinstance(value, float):
            continue
        buckets.setdefault(name, []).append(value)
    grouped: list[dict[str, Any]] = []
    for name, series in sorted(buckets.items()):
        wins = sum(1 for item in series if item > 0)
        grouped.append({
            "name": name,
            "count": len(series),
            "average_r": expectancy(series),
            "win_rate": (wins / len(series)) if series else 0.0,
        })
    return grouped


def performance_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [row for row in records if isinstance(row.get("realised_r"), float)]
    values = [float(row["realised_r"]) for row in closed]
    wins = sum(1 for value in values if value > 0)
    dated = sorted((row for row in closed if str(row.get("at", ""))), key=lambda row: str(row["at"]))
    sequence = dated or closed
    equity = 0.0
    curve: list[dict[str, Any]] = []
    for row in dated:
        equity += float(row["realised_r"])
        curve.append({"at": str(row["at"]), "equity_r": round(equity, 4)})
    unrealised = [float(row["unrealised_r"]) for row in records if isinstance(row.get("unrealised_r"), float)]
    partial = [float(row["partial_realised_r"]) for row in records if isinstance(row.get("partial_realised_r"), float)]
    closed_total = round(sum(values), 4) if values else None
    partial_total = round(sum(partial), 4) if partial else None
    booked = [item for item in (closed_total, partial_total) if item is not None]
    return {
        "count": len(values),
        "win_rate": (wins / len(values)) if values else 0.0,
        "average_r": expectancy(values),
        "expectancy": expectancy(values),
        "profit_factor": profit_factor(values),
        "max_drawdown": max_drawdown([float(row["realised_r"]) for row in sequence]),
        "realised_r": round(sum(booked), 4) if booked else None,
        "partial_realised_r": partial_total,
        "unrealised_r": round(sum(unrealised), 4) if unrealised else None,
        "equity_curve": curve,
        "by_symbol": _group(closed, "symbol"),
        "by_timeframe": _group(closed, "timeframe"),
        "trades": [
            {
                "symbol": str(row.get("symbol", "")),
                "timeframe": str(row.get("timeframe", "")),
                "realised_r": float(row["realised_r"]),
                "close_reason": str(row.get("close_reason", "")),
                "at": str(row.get("at", "")),
            }
            for row in sequence
        ],
        "edge": evaluate_edge(records),
    }


def bars_for(timeframe: str, config: dict[str, Any]) -> int:
    table = config.get("time_stop_bars", {})
    if isinstance(table, dict) and timeframe in table:
        return int(table[timeframe])
    return 24 if timeframe == "1H" else 12

