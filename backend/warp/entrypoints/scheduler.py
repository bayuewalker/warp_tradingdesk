"""Process group 'scheduler' (§11, PR-008): single-leader periodic scheduler (advisory lock, ADR-003)."""

from __future__ import annotations

import sys

from warp.core.settings import get_settings
from warp.runtime.process import run_process
from warp.runtime.scheduler import TICK_INTERVAL_S, Scheduler

STALE_AFTER_S = 3 * TICK_INTERVAL_S


def main(argv: list[str] | None = None) -> int:
    return run_process(
        "scheduler",
        STALE_AFTER_S,
        lambda c, s, i: Scheduler(c, s, i, pipeline_enabled=get_settings().PIPELINE_ENABLED),
        argv,
    )


if __name__ == "__main__":
    sys.exit(main())
