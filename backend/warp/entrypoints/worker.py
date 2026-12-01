"""Process group 'worker' (§11, PR-008): generic Postgres-queue worker."""

from __future__ import annotations

import sys

from warp.runtime.process import run_process
from warp.runtime.worker import POLL_INTERVAL_S, Worker

STALE_AFTER_S = 60.0 + POLL_INTERVAL_S


def main(argv: list[str] | None = None) -> int:
    return run_process("worker", STALE_AFTER_S, lambda c, s, i: Worker(c, s, i), argv)


if __name__ == "__main__":
    sys.exit(main())
