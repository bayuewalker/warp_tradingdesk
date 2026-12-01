"""Process group 'orchestrator' (§11): placeholder until M3 (PR-017)."""

from __future__ import annotations

import sys

from warp.entrypoints._stub import run_stub


def main(argv: list[str] | None = None) -> int:
    return run_stub("orchestrator", "M3 (PR-017)", argv)


if __name__ == "__main__":
    sys.exit(main())
