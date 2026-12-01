"""Signal lifecycle state machine (§6) for the signals-only MVP (ADR-005). Pure: no I/O, no clock."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Final
from uuid import UUID

from pydantic import Field

from warp.contracts.base import ContractModel, SchemaVersion, ShortText, UtcDatetime


class SignalState(StrEnum):
    DETECTED = "DETECTED"
    ANALYZING = "ANALYZING"
    VALIDATING = "VALIDATING"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    INVALIDATED = "INVALIDATED"


DEFERRED_STATES: Final[frozenset[str]] = frozenset({"ACTIVE", "CLOSED"})
"""§6 paper-position states, deferred to phase 2 (ADR-005); never reachable in the MVP."""

ALLOWED_TRANSITIONS: Final[dict[SignalState, frozenset[SignalState]]] = {
    SignalState.DETECTED: frozenset({SignalState.ANALYZING, SignalState.REJECTED}),
    SignalState.ANALYZING: frozenset({SignalState.VALIDATING, SignalState.REJECTED, SignalState.EXPIRED}),
    SignalState.VALIDATING: frozenset({SignalState.APPROVED, SignalState.REJECTED}),
    SignalState.APPROVED: frozenset({SignalState.PUBLISHED, SignalState.EXPIRED}),
    # §6 also allows PUBLISHED -> ACTIVE; deferred with paper trading (ADR-005).
    SignalState.PUBLISHED: frozenset({SignalState.EXPIRED, SignalState.INVALIDATED}),
    SignalState.REJECTED: frozenset(),
    SignalState.EXPIRED: frozenset(),
    SignalState.INVALIDATED: frozenset(),
}

TERMINAL_STATES: Final[frozenset[SignalState]] = frozenset(s for s, nxt in ALLOWED_TRANSITIONS.items() if not nxt)


class Actor(StrEnum):
    SYSTEM = "SYSTEM"
    ORCHESTRATOR = "ORCHESTRATOR"
    RISK_ENGINE = "RISK_ENGINE"
    SCHEDULER = "SCHEDULER"
    OPERATOR = "OPERATOR"


class InvalidTransitionError(ValueError):
    """Raised for any transition not in the §6 table (or into a deferred state)."""


class SignalEvent(ContractModel):
    """One append-only ``signal_events`` row (§6: never overwrite lifecycle history)."""

    schema_version: SchemaVersion = "1.0"
    signal_id: UUID
    sequence: Annotated[int, Field(ge=1)]
    from_state: SignalState
    to_state: SignalState
    reason: ShortText
    actor: Actor
    occurred_at: UtcDatetime


def can_transition(current: SignalState, target: SignalState | str) -> bool:
    if str(target) in DEFERRED_STATES:
        return False
    try:
        target_state = SignalState(target)
    except ValueError:
        return False
    return target_state in ALLOWED_TRANSITIONS[current]


def transition(
    current: SignalState,
    target: SignalState | str,
    *,
    signal_id: UUID,
    sequence: int,
    reason: str,
    actor: Actor,
    occurred_at: datetime,
) -> SignalEvent:
    """Validate ``current -> target`` and return the ``signal_events`` record to append. Raises on any other move."""
    if str(target) in DEFERRED_STATES:
        raise InvalidTransitionError(f"{target} is deferred to phase 2 (ADR-005); not reachable in the MVP")
    if not can_transition(current, target):
        raise InvalidTransitionError(f"{current} -> {target} is not an allowed transition")
    return SignalEvent.model_validate(
        {
            "signal_id": signal_id,
            "sequence": sequence,
            "from_state": current,
            "to_state": SignalState(target),
            "reason": reason,
            "actor": actor,
            "occurred_at": occurred_at,
        }
    )
