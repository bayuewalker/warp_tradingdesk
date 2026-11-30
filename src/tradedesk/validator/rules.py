from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from tradedesk.core.clock import add_bars
from tradedesk.core.markets import currencies, usd_direction
from tradedesk.core.schemas import (
    ACTIVE_STATUSES,
    AgentDecision,
    Entry,
    ScoredCandidate,
    SignalDraft,
    TakeProfit,
    ValidationResult,
    new_id,
    short_id_from,
)
from tradedesk.validator.confidence import confidence_score
from tradedesk.validator.levels import cap_target, clamp_distance, reward_multiple


class SeenSignal:
    def __init__(self, symbol: str, direction: str, status: str, signal_bar_time: datetime) -> None:
        self.symbol = symbol
        self.direction = direction
        self.status = status
        self.signal_bar_time = signal_bar_time


def validate(
    candidate: ScoredCandidate,
    decision: AgentDecision,
    config: dict[str, Any],
    now: datetime,
    bar_open: datetime,
    history: list[SeenSignal],
    published_today: int,
    spread: float,
    blackout_until: datetime | None,
    paused: bool,
    quiet: bool,
    news_status: str,
    prefilter_version: str,
) -> ValidationResult:
    reasons: list[str] = []
    checks: dict[str, object] = {"agent_action": decision.action, "news_status": news_status}
    if candidate.direction is None or decision.action == "NO_TRADE" or not decision.pm_approved:
        return _fail(["AGENT_NO_TRADE"], checks)
    if decision.action != candidate.direction:
        return _fail(["AGENT_NO_TRADE"], checks)
    if decision.entry is None or decision.stop_loss is None or not decision.take_profit:
        return _fail(["AGENT_LEVELS_INVALID"], checks)

    direction = decision.action
    agrees = _agrees(decision)
    if decision.mode == "lite":
        score_agrees = 2 if agrees >= 1 else 0
        if agrees < 1:
            reasons.append("AGENT_SPLIT")
    else:
        score_agrees = agrees
        if agrees == 0:
            reasons.append("AGENT_SPLIT")

    entry_price = decision.entry.price
    stop = decision.stop_loss
    reference = candidate.snapshot.close
    atr = candidate.snapshot.atr14
    risk = (entry_price - stop) if direction == "LONG" else (stop - entry_price)
    band = config.get("sl_atr_band", [0.5, 3.0])
    low_mult, high_mult = (float(band[0]), float(band[1])) if isinstance(band, list) else (0.5, 3.0)
    new_risk, clamped, band_reason = clamp_distance(
        risk, atr, low_mult, high_mult, float(config.get("max_adjust_pct", 50))
    )
    if band_reason:
        return _fail([band_reason], checks)
    levels_adjusted = clamped
    stop = entry_price - new_risk if direction == "LONG" else entry_price + new_risk

    entry_cfg = config["entry"] if isinstance(config.get("entry"), dict) else {}
    if decision.entry.type == "LIMIT":
        pullback = (reference - entry_price) if direction == "LONG" else (entry_price - reference)
        limit_atr = float(entry_cfg.get("limit_max_dist_atr", 1.0))
        if pullback < 0 or pullback > limit_atr * atr:
            reasons.append("AGENT_LEVELS_INVALID")
    elif abs(entry_price - reference) > float(entry_cfg.get("market_max_drift_atr", 0.3)) * atr:
        entry_price = reference
        levels_adjusted = True
        if direction == "LONG":
            stop = entry_price - new_risk
        else:
            stop = entry_price + new_risk

    max_tp = float(config.get("tp_max_atr", 6.0)) * atr
    targets: list[float] = []
    for raw_target in decision.take_profit[:2]:
        capped, changed, problem = cap_target(direction, entry_price, raw_target, max_tp)
        if problem:
            reasons.append(problem)
            continue
        levels_adjusted = levels_adjusted or changed
        targets.append(capped)
    targets = sorted(targets) if direction == "LONG" else sorted(targets, reverse=True)
    if not targets:
        reasons.append("AGENT_LEVELS_INVALID")
    else:
        first_r = reward_multiple(direction, entry_price, stop, targets[0])
        if first_r < float(config.get("min_rr", 1.5)):
            reasons.append("RR_LOW")
    if not targets:
        return _fail(_unique(reasons), checks)

    risk_now = abs(entry_price - stop)
    share = float(config.get("spread_max_share_of_stop", 0.10))
    if risk_now <= 0 or spread / risk_now > share:
        reasons.append("SPREAD_HIGH")
    if blackout_until is not None and now <= blackout_until:
        reasons.append("NEWS_BLACKOUT")

    caps = config["caps"] if isinstance(config.get("caps"), dict) else {}
    cooldown_bars = int(config.get("cooldown_bars", 8))
    cutoff = add_bars(bar_open, candidate.timeframe, -cooldown_bars)
    for item in history:
        if item.symbol != candidate.symbol or item.direction != direction:
            continue
        if item.status == "REJECTED":
            continue
        if item.status in ACTIVE_STATUSES or item.signal_bar_time >= cutoff:
            reasons.append("COOLDOWN")
            break
    active = [item for item in history if item.status in ACTIVE_STATUSES]
    if len(active) >= int(caps.get("max_active", 5)):
        reasons.append("MAX_ACTIVE")
    if published_today >= int(caps.get("per_day", 10)):
        reasons.append("DAILY_CAP")
    exposure = usd_direction(candidate.symbol, direction)
    if exposure is not None:
        same = sum(
            1 for item in active if usd_direction(item.symbol, item.direction) == exposure
        )
        if same >= int(caps.get("usd_direction", 2)):
            reasons.append("CORRELATION_CAP")

    penalties_cfg = config["penalties"] if isinstance(config.get("penalties"), dict) else {}
    penalties = 0.0
    if news_status == "unavailable":
        penalties += float(penalties_cfg.get("news_unavailable", 5))
    if decision.model_path == "fallback":
        penalties += float(penalties_cfg.get("fallback_model", 3))
    if levels_adjusted:
        penalties += float(penalties_cfg.get("levels_adjusted", 5))
    conf = confidence_score(
        candidate.score,
        score_agrees,
        candidate.components.trend,
        candidate.components.volatility,
        penalties,
    )
    if conf is None:
        reasons.append("AGENT_SPLIT")
        conf = 0
    if conf < int(config.get("min_confidence", 65)):
        reasons.append("LOW_CONFIDENCE")

    hard = [code for code in _unique(reasons) if code not in {"QUIET_HOURS", "PAUSED"}]
    if hard:
        return _fail(hard, checks)

    status = "PUBLISHED"
    held: list[str] = []
    if paused:
        status = "HELD"
        held.append("PAUSED")
    elif quiet:
        status = "HELD"
        held.append("QUIET_HOURS")

    valid_bars = int(
        entry_cfg.get("market_valid_bars", 2)
        if decision.entry.type == "MARKET"
        else entry_cfg.get("limit_valid_bars", 4)
    )
    signal_id = new_id()
    take_profit = [
        TakeProfit(price=price, r=round(reward_multiple(direction, entry_price, stop, price), 2))
        for price in targets
    ]
    draft = SignalDraft(
        signal_id=signal_id,
        short_id=short_id_from(signal_id),
        created_at=now,
        symbol=candidate.symbol,
        timeframe=candidate.timeframe,
        direction=direction,
        signal_bar_time=bar_open,
        reference_price=reference,
        atr=atr,
        entry=Entry(
            type=decision.entry.type,
            price=entry_price,
            valid_until=add_bars(bar_open, candidate.timeframe, valid_bars),
        ),
        stop_loss=stop,
        take_profit=take_profit,
        risk_reward=round(reward_multiple(direction, entry_price, stop, targets[0]), 2),
        confidence=conf,
        prefilter_score=candidate.score,
        prefilter_version=prefilter_version,
        agent_mode=decision.mode,
        model_path=decision.model_path,
        risk_votes=dict(decision.risk_votes),
        flags={
            "news_status": news_status,
            "levels_adjusted": levels_adjusted,
            "discovery": candidate.discovery,
        },
        rationale={key: value[:600] for key, value in decision.rationale.items()},
        status=status,
        reason_codes=held,
        levels_adjusted=levels_adjusted,
    )
    checks["confidence"] = conf
    checks["levels_adjusted"] = levels_adjusted
    return ValidationResult(passed=True, reason_codes=held, draft=draft, checks=checks)


def in_blackout(
    symbol: str,
    moment: datetime,
    events: list[dict[str, object]],
    window_minutes: int,
) -> datetime | None:
    names = currencies(symbol)
    window = timedelta(minutes=window_minutes)
    for event in events:
        raw_at = event.get("at")
        raw_ccy = event.get("currencies", [])
        if not isinstance(raw_at, str) or not isinstance(raw_ccy, list):
            continue
        at = datetime.fromisoformat(raw_at.replace("Z", "+00:00"))
        if names.intersection(str(item) for item in raw_ccy) and at - window <= moment <= at + window:
            return at + window
    return None


def _agrees(decision: AgentDecision) -> int:
    return sum(1 for value in decision.risk_votes.values() if value == "agree")


def _fail(codes: list[str], checks: dict[str, object]) -> ValidationResult:
    return ValidationResult(passed=False, reason_codes=_unique(codes), checks=checks)


def _unique(codes: list[str]) -> list[str]:
    seen: list[str] = []
    for code in codes:
        if code not in seen:
            seen.append(code)
    return seen
