"""Process group 'signal-worker' (§11): placeholder until M4 (PR-018..019)."""

from __future__ import annotations

import sys

from warp.entrypoints._stub import run_stub


def main(argv: list[str] | None = None) -> int:
    return run_stub("signal-worker", "M4 (PR-018..019)", argv)


if __name__ == "__main__":
    sys.exit(main())
