"""Shared runner for process groups that are placeholders until their milestone."""

from __future__ import annotations

import argparse
import logging

from warp.core.logging import configure_logging
from warp.core.safety import assert_signals_only
from warp.core.settings import get_settings


def run_stub(group: str, milestone: str, argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"warp-{group}")
    parser.add_argument("--dry-run", action="store_true", help="validate settings and exit")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    assert_signals_only(settings)
    logging.getLogger(f"warp.{group}").info(
        "process group start", extra={"group": group, "dry_run": args.dry_run, "implemented_in": milestone}
    )
    return 0
