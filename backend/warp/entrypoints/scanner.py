"""Process group 'scanner' (§11): placeholder until M2 (PR-010..012)."""

from __future__ import annotations

import sys

from warp.entrypoints._stub import run_stub


def main(argv: list[str] | None = None) -> int:
    return run_stub("scanner", "M2 (PR-010..012)", argv)


if __name__ == "__main__":
    sys.exit(main())
