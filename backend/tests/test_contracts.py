from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import contract_samples as s
import pytest
from pydantic import BaseModel, ValidationError

from warp.contracts.agents import AgentResult
from warp.contracts.base import SCHEMA_VERSION, Side
from warp.contracts.events import CandidateEvent
from warp.contracts.jobs import JobEnvelope
from warp.contracts.lifecycle import SignalEvent
from warp.contracts.proposal import TradeProposal, compute_risk_reward
from warp.contracts.risk import RiskCheckInput, RiskDecision
from warp.contracts.schema_export import CONTRACTS, main, render, stale
from warp.contracts.telegram import ConfidenceLabel, TelegramSignalMessage, confidence_label

ROOT = Path(__file__).resolve().parents[2]

CASES: list[tuple[type[BaseModel], Callable[[], dict[str, Any]]]] = [
    (CandidateEvent, s.candidate_event),
    (AgentResult, s.agent_result),
    (TradeProposal, s.proposal),
    (RiskCheckInput, s.risk_check_input),
    (RiskDecision, s.risk_decision),
    (TelegramSignalMessage, s.telegram_message),
    (JobEnvelope, s.job_envelope),
    (SignalEvent, s.signal_event),
]
IDS = [m.__name__ for m, _ in CASES]


@pytest.mark.parametrize(("model", "sample"), CASES, ids=IDS)
def test_round_trip_json(model: type[BaseModel], sample: Callable[[], dict[str, Any]]) -> None:
    obj = model.model_validate(sample())
    again = model.model_validate_json(obj.model_dump_json())
    assert again == obj
    assert model.model_validate(obj.model_dump(mode="json")) == obj


@pytest.mark.parametrize(("model", "sample"), CASES, ids=IDS)
def test_rejects_unknown_fields(model: type[BaseModel], sample: Callable[[], dict[str, Any]]) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        model.model_validate({**sample(), "unexpected_field": 1})


@pytest.mark.parametrize(("model", "sample"), CASES, ids=IDS)
def test_schema_version_is_1_0(model: type[BaseModel], sample: Callable[[], dict[str, Any]]) -> None:
    dumped = model.model_validate(sample()).model_dump(mode="json")
    version = dumped.get("schema_version", dumped.get("payload_version"))
    assert version == SCHEMA_VERSION == "1.0"


@pytest.mark.parametrize(("model", "sample"), CASES, ids=IDS)
def test_rejects_other_schema_version(model: type[BaseModel], sample: Callable[[], dict[str, Any]]) -> None:
    data = sample()
    key = "payload_version" if model is CandidateEvent else "schema_version"
    data[key] = "2.0"
    with pytest.raises(ValidationError):
        model.model_validate(data)


@pytest.mark.parametrize(("model", "sample"), CASES, ids=IDS)
def test_contracts_are_immutable(model: type[BaseModel], sample: Callable[[], dict[str, Any]]) -> None:
    obj = model.model_validate(sample())
    field = next(iter(model.model_fields))
    with pytest.raises(ValidationError):
        setattr(obj, field, None)


# --- UTC timestamps (§4) ---


def test_naive_timestamp_rejected() -> None:
    data = s.candidate_event()
    data["event_timestamp"] = "2026-12-01T08:00:00"
    with pytest.raises(ValidationError, match="timezone-aware"):
        CandidateEvent.model_validate(data)


def test_offset_timestamp_normalised_to_utc() -> None:
    data = s.candidate_event()
    data["event_timestamp"] = "2026-12-01T15:00:00+07:00"
    ev = CandidateEvent.model_validate(data)
    assert ev.event_timestamp == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    assert ev.event_timestamp.utcoffset() == timedelta(0)
    assert ev.model_dump_json().count("Z") + ev.model_dump_json().count("+00:00") >= 2


def test_aware_datetime_object_normalised() -> None:
    wib = timezone(timedelta(hours=7))
    data = s.candidate_event()
    data["received_timestamp"] = datetime(2026, 12, 1, 15, 0, 2, tzinfo=wib)
    assert CandidateEvent.model_validate(data).received_timestamp.tzinfo == UTC


# --- Candidate event / agent result ---


@pytest.mark.parametrize("symbol", ["xauusd", "X", "XAU USD", ""])
def test_symbol_format(symbol: str) -> None:
    with pytest.raises(ValidationError):
        CandidateEvent.model_validate({**s.candidate_event(), "symbol": symbol})


def test_agent_confidence_type_is_fixed() -> None:
    with pytest.raises(ValidationError):
        AgentResult.model_validate({**s.agent_result(), "confidence_type": "WIN_PROBABILITY"})


@pytest.mark.parametrize("score", [-1, 101])
def test_agent_confidence_bounds(score: int) -> None:
    with pytest.raises(ValidationError):
        AgentResult.model_validate({**s.agent_result(), "confidence_score": score})


