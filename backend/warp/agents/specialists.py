"""Specialist agents (§5, PR-016). LLM agents (VANTAGE, ATLAS, AEGIS) return one JSON object validated against
SpecialistOutput; ORACLE, QUANT and SENTINEL are deterministic backend steps (provider NONE). Model confidence is a
model score, never a win probability, and no model output is ever used as a price or an R:R."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from warp.contracts.agents import AgentName, AgentResult, AgentStatus, Provider, ProviderCall, Recommendation
from warp.providers.llm import Completion, ProviderError, Router

PROMPT_VERSION: Final = "m2-agents-v1"


class SpecialistOutput(BaseModel):
    """Schema every LLM specialist must satisfy. Unknown keys are ignored; missing/invalid ones fail the call."""

    model_config = ConfigDict(extra="ignore")
    recommendation: Literal["LONG", "SHORT", "WAIT", "NO_TRADE"]
    confidence: Annotated[int, Field(ge=0, le=100)]
    summary: Annotated[str, Field(min_length=5, max_length=1200)]
    risk_flags: Annotated[list[Annotated[str, Field(min_length=1, max_length=280)]], Field(max_length=8)] = []
    assumptions: Annotated[list[Annotated[str, Field(min_length=1, max_length=280)]], Field(max_length=8)] = []


SYSTEM: Final = (
    "You are {name}, a specialist in the W.A.R.P signals-only trading desk. {role} "
    "You never place orders and never invent prices: use only the numbers given. "
    "Answer with ONE JSON object and nothing else, keys: "
    '{{"recommendation": "LONG|SHORT|WAIT|NO_TRADE", "confidence": 0-100 (model confidence, not a win '
    'probability), "summary": "<= 2 sentences", "risk_flags": ["..."], "assumptions": ["..."]}}. '
    "Prefer WAIT when evidence is mixed."
)

ROLES: Final = {
    AgentName.VANTAGE: "Role: market regime and directional bias on the given timeframe (trend vs range, momentum).",
    AgentName.ATLAS: "Role: price structure - swing highs/lows, liquidity pools, whether the setup's structure holds.",
    AgentName.AEGIS: (
        "Role: final synthesis. Weigh the other specialists and the backend facts; recommend LONG/SHORT only if the "
        "evidence agrees with the candidate direction, otherwise WAIT or NO_TRADE."
    ),
}


@dataclass
class AgentOutcome:
    result: AgentResult
    started_at: datetime
    finished_at: datetime


def _hash(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def run_llm_agent(name: AgentName, router: Router, facts: dict[str, Any], evidence: list[str]) -> AgentOutcome:
    """One bounded, schema-validated call. Invalid output is retried once on the next provider by the router;
    schema failures here become a FAILED result (the graph then fails closed)."""
    started = datetime.now(UTC)
    system = SYSTEM.format(name=name.value, role=ROLES[name])
    user = "Facts (JSON):\n" + json.dumps(facts, default=str, separators=(",", ":"))
    last_error = "invalid output"
    for _ in range(2):
        comp: Completion = router.complete_json(system, user)  # raises ProvidersUnavailableError (fail closed)
        try:
            out = SpecialistOutput.model_validate(comp.data)
        except ValidationError:
            last_error = f"{comp.provider} output failed schema validation"
            continue
        rec = Recommendation(out.recommendation)
        result = AgentResult(
            run_id=uuid.uuid4(),
            agent=name,
            status=AgentStatus.COMPLETED,
            recommendation=rec,
            confidence_score=out.confidence,
            evidence_refs=evidence,
            assumptions=out.assumptions,
            missing_data=[],
            risk_flags=out.risk_flags,
            summary=out.summary,
            call=ProviderCall(
                provider=comp.provider,
                model=comp.model,
                fallback_used=comp.fallback_used,
                fallback_reason=(comp.fallback_reason or "primary unavailable") if comp.fallback_used else None,
                prompt_version=PROMPT_VERSION,
                output_hash=_hash(comp.data),
                prompt_tokens=comp.prompt_tokens,
                completion_tokens=comp.completion_tokens,
                latency_ms=comp.latency_ms,
            ),
        )
        return AgentOutcome(result, started, datetime.now(UTC))
    raise ProviderError(last_error)


def deterministic(
    name: AgentName,
    rec: Recommendation,
    confidence: int,
    summary: str,
    evidence: list[str],
    risk_flags: list[str] | None = None,
    missing: list[str] | None = None,
) -> AgentOutcome:
    now = datetime.now(UTC)
    if rec in (Recommendation.LONG, Recommendation.SHORT) and not evidence:
        rec = Recommendation.WAIT
    return AgentOutcome(
        AgentResult(
            run_id=uuid.uuid4(),
            agent=name,
            status=AgentStatus.COMPLETED,
            recommendation=rec,
            confidence_score=confidence,
            evidence_refs=evidence,
            assumptions=[],
            risk_flags=risk_flags or [],
            missing_data=missing or [],
            summary=summary,
            call=ProviderCall(provider=Provider.NONE, prompt_version=PROMPT_VERSION),
        ),
        now,
        now,
    )


def failed(name: AgentName, error: str) -> AgentOutcome:
    now = datetime.now(UTC)
    return AgentOutcome(
        AgentResult(
            run_id=uuid.uuid4(),
            agent=name,
            status=AgentStatus.FAILED,
            recommendation=Recommendation.NO_TRADE,
            confidence_score=0,
            evidence_refs=[],
            assumptions=[],
            missing_data=[],
            risk_flags=[],
            summary="Provider unavailable or invalid output (fail closed)",
            error=error[:280],
            call=ProviderCall(provider=Provider.NONE),
        ),
        now,
        now,
    )
