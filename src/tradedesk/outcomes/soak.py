from __future__ import annotations

# Written down before any soak result is reviewed.
MIN_CYCLE_SUCCESS = 0.95
MAX_P95_MINUTES = 6
MAX_DUPLICATES = 0
MAX_LOST = 0
MIN_CLASSIFICATION = 0.95
MIN_STRUCTURAL_VALIDITY = 0.95
MIN_SIGNALS = 30


def evaluate_soak(report: dict[str, float]) -> list[str]:
    reasons: list[str] = []
    if report.get("cycle_success", 0) < MIN_CYCLE_SUCCESS:
        reasons.append("CYCLES")
    if report.get("p95_minutes", 99) > MAX_P95_MINUTES:
        reasons.append("LATENCY")
    if report.get("duplicates", 1) > MAX_DUPLICATES:
        reasons.append("DUPLICATES")
    if report.get("lost", 1) > MAX_LOST:
        reasons.append("LOST")
    if report.get("classification", 0) < MIN_CLASSIFICATION:
        reasons.append("CLASSIFICATION")
    if report.get("structural_validity", 0) < MIN_STRUCTURAL_VALIDITY:
        reasons.append("STRUCTURE")
    if report.get("signals", 0) < MIN_SIGNALS:
        reasons.append("SAMPLE")
    return reasons
