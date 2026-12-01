"""Deterministic Risk Engine (§7, PR-018). Pure function of validated inputs; R:R is computed here from the proposal
levels (never from model output). Any failed check rejects; reason codes are persisted with every decision."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final

from warp.contracts.risk import (
    RiskCheck,
    RiskCheckInput,
    RiskDecision,
    RiskReasonCode,
    RiskVerdict,
)


@dataclass(frozen=True)
class Policy:
    version: str = "risk-policy-2026.12-v1"
    min_rr: Decimal = Decimal("2.00")  # boss decision: reject anything below 1:2
    stop_min_atr: Decimal = Decimal("0.5")
    stop_max_atr: Decimal = Decimal("3.0")
    target_max_atr: Decimal = Decimal("12")
    max_spread_atr: Decimal = Decimal("0.25")
    max_data_age_s: int = 2 * 3600
    max_active: int = 3
    max_daily: int = 6
    max_correlated: int = 2
    cooldown_bars: int = 6
    min_confidence: int = 60


POLICY: Final = Policy()


def evaluate(inp: RiskCheckInput, *, agents_agree: bool, decided_at: datetime, policy: Policy = POLICY) -> RiskDecision:
    p = inp.proposal
    m = inp.market
    pf = inp.portfolio
    rr = p.risk_reward()
    entry = p.entry_zone.mid
    stop_dist = abs(entry - p.stop_loss)
    target_dist = abs(p.take_profits[-1] - entry)
    checks: list[RiskCheck] = []

    def check(name: str, ok: bool, observed: object, threshold: object, code: RiskReasonCode) -> None:
        checks.append(
            RiskCheck(
                name=name,
                passed=ok,
                observed=str(observed)[:64],
                threshold=str(threshold)[:64],
                reason_code=None if ok else code,
            )
        )

    check("kill_switch", not pf.kill_switch_active, pf.kill_switch_active, False, RiskReasonCode.KILL_SWITCH_ACTIVE)
    check("min_rr", rr[0] >= policy.min_rr, rr[0], f">= {policy.min_rr}", RiskReasonCode.RR_BELOW_MIN)
    atr_stop = (stop_dist / m.atr).quantize(Decimal("0.01"))
    check(
        "stop_min_atr",
        atr_stop >= policy.stop_min_atr,
        atr_stop,
        f">= {policy.stop_min_atr} ATR",
        RiskReasonCode.STOP_TOO_TIGHT,
    )
    check(
        "stop_max_atr",
        atr_stop <= policy.stop_max_atr,
        atr_stop,
        f"<= {policy.stop_max_atr} ATR",
        RiskReasonCode.STOP_TOO_WIDE,
    )
    atr_tgt = (target_dist / m.atr).quantize(Decimal("0.01"))
    check(
        "target_max_atr",
        atr_tgt <= policy.target_max_atr,
        atr_tgt,
        f"<= {policy.target_max_atr} ATR",
        RiskReasonCode.TARGET_TOO_FAR,
    )
    if m.spread is not None:
        sp = (m.spread / m.atr).quantize(Decimal("0.001"))
        check(
            "spread_atr",
            sp <= policy.max_spread_atr,
            sp,
            f"<= {policy.max_spread_atr} ATR",
            RiskReasonCode.SPREAD_TOO_WIDE,
        )
    check(
        "data_age",
        m.data_age_seconds <= policy.max_data_age_s,
        f"{m.data_age_seconds}s",
        f"<= {policy.max_data_age_s}s",
        RiskReasonCode.STALE_DATA,
    )
    check("session_open", m.session_open, m.session_open, True, RiskReasonCode.SESSION_CLOSED)
    check("news_blackout", not m.news_blackout, m.news_blackout, False, RiskReasonCode.NEWS_BLACKOUT)
    check(
        "max_active",
        pf.active_signals < policy.max_active,
        pf.active_signals,
        f"< {policy.max_active}",
        RiskReasonCode.MAX_ACTIVE_SIGNALS,
    )
    check(
        "max_daily",
        pf.signals_today < policy.max_daily,
        pf.signals_today,
        f"< {policy.max_daily}",
        RiskReasonCode.MAX_DAILY_SIGNALS,
    )
    check(
        "correlation",
        pf.same_direction_correlated < policy.max_correlated,
        pf.same_direction_correlated,
        f"< {policy.max_correlated}",
        RiskReasonCode.CORRELATION_LIMIT,
    )
    bars = pf.bars_since_last_signal
    check(
        "cooldown",
        bars is None or bars >= policy.cooldown_bars,
        "none" if bars is None else bars,
        f">= {policy.cooldown_bars} bars",
        RiskReasonCode.COOLDOWN_ACTIVE,
    )
    check(
        "model_confidence",
        inp.model_confidence >= policy.min_confidence,
        inp.model_confidence,
        f">= {policy.min_confidence}",
        RiskReasonCode.LOW_MODEL_CONFIDENCE,
    )
    check("agent_agreement", agents_agree, agents_agree, True, RiskReasonCode.AGENT_DISAGREEMENT)
    check(
        "proposal_window",
        p.valid_until > decided_at,
        p.valid_until.isoformat()[:19],
        "> now",
        RiskReasonCode.PROPOSAL_EXPIRED,
    )

    codes: list[RiskReasonCode] = []
    for c in checks:
        if c.reason_code is not None and c.reason_code not in codes:
            codes.append(c.reason_code)
    return RiskDecision(
        decision_id=uuid.uuid4(),
        request_id=inp.request_id,
        proposal_id=p.proposal_id,
        policy_version=policy.version,
        verdict=RiskVerdict.REJECTED if codes else RiskVerdict.APPROVED,
        reason_codes=codes,
        checks=checks,
        risk_reward=rr,
        decided_at=decided_at,
    )