def test_directional_recommendation_needs_evidence() -> None:
    with pytest.raises(ValidationError, match="evidence_ref"):
        AgentResult.model_validate({**s.agent_result(), "recommendation": "LONG", "evidence_refs": []})


def test_failed_agent_needs_error_and_no_direction() -> None:
    with pytest.raises(ValidationError, match="explain the error"):
        AgentResult.model_validate({**s.agent_result(), "status": "FAILED"})
    with pytest.raises(ValidationError, match="only COMPLETED"):
        AgentResult.model_validate({**s.agent_result(), "status": "FAILED", "recommendation": "SHORT", "error": "x"})
    ok = AgentResult.model_validate({**s.agent_result(), "status": "TIMED_OUT", "error": "provider timeout"})
    assert ok.error == "provider timeout"


def test_completed_agent_cannot_carry_error() -> None:
    with pytest.raises(ValidationError):
        AgentResult.model_validate({**s.agent_result(), "error": "boom"})


def test_provider_call_rules() -> None:
    base = s.agent_result()
    with pytest.raises(ValidationError, match="fallback_reason"):
        AgentResult.model_validate({**base, "call": {"provider": "OPENROUTER", "fallback_used": True}})
    with pytest.raises(ValidationError, match="cannot name a model"):
        AgentResult.model_validate({**base, "call": {"provider": "NONE", "model": "m"}})
    fb = {"provider": "OPENROUTER", "fallback_used": True, "fallback_reason": "NVIDIA 503"}
    assert AgentResult.model_validate({**base, "call": fb}).call.fallback_used


# --- Trade proposal and backend R:R (§6) ---


def test_proposal_rr_computed_by_backend() -> None:
    p = TradeProposal.model_validate(s.proposal())
    assert p.risk_reward() == [Decimal("2.00"), Decimal("3.00")]
    short = TradeProposal.model_validate(s.proposal("SHORT"))
    assert short.risk_reward() == [Decimal("2.00"), Decimal("3.00")]


