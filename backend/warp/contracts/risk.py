"""Risk Engine input/decision shapes with reason codes (§7). Shape only: no policy logic lives here."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, model_validator

from warp.contracts.base import ContractModel, Ref, SchemaVersion, UtcDatetime
from warp.contracts.proposal import TradeProposal


class RiskReasonCode(StrEnum):
    INVALID_GEOMETRY = "INVALID_GEOMETRY"
    RR_BELOW_MIN = "RR_BELOW_MIN"
    STOP_TOO_TIGHT = "STOP_TOO_TIGHT"
    STOP_TOO_WIDE = "STOP_TOO_WIDE"
    TARGET_TOO_FAR = "TARGET_TOO_FAR"
    SPREAD_TOO_WIDE = "SPREAD_TOO_WIDE"
    STALE_DATA = "STALE_DATA"
    MISSING_DATA = "MISSING_DATA"
    SESSION_CLOSED = "SESSION_CLOSED"
    NEWS_BLACKOUT = "NEWS_BLACKOUT"
    MAX_ACTIVE_SIGNALS = "MAX_ACTIVE_SIGNALS"
    MAX_DAILY_SIGNALS = "MAX_DAILY_SIGNALS"
    CORRELATION_LIMIT = "CORRELATION_LIMIT"
    COOLDOWN_ACTIVE = "COOLDOWN_ACTIVE"
    LOW_MODEL_CONFIDENCE = "LOW_MODEL_CONFIDENCE"
    AGENT_DISAGREEMENT = "AGENT_DISAGREEMENT"
    PROPOSAL_EXPIRED = "PROPOSAL_EXPIRED"
    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
    SCHEMA_INVALID = "SCHEMA_INVALID"


class RiskVerdict(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class MarketContext(ContractModel):
    """Validated market facts the Risk Engine checks against; every value comes from a stored snapshot (§4)."""

    market_snapshot_id: Ref
    as_of: UtcDatetime
    atr: Annotated[Decimal, Field(gt=0)]
    spread: Annotated[Decimal, Field(ge=0)] | None = None
    data_age_seconds: Annotated[int, Field(ge=0)]
    session_open: bool
    news_blackout: bool


class PortfolioContext(ContractModel):
    """Signal-count context (signals-only MVP: counts of live signals, not positions)."""

    active_signals: Annotated[int, Field(ge=0)]
    signals_today: Annotated[int, Field(ge=0)]
    same_direction_correlated: Annotated[int, Field(ge=0)]
    bars_since_last_signal: Annotated[int, Field(ge=0)] | None = None
    kill_switch_active: bool


class RiskCheckInput(ContractModel):
    schema_version: SchemaVersion = "1.0"
    request_id: UUID
    policy_version: Ref
    proposal: TradeProposal
    model_confidence: Annotated[int, Field(ge=0, le=100)]
    market: MarketContext
    portfolio: PortfolioContext
    requested_at: UtcDatetime


class RiskCheck(ContractModel):
    name: Ref
    passed: bool
    observed: Annotated[str, Field(max_length=64)] | None = None
    threshold: Annotated[str, Field(max_length=64)] | None = None
    reason_code: RiskReasonCode | None = None

    @model_validator(mode="after")
    def _failed_has_code(self) -> RiskCheck:
        if not self.passed and self.reason_code is None:
            raise ValueError("a failed check needs a reason_code")
        if self.passed and self.reason_code is not None:
            raise ValueError("a passed check cannot carry a reason_code")
        return self


class RiskDecision(ContractModel):
    schema_version: SchemaVersion = "1.0"
    decision_id: UUID
    request_id: UUID
    proposal_id: UUID
    policy_version: Ref
    verdict: RiskVerdict
    reason_codes: Annotated[list[RiskReasonCode], Field(default_factory=list, max_length=len(RiskReasonCode))]
    checks: Annotated[list[RiskCheck], Field(min_length=1, max_length=50)]
    risk_reward: Annotated[list[Decimal], Field(min_length=1, max_length=3)]
    decided_at: UtcDatetime

    @model_validator(mode="after")
    def _verdict_consistent(self) -> RiskDecision:
        failed = {c.reason_code for c in self.checks if not c.passed}
        if self.verdict is RiskVerdict.APPROVED:
            if self.reason_codes or failed:
                raise ValueError("an APPROVED decision cannot have reason codes or failed checks")
        else:
            if not self.reason_codes:
                raise ValueError("a REJECTED decision needs at least one reason code")
            if not failed <= set(self.reason_codes):
                raise ValueError("every failed check's reason_code must appear in reason_codes")
        if len(set(self.reason_codes)) != len(self.reason_codes):
            raise ValueError("reason_codes must be unique")
        return self
