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
    records = []
    for outcome in repo.outcomes():
        signal = signals.get(outcome.signal_id)
        if signal is None or outcome.realised_r is None:
            continue
        records.append({
            "symbol": signal.symbol,
            "market": market_of(signal.symbol),
            "timeframe": signal.timeframe,
            "realised_r": outcome.realised_r,
            "close_reason": outcome.close_reason,
            "model_path": signal.model_path,
            "confidence": signal.confidence,
        })
    summary = performance_summary(records)
    summary["records"] = records
    return summary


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
            }
            for row in repo.runs()
        ],
    }
