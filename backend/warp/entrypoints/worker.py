"""Process group 'worker' (§11, PR-008/M2): Postgres-queue worker running the signal pipeline handlers."""

from __future__ import annotations

import sys
from typing import Any

from warp.core.settings import get_settings
from warp.runtime.process import run_process
from warp.runtime.worker import LEASE_S, Worker

# A single analysis job (several LLM calls) may legitimately keep the loop busy for minutes.
STALE_AFTER_S = float(LEASE_S)


def _build(connect: Any, state: Any, instance: str) -> Worker:
    settings = get_settings()
    extra = None
    if settings.PIPELINE_ENABLED:
        from warp.runtime.pipeline import Pipeline

        extra = Pipeline(settings).handlers()
    return Worker(connect, state, instance, extra_handlers=extra)


def main(argv: list[str] | None = None) -> int:
    return run_process("worker", STALE_AFTER_S, _build, argv)


if __name__ == "__main__":
    sys.exit(main())
