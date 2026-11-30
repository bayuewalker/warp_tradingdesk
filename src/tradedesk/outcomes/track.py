from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from tradedesk.core.models import SignalRow
from tradedesk.core.schemas import Entry, SignalDraft, TakeProfit
from tradedesk.outcomes.simulator import bars_for, simulate
from tradedesk.signals.lifecycle import can_transition
from tradedesk.store import Repository, utc


def draft_from_row(row: SignalRow) -> SignalDraft:
    targets = [TakeProfit.model_validate(item) for item in row.take_profit]
    return SignalDraft(
        signal_id=row.id,
        short_id=row.short_id,
        schema_version="1.0",
        created_at=utc(row.created_at),
        symbol=row.symbol,
        timeframe=row.timeframe,
        direction=row.direction,  # type: ignore[arg-type]
        signal_bar_time=utc(row.signal_bar_time),
        reference_price=row.reference_price,
        atr=row.atr,
        entry=Entry(
            type=row.entry_type,  # type: ignore[arg-type]
            price=row.entry_price,
            valid_until=utc(row.entry_valid_until) if row.entry_valid_until else None,
        ),
        stop_loss=row.stop_loss,
        take_profit=targets,
        risk_reward=row.risk_reward,
        confidence=row.confidence,
        rank=row.rank,
        prefilter_score=row.prefilter_score,
        prefilter_version=row.prefilter_version,
        agent_mode=row.agent_mode,
        model_path=row.model_path,  # type: ignore[arg-type]
        risk_votes=dict(row.risk_votes),  # type: ignore[arg-type]
        flags=dict(row.flags),
        rationale=dict(row.rationale),
        status=row.status,
        reason_codes=list(row.reason_codes),
    )


def track_outcomes(repo: Repository, now: datetime, validator: dict[str, Any], spread_for: Callable[[str], float]) -> int:
    """Paper-only. Resolves open signals from 1H candles. Never sends an order."""
    updated = 0
    for row in list(repo.signals()):
        if row.status not in {"PUBLISHED", "OPEN", "TP1_HIT"}:
            continue
        future = repo.candles(row.symbol, "1H", now)
        if row.timeframe != "1H":
            future = repo.candles(row.symbol, "1H", now)
        draft = draft_from_row(row)
        result = simulate(
            draft,
            future,
            float(spread_for(row.symbol)),
            bars_for(row.timeframe, validator),
            float(validator.get("market_slippage_atr", 0.05)),
        )
        reason = str(result["close_reason"])
        mapped = {"PENDING_ENTRY": row.status}.get(reason, reason)
        if mapped == row.status:
            continue
        if not can_transition(row.status, mapped):
            continue
        repo.transition(row, mapped, "tracker", now, {"close_reason": reason})
        fill_time = result.get("entry_fill_time")
        fill_price = result.get("entry_fill_price")
        realised = result.get("realised_r")
        repo.save_outcome(
            row.id,
            mapped,
            float(realised) if isinstance(realised, float) else None,
            float(result.get("cost_r") or 0),
            list(result.get("exit_legs") or []),
            fill_time if isinstance(fill_time, datetime) else None,
            float(fill_price) if isinstance(fill_price, float) else None,
        )
        updated += 1
    return updated
