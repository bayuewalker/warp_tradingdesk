from __future__ import annotations


def agreement_points(agrees: int) -> int | None:
    """100 when at least two risk votes agree, 60 when exactly one does, reject on zero."""
    if agrees >= 2:
        return 100
    if agrees == 1:
        return 60
    return None


def regime_points(trend: float, volatility: float) -> float:
    return (trend + volatility) / 50 * 100


def confidence_score(
    prefilter_score: float,
    agrees: int,
    trend_points: float,
    volatility_points: float,
    penalties: float,
) -> int | None:
    agreement = agreement_points(agrees)
    if agreement is None:
        return None
    raw = 0.50 * prefilter_score + 0.30 * agreement + 0.20 * regime_points(trend_points, volatility_points)
    return int(round(raw - penalties))
