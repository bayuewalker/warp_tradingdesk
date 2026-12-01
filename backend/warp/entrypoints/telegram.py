"""Process group 'telegram' (§11): placeholder until M5 (PR-025)."""

from __future__ import annotations

import sys

from warp.entrypoints._stub import run_stub


def main(argv: list[str] | None = None) -> int:
    return run_stub("telegram", "M5 (PR-025)", argv)


if __name__ == "__main__":
    sys.exit(main())
