"""Agent result contract (§5, §6): one validated, structured output per specialist run."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import Field, model_validator

from warp.contracts.base import ContractModel, Ref, SchemaVersion, ShortText

ConfidenceType = Literal["MODEL_CONFIDENCE_NOT_WIN_PROBABILITY"]
CONFIDENCE_TYPE: Final[ConfidenceType] = "MODEL_CONFIDENCE_NOT_WIN_PROBABILITY"


class AgentName(StrEnum):
    COMMANDER = "COMMANDER"
    VANTAGE = "VANTAGE"
    ATLAS = "ATLAS"
    ORACLE = "ORACLE"
    QUANT = "QUANT"
    SENTINEL = "SENTINEL"
    AEGIS = "AEGIS"


class AgentStatus(StrEnum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    SKIPPED = "SKIPPED"


class Recommendation(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    WAIT = "WAIT"
    NO_TRADE = "NO_TRADE"


class Provider(StrEnum):
    NVIDIA = "NVIDIA"
    OPENROUTER = "OPENROUTER"
    NONE = "NONE"  # deterministic step with no model call


class ProviderCall(ContractModel):
    """Provider, model, usage and latency metadata for the run (§5, ADR-006)."""

    provider: Provider
    model: Annotated[str, Field(max_length=200)] | None = None
    fallback_used: bool = False
    fallback_reason: ShortText | None = None
    prompt_version: Ref | None = None
    output_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    prompt_tokens: Annotated[int, Field(ge=0)] = 0
    completion_tokens: Annotated[int, Field(ge=0)] = 0
    latency_ms: Annotated[int, Field(ge=0)] = 0

    @model_validator(mode="after")
    def _consistent(self) -> ProviderCall:
        if self.provider is Provider.NONE and self.model is not None:
            raise ValueError("a NONE provider step cannot name a model")
        if self.fallback_used and not self.fallback_reason:
            raise ValueError("fallback_reason is required when fallback_used is true")
        return self


class AgentResult(ContractModel):
    run_id: UUID
    agent: AgentName
    schema_version: SchemaVersion = "1.0"
    status: AgentStatus
    recommendation: Recommendation
    confidence_score: Annotated[int, Field(ge=0, le=100)]
    confidence_type: ConfidenceType = CONFIDENCE_TYPE
    evidence_refs: Annotated[list[Ref], Field(default_factory=list, max_length=50)]
    assumptions: Annotated[list[ShortText], Field(default_factory=list, max_length=20)]
    missing_data: Annotated[list[ShortText], Field(default_factory=list, max_length=20)]
    risk_flags: Annotated[list[ShortText], Field(default_factory=list, max_length=20)]
    summary: Annotated[str, Field(min_length=1, max_length=2000)]
    call: ProviderCall
    error: ShortText | None = None

    @model_validator(mode="after")
    def _status_rules(self) -> AgentResult:
        if self.status is AgentStatus.COMPLETED:
            if self.error is not None:
                raise ValueError("a COMPLETED result cannot carry an error")
            if self.recommendation in (Recommendation.LONG, Recommendation.SHORT) and not self.evidence_refs:
                raise ValueError("a directional recommendation needs at least one evidence_ref")
        else:
            if self.recommendation in (Recommendation.LONG, Recommendation.SHORT):
                raise ValueError("only COMPLETED results may recommend a direction")
            if self.status in (AgentStatus.FAILED, AgentStatus.TIMED_OUT) and not self.error:
                raise ValueError("FAILED/TIMED_OUT results must explain the error")
        return self
