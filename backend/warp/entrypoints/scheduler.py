"""Process group 'scheduler' (§11): placeholder until M1 (PR-006/008)."""

from __future__ import annotations

import sys

from warp.entrypoints._stub import run_stub


def main(argv: list[str] | None = None) -> int:
    return run_stub("scheduler", "M1 (PR-006/008)", argv)


if __name__ == "__main__":
    sys.exit(main())
