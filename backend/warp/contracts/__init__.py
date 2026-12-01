"""Canonical Pydantic v2 contracts and state machines (§6); JSON Schemas are generated into /contracts."""

from warp.contracts.agents import AgentResult, AgentStatus, ProviderCall, Recommendation
from warp.contracts.base import SCHEMA_VERSION
from warp.contracts.events import CandidateEvent
from warp.contracts.jobs import JobEnvelope
from warp.contracts.lifecycle import ALLOWED_TRANSITIONS, SignalEvent, SignalState, transition
from warp.contracts.proposal import TradeProposal, compute_risk_reward
from warp.contracts.risk import RiskCheckInput, RiskDecision, RiskReasonCode
from warp.contracts.telegram import TelegramSignalMessage

__all__ = [
    "ALLOWED_TRANSITIONS",
    "SCHEMA_VERSION",
    "AgentResult",
    "AgentStatus",
    "CandidateEvent",
    "JobEnvelope",
    "ProviderCall",
    "Recommendation",
    "RiskCheckInput",
    "RiskDecision",
    "RiskReasonCode",
    "SignalEvent",
    "SignalState",
    "TelegramSignalMessage",
    "TradeProposal",
    "compute_risk_reward",
    "transition",
]
