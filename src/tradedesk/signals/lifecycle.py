from __future__ import annotations

TRANSITIONS: dict[str, set[str]] = {
    "HELD": {"PUBLISHED", "EXPIRED"},
    "PUBLISHED": {"OPEN", "TP1_HIT", "EXPIRED", "INVALIDATED", "CLOSED_SL", "CLOSED_TP", "CLOSED_BE", "CLOSED_TIME"},
    "OPEN": {"TP1_HIT", "CLOSED_SL", "CLOSED_TP", "CLOSED_BE", "CLOSED_TIME"},
    "TP1_HIT": {"CLOSED_TP", "CLOSED_BE", "CLOSED_TIME", "CLOSED_SL"},
}


def can_transition(current: str, nxt: str) -> bool:
    if current == nxt:
        return True
    return nxt in TRANSITIONS.get(current, set())