@pytest.mark.parametrize("field", ["risk_reward", "rr", "reward_risk"])
def test_proposal_rejects_model_supplied_rr(field: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        TradeProposal.model_validate({**s.proposal(), field: "9.99"})


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"stop_loss": "100.5"}, "stop loss must be below"),
        ({"take_profits": ["101", "110"]}, "above the entry zone"),
        ({"take_profits": ["110", "107"]}, "ascending"),
        ({"take_profits": ["107", "107"]}, "distinct"),
        ({"entry_zone": {"low": "103", "high": "102"}}, "low must be <= high"),
        ({"valid_until": s.T0.isoformat()}, "valid_until"),
        ({"snapshot_as_of": (s.T0 + timedelta(minutes=1)).isoformat()}, "snapshot_as_of"),
        ({"take_profits": []}, "at least 1"),
        ({"take_profits": ["107", "108", "109", "110"]}, "at most 3"),
        ({"stop_loss": "0"}, "greater than 0"),
    ],
)
def test_proposal_long_geometry(patch: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        TradeProposal.model_validate({**s.proposal(), **patch})


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"stop_loss": "101"}, "stop loss must be above"),
        ({"take_profits": ["101", "92"]}, "below the entry zone"),
        ({"take_profits": ["92", "95"]}, "descending"),
    ],
)
def test_proposal_short_geometry(patch: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        TradeProposal.model_validate({**s.proposal("SHORT"), **patch})


def test_compute_rr_guards() -> None:
    with pytest.raises(ValueError, match="losing side"):
        compute_risk_reward(Side.LONG, Decimal(100), Decimal(100), [Decimal(110)])
    with pytest.raises(ValueError, match="winning side"):
        compute_risk_reward(Side.SHORT, Decimal(100), Decimal(105), [Decimal(101)])
    assert compute_risk_reward(Side.LONG, Decimal(100), Decimal(97), [Decimal(105)]) == [Decimal("1.67")]


# --- Risk Engine shapes (§7) ---


def test_risk_rejection_shape() -> None:
    d = RiskDecision.model_validate(s.risk_decision("REJECTED"))
    assert [c.value for c in d.reason_codes] == ["SPREAD_TOO_WIDE"]


def test_risk_approved_cannot_have_failures() -> None:
    bad = s.risk_decision("REJECTED")
    bad["verdict"] = "APPROVED"
    with pytest.raises(ValidationError, match="APPROVED"):
        RiskDecision.model_validate(bad)
    with pytest.raises(ValidationError, match="APPROVED"):
        RiskDecision.model_validate({**s.risk_decision(), "reason_codes": ["RR_BELOW_MIN"]})


def test_risk_rejection_needs_matching_codes() -> None:
    with pytest.raises(ValidationError, match="at least one reason code"):
        RiskDecision.model_validate({**s.risk_decision("REJECTED"), "reason_codes": []})
    with pytest.raises(ValidationError, match="must appear in reason_codes"):
        RiskDecision.model_validate({**s.risk_decision("REJECTED"), "reason_codes": ["STALE_DATA"]})
    dup = {**s.risk_decision("REJECTED"), "reason_codes": ["SPREAD_TOO_WIDE", "SPREAD_TOO_WIDE"]}
    with pytest.raises(ValidationError, match="unique"):
        RiskDecision.model_validate(dup)


def test_risk_check_code_rules() -> None:
    bad_fail = {**s.risk_decision("REJECTED")}
    bad_fail["checks"] = [{"name": "spread", "passed": False}]
    with pytest.raises(ValidationError, match="needs a reason_code"):
        RiskDecision.model_validate(bad_fail)
    bad_pass = {**s.risk_decision()}
    bad_pass["checks"] = [{"name": "rr", "passed": True, "reason_code": "RR_BELOW_MIN"}]
    with pytest.raises(ValidationError, match="cannot carry"):
        RiskDecision.model_validate(bad_pass)


def test_risk_input_rejects_unknown_reason_code() -> None:
    with pytest.raises(ValidationError):
        RiskDecision.model_validate({**s.risk_decision("REJECTED"), "reason_codes": ["MADE_UP"]})


# --- Telegram signal (§9) ---


def test_telegram_rr_must_match_backend() -> None:
    with pytest.raises(ValidationError, match="backend computation"):
        TelegramSignalMessage.model_validate({**s.telegram_message(), "risk_reward": ["5.00", "6.00"]})


def test_telegram_confidence_label_matches_score() -> None:
    assert confidence_label(80) is ConfidenceLabel.HIGH
    assert confidence_label(65) is ConfidenceLabel.MEDIUM
    assert confidence_label(64) is ConfidenceLabel.LOW
    with pytest.raises(ValidationError, match="confidence_label"):
        TelegramSignalMessage.model_validate({**s.telegram_message(), "confidence_label": "HIGH"})


def test_telegram_expiry_after_creation() -> None:
    with pytest.raises(ValidationError, match="expires_at"):
        TelegramSignalMessage.model_validate({**s.telegram_message(), "expires_at": s.T0.isoformat()})


def test_telegram_is_signals_only() -> None:
    with pytest.raises(ValidationError):
        TelegramSignalMessage.model_validate({**s.telegram_message(), "mode": "PAPER"})
    with pytest.raises(ValidationError, match="stop loss must be below"):
        TelegramSignalMessage.model_validate({**s.telegram_message(), "stop_loss": "103"})


# --- Job envelope (ADR-003) ---


def test_job_rules() -> None:
    base = s.job_envelope()
    with pytest.raises(ValidationError, match="exceed"):
        JobEnvelope.model_validate({**base, "attempt": 6, "max_attempts": 5})
    with pytest.raises(ValidationError, match="lease_expires_at"):
        JobEnvelope.model_validate({**base, "status": "RUNNING"})
    with pytest.raises(ValidationError, match="DEAD"):
        JobEnvelope.model_validate({**base, "status": "DEAD", "attempt": 2})
    with pytest.raises(ValidationError, match="precede"):
        JobEnvelope.model_validate({**base, "available_at": (s.T0 - timedelta(seconds=1)).isoformat()})
    running = {**base, "status": "RUNNING", "attempt": 1, "lease_expires_at": s.T0.isoformat()}
    assert JobEnvelope.model_validate(running).attempt == 1


def test_job_types_have_no_execution() -> None:
    from warp.contracts.jobs import JobType

    names = " ".join(JobType.__members__)
    for word in ("ORDER", "FILL", "POSITION", "PAPER", "EXECUTE", "TRADE"):
        assert word not in names


# --- Schema snapshots ---


@pytest.mark.parametrize("name", list(CONTRACTS))
def test_committed_schema_matches_models(name: str) -> None:
    path = ROOT / "contracts" / f"{name}.schema.json"
    assert path.is_file(), f"missing {path}; run python -m warp.contracts.schema_export"
    assert path.read_text() == render(name, CONTRACTS[name]), "stale schema; regenerate"
    schema = json.loads(path.read_text())
    assert schema["x-schema-version"] == "1.0"
    assert schema["additionalProperties"] is False


def test_schema_export_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--out", str(tmp_path), "--check"]) == 1
    assert "stale schema" in capsys.readouterr().out
    assert main(["--out", str(tmp_path)]) == 0
    assert main(["--out", str(tmp_path), "--check"]) == 0
    assert stale(tmp_path) == []
    assert stale(ROOT / "contracts") == []
