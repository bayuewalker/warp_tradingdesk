"""Deterministic, synthetic contract samples for tests. Structural examples only, not market data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def uid(n: int) -> str:
    return str(UUID(int=n))


def candidate_event() -> dict[str, Any]:
    return {
        "event_id": uid(1),
        "source": "TRADINGVIEW",
        "symbol": "XAUUSD",
        "market": "METAL",
        "timeframe": "M15",
        "event_type": "SETUP_CANDIDATE",
        "direction_hint": "BULLISH",
        "event_timestamp": T0.isoformat(),
        "received_timestamp": (T0 + timedelta(seconds=2)).isoformat(),
        "payload_version": "1.0",
    }


def agent_result() -> dict[str, Any]:
    return {
        "run_id": uid(2),
        "agent": "ATLAS",
        "schema_version": "1.0",
        "status": "COMPLETED",
        "recommendation": "WAIT",
        "confidence_score": 0,
        "confidence_type": "MODEL_CONFIDENCE_NOT_WIN_PROBABILITY",
        "evidence_refs": ["market_snapshot_id"],
        "assumptions": [],
        "missing_data": [],
        "risk_flags": [],
        "summary": "Evidence-based concise assessment",
        "call": {"provider": "NVIDIA", "model": "<APPROVED_MODEL_ID>", "latency_ms": 1200, "prompt_tokens": 900},
    }


def proposal(side: str = "LONG") -> dict[str, Any]:
    long = side == "LONG"
    return {
        "proposal_id": uid(3),
        "signal_id": uid(4),
        "instrument": "XAUUSD",
        "market": "METAL",
        "side": side,
        "timeframe": "M15",
        "setup": "liquidity sweep + FVG retest",
        "strategy_version": "smc-1.0",
        "entry_type": "LIMIT_ZONE",
        "entry_zone": {"low": "100", "high": "102"},
        "stop_loss": "98" if long else "104",
        "take_profits": ["107", "110"] if long else ["95", "92"],
        "source_snapshot_ids": ["snap-1"],
        "snapshot_as_of": T0.isoformat(),
        "valid_from": T0.isoformat(),
        "valid_until": (T0 + timedelta(hours=2)).isoformat(),
        "invalidation_conditions": ["M15 close beyond stop"],
        "agent_run_id": uid(2),
        "rationale": "Synthetic structural example.",
    }


def risk_check_input() -> dict[str, Any]:
    return {
        "request_id": uid(5),
        "policy_version": "risk-1.0",
        "proposal": proposal(),
        "model_confidence": 72,
        "market": {
            "market_snapshot_id": "snap-1",
            "as_of": T0.isoformat(),
            "atr": "2.5",
            "spread": "0.3",
            "data_age_seconds": 20,
            "session_open": True,
            "news_blackout": False,
        },
        "portfolio": {
            "active_signals": 1,
            "signals_today": 3,
            "same_direction_correlated": 0,
            "bars_since_last_signal": 12,
            "kill_switch_active": False,
        },
        "requested_at": T0.isoformat(),
    }


def risk_decision(verdict: str = "APPROVED") -> dict[str, Any]:
    approved = verdict == "APPROVED"
    checks: list[dict[str, Any]] = [{"name": "min_rr", "passed": True, "observed": "2.75", "threshold": "2.00"}]
    if not approved:
        checks.append(
            {"name": "spread", "passed": False, "observed": "0.9", "threshold": "0.5", "reason_code": "SPREAD_TOO_WIDE"}
        )
    return {
        "decision_id": uid(6),
        "request_id": uid(5),
        "proposal_id": uid(3),
        "policy_version": "risk-1.0",
        "verdict": verdict,
        "reason_codes": [] if approved else ["SPREAD_TOO_WIDE"],
        "checks": checks,
        "risk_reward": ["2.75", "4.25"],
        "decided_at": T0.isoformat(),
    }


def telegram_message() -> dict[str, Any]:
    return {
        "outbox_id": uid(7),
        "idempotency_key": "signal:" + uid(4),
        "signal_id": uid(4),
        "risk_decision_id": uid(6),
        "rank": 1,
        "instrument": "XAUUSD",
        "market": "METAL",
        "direction": "LONG",
        "timeframe": "M15",
        "setup": "liquidity sweep + FVG retest",
        "entry_zone": {"low": "100", "high": "102"},
        "stop_loss": "98",
        "take_profits": ["107", "110"],
        "risk_reward": [str(Decimal("2.00")), str(Decimal("3.00"))],
        "confidence_score": 72,
        "confidence_label": "MEDIUM",
        "risk_summary": "R:R 2.00/3.00; spread ok; session open",
        "evidence_refs": ["snap-1"],
        "created_at": T0.isoformat(),
        "expires_at": (T0 + timedelta(hours=2)).isoformat(),
        "mode": "SIGNALS_ONLY",
    }


def job_envelope() -> dict[str, Any]:
    return {
        "job_id": uid(8),
        "job_type": "ANALYZE_CANDIDATE",
        "entity_type": "CANDIDATE_EVENT",
        "entity_id": uid(1),
        "idempotency_key": "analyze:" + uid(1),
        "available_at": T0.isoformat(),
        "created_at": T0.isoformat(),
        "correlation": {"event_id": uid(1)},
    }


def signal_event() -> dict[str, Any]:
    return {
        "signal_id": uid(4),
        "sequence": 1,
        "from_state": "DETECTED",
        "to_state": "ANALYZING",
        "reason": "candidate enqueued for analysis",
        "actor": "ORCHESTRATOR",
        "occurred_at": T0.isoformat(),
    }
