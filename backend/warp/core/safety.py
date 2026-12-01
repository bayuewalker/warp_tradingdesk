"""Execution safety gate: the process refuses to start if any execution flag is enabled (ADR-005, §12)."""

from __future__ import annotations

from warp.core.settings import Settings

EXECUTION_FLAGS: tuple[str, ...] = (
    "LIVE_EXECUTION_ENABLED",
    "MT5_EXECUTION_ENABLED",
    "THREECOMMAS_EXECUTION_ENABLED",
    "PAPER_TRADING_ENABLED",
)


class ExecutionRefusedError(RuntimeError):
    """Raised at startup when configuration would enable any execution path."""


def enabled_execution_flags(settings: Settings) -> list[str]:
    return [name for name in EXECUTION_FLAGS if bool(getattr(settings, name))]


def assert_signals_only(settings: Settings) -> None:
    """Refuse startup unless every execution flag (live, MT5, 3Commas and paper) is false."""
    enabled = enabled_execution_flags(settings)
    if enabled:
        raise ExecutionRefusedError(
            "W.A.R.P is a signals-only MVP (ADR-005); refusing to start with execution flags enabled: "
            + ", ".join(enabled)
        )
