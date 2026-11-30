from __future__ import annotations


def clamp_distance(distance: float, atr: float, low: float, high: float, max_adjust_pct: float) -> tuple[float, bool, str | None]:
    """Return the ATR-bounded stop distance, whether it was clamped, and a reject code."""
    if distance <= 0 or atr <= 0:
        return distance, False, "AGENT_LEVELS_INVALID"
    floor = low * atr
    ceiling = high * atr
    if floor <= distance <= ceiling:
        return distance, False, None
    clamped = min(max(distance, floor), ceiling)
    change = abs(clamped - distance) / distance * 100
    if change > max_adjust_pct:
        return clamped, True, "AGENT_LEVELS_INVALID"
    return clamped, True, None


def cap_target(direction: str, entry: float, target: float, max_distance: float) -> tuple[float, bool, str | None]:
    if direction == "LONG":
        if target <= entry:
            return target, False, "AGENT_LEVELS_INVALID"
        capped = min(target, entry + max_distance)
        return capped, capped != target, None
    if target >= entry:
        return target, False, "AGENT_LEVELS_INVALID"
    capped = max(target, entry - max_distance)
    return capped, capped != target, None


def reward_multiple(direction: str, entry: float, stop: float, target: float) -> float:
    risk = (entry - stop) if direction == "LONG" else (stop - entry)
    reward = (target - entry) if direction == "LONG" else (entry - target)
    if risk <= 0 or reward <= 0:
        return 0.0
    return reward / risk
