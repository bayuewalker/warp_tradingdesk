from __future__ import annotations

import itertools
from datetime import UTC, datetime
from uuid import UUID

import pytest

from warp.contracts.lifecycle import (
    ALLOWED_TRANSITIONS,
    DEFERRED_STATES,
    TERMINAL_STATES,
    Actor,
    InvalidTransitionError,
    SignalEvent,
    SignalState,
    can_transition,
    transition,
)

S = SignalState
AT = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
SID = UUID(int=4)

# The §6 table, restricted to the signals-only MVP (ADR-005).
EXPECTED_ALLOWED = {
    (S.DETECTED, S.ANALYZING),
    (S.DETECTED, S.REJECTED),
    (S.ANALYZING, S.VALIDATING),
    (S.ANALYZING, S.REJECTED),
    (S.ANALYZING, S.EXPIRED),
    (S.VALIDATING, S.APPROVED),
    (S.VALIDATING, S.REJECTED),
    (S.APPROVED, S.PUBLISHED),
    (S.APPROVED, S.EXPIRED),
    (S.PUBLISHED, S.EXPIRED),
    (S.PUBLISHED, S.INVALIDATED),
}
ALL_PAIRS = list(itertools.product(S, S))
FORBIDDEN = [p for p in ALL_PAIRS if p not in EXPECTED_ALLOWED]


def _move(current: SignalState, target: SignalState | str, seq: int = 1) -> SignalEvent:
    return transition(current, target, signal_id=SID, sequence=seq, reason="test", actor=Actor.SYSTEM, occurred_at=AT)


def test_table_matches_blueprint() -> None:
    actual = {(a, b) for a, nxt in ALLOWED_TRANSITIONS.items() for b in nxt}
    assert actual == EXPECTED_ALLOWED
    assert set(ALLOWED_TRANSITIONS) == set(S)


@pytest.mark.parametrize(("current", "target"), sorted(EXPECTED_ALLOWED), ids=lambda s: str(s))
def test_allowed_transition_yields_event(current: SignalState, target: SignalState) -> None:
    assert can_transition(current, target)
    ev = _move(current, target, seq=3)
    assert isinstance(ev, SignalEvent)
    assert (ev.from_state, ev.to_state, ev.sequence, ev.signal_id) == (current, target, 3, SID)
    assert ev.occurred_at == AT


@pytest.mark.parametrize(("current", "target"), FORBIDDEN, ids=lambda s: str(s))
def test_forbidden_transition_raises(current: SignalState, target: SignalState) -> None:
    assert not can_transition(current, target)
    with pytest.raises(InvalidTransitionError):
        _move(current, target)


def test_every_pair_is_classified() -> None:
    assert len(EXPECTED_ALLOWED) + len(FORBIDDEN) == len(S) ** 2 == 64


@pytest.mark.parametrize("state", sorted(DEFERRED_STATES))
@pytest.mark.parametrize("current", list(S), ids=lambda s: str(s))
def test_deferred_states_unreachable(current: SignalState, state: str) -> None:
    assert state not in SignalState.__members__
    assert not can_transition(current, state)
    with pytest.raises(InvalidTransitionError, match="deferred to phase 2"):
        _move(current, state)


def test_unknown_target_rejected() -> None:
    assert not can_transition(S.DETECTED, "TELEPORTED")
    with pytest.raises(InvalidTransitionError):
        _move(S.DETECTED, "TELEPORTED")


def test_terminal_states() -> None:
    assert {S.REJECTED, S.EXPIRED, S.INVALIDATED} == TERMINAL_STATES


def test_happy_path_sequence() -> None:
    path = [S.DETECTED, S.ANALYZING, S.VALIDATING, S.APPROVED, S.PUBLISHED, S.EXPIRED]
    events = [_move(a, b, seq=i) for i, (a, b) in enumerate(itertools.pairwise(path), start=1)]
    assert [e.sequence for e in events] == [1, 2, 3, 4, 5]
    assert events[-1].to_state in TERMINAL_STATES


def test_transition_requires_utc_and_positive_sequence() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        transition(
            S.DETECTED,
            S.ANALYZING,
            signal_id=SID,
            sequence=1,
            reason="x",
            actor=Actor.SYSTEM,
            occurred_at=datetime(2026, 12, 1, 8, 0),
        )
    with pytest.raises(ValueError, match="greater than or equal to 1"):
        _move(S.DETECTED, S.ANALYZING, seq=0)
