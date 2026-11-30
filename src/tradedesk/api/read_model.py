from __future__ import annotations

from tradedesk.core.markets import market_of
from tradedesk.core.models import CandleRow, SignalRow
from tradedesk.outcomes.simulator import performance_summary
from tradedesk.store import Repository, utc


def signal_payload(row: SignalRow) -> dict[str, object]:
    return {
        "signal_id": row.id,
        "short_id": row.short_id,
        "schema_version": row.schema_version,
        "created_at": utc(row.created_at).isoformat(),
        "symbol": row.symbol,
        "market": market_of(row.symbol),
        "timeframe": row.timeframe,
        "direction": row.direction,
        "signal_bar_time": utc(row.signal_bar_time).isoformat(),
        "reference_price": row.reference_price,
        "atr": row.atr,
        "entry": {
            "type": row.entry_type,
            "price": row.entry_price,
            "valid_until": utc(row.entry_valid_until).isoformat() if row.entry_valid_until else None,
        },
        "stop_loss": row.stop_loss,
        "take_profit": row.take_profit,
        "risk_reward": row.risk_reward,
        "confidence": row.confidence,
        "rank": row.rank,
        "prefilter": {"score": row.prefilter_score, "version": row.prefilter_version},
        "agents": {"mode": row.agent_mode, "model_path": row.model_path, "risk_votes": row.risk_votes},
        "flags": row.flags,
        "rationale": row.rationale,
        "status": row.status,
        "reason_codes": row.reason_codes,
    }


def candle_payload(row: CandleRow) -> dict[str, object]:
    return {
        "time": int(utc(row.open_time).timestamp()),
        "open": row.open,
        "high": row.high,
        "low": row.low,
        "close": row.close,
        "volume": row.volume,
    }


def screener_payload(repo: Repository) -> dict[str, object]:
    cycles = repo.cycles()
    latest = cycles[-1].id if cycles else None
    rows = repo.candidates(latest) if latest else []
    return {
        "cycle_id": latest,
        "candidates": [
            {
                "symbol": row.symbol,
                "market": row.market,
                "direction": row.direction_bias,
                "score": row.prefilter_score,
                "selected": bool(row.selected),
                "flags": row.screener_flags,
                "components": row.components,
            }
            for row in rows
        ],
    }


def performance_payload(repo: Repository) -> dict[str, object]:
    signals = {row.id: row for row in repo.signals()}
    records: list[dict[str, object]] = []
    for outcome in repo.outcomes():
        signal = signals.get(outcome.signal_id)
        if signal is None:
            continue
        record: dict[str, object] = {
            "symbol": signal.symbol,
            "market": market_of(signal.symbol),
            "timeframe": signal.timeframe,
            "close_reason": outcome.close_reason,
            "model_path": signal.model_path,
            "confidence": signal.confidence,
        }
        if outcome.realised_r is not None:
            record["realised_r"] = outcome.realised_r
            closed = repo.closed_at(signal.id)
            if closed is not None:
                record["at"] = closed.isoformat()
        partial = _partial_realised(signal, outcome.entry_fill_price, outcome.realised_r, outcome.exit_legs, outcome.cost_r)
        if partial is not None:
            record["partial_realised_r"] = partial
        mark = _unrealised(repo, signal, outcome.entry_fill_price, outcome.realised_r, outcome.exit_legs)
        if mark is not None:
            record["unrealised_r"] = mark
        if outcome.realised_r is not None or partial is not None or mark is not None:
            records.append(record)
    summary = performance_summary(records)
    summary["records"] = records
    summary["lifecycle"] = _lifecycle(list(signals.values()))
    return summary


def _steps(decision: object) -> list[object]:
    if not isinstance(decision, dict):
        return []
    steps = decision.get("steps", [])
    return steps if isinstance(steps, list) else []


def _remaining_share(status: str, legs: object) -> float:
    if status != "TP1_HIT":
        return 1.0
    if not isinstance(legs, list) or not legs:
        return 0.5
    closed = 0.0
    for leg in legs:
        share = leg.get("share") if isinstance(leg, dict) else None
        if isinstance(share, int | float):
            closed += float(share)
    remaining = 1.0 - closed
    if remaining <= 0 or remaining > 1:
        return 0.5
    return remaining


def _partial_realised(signal: SignalRow, fill: float | None, realised: float | None, legs: object, cost: float) -> float | None:
    """Booked exit-leg R for an open TP1, net of the stored cost. Fully closed outcomes stay on realised_r."""
    if realised is not None or fill is None or signal.status != "TP1_HIT" or not isinstance(legs, list):
        return None
    risk = abs(fill - signal.stop_loss)
    if risk <= 0:
        return None
    booked = 0.0
    found = False
    for leg in legs:
        if not isinstance(leg, dict):
            continue
        price = leg.get("price")
        share = leg.get("share")
        if not isinstance(price, int | float) or not isinstance(share, int | float):
            continue
        signed = (float(price) - fill) if signal.direction == "LONG" else (fill - float(price))
        booked += float(share) * signed / risk
        found = True
    if not found:
        return None
    return round(booked - cost, 4)


def _unrealised(repo: Repository, signal: SignalRow, fill: float | None, realised: float | None, legs: object) -> float | None:
    if realised is not None or fill is None or signal.status not in {"OPEN", "TP1_HIT"}:
        return None
    mark = repo.latest_close(signal.symbol, signal.timeframe)
    risk = abs(fill - signal.stop_loss)
    if mark is None or risk <= 0:
        return None
    signed = (mark - fill) if signal.direction == "LONG" else (fill - mark)
    return round(_remaining_share(signal.status, legs) * signed / risk, 4)


def _lifecycle(signals: list[SignalRow]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in signals:
        counts[row.status] = counts.get(row.status, 0) + 1
    return counts


def desk_payload(repo: Repository) -> dict[str, object]:
    rows = [row for row in repo.signals() if row.status != "REJECTED"]
    rows.sort(key=lambda row: (-row.confidence, 0 if row.symbol == "XAU/USD" else 1, -row.risk_reward))
    return {
        "paused": repo.state("paused", "0") == "1",
        "signals": [signal_payload(row) for row in rows],
        "screener": screener_payload(repo),
        "performance": performance_payload(repo),
        "agents": [
            {
                "id": row.id,
                "mode": row.mode,
                "status": row.status,
                "model_path": row.model_path,
                "tokens": row.tokens_in + row.tokens_out,
                "error": row.error,
                "started_at": utc(row.started_at).isoformat(),
                "duration_ms": row.duration_ms,
                "steps": _steps(row.decision),
            }
            for row in repo.runs()
        ],
    }
