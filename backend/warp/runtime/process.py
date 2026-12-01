"""Shared process bootstrap: settings, safety gate, logging, SIGTERM handling, health endpoint."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import threading
from collections.abc import Callable
from typing import Any, Protocol

import psycopg

from warp.core.logging import configure_logging
from warp.core.safety import assert_signals_only
from warp.core.settings import Settings, get_settings
from warp.db.connection import connect
from warp.runtime import health
from warp.runtime.health import ProcessState
from warp.runtime.heartbeat import instance_id


class Loop(Protocol):
    def run(self, stop: threading.Event) -> None: ...


def run_process(
    group: str,
    stale_after_s: float,
    build: Callable[[Callable[[], psycopg.Connection[Any]], ProcessState, str], Loop],
    argv: list[str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog=f"warp-{group}")
    parser.add_argument("--dry-run", action="store_true", help="validate settings and exit")
    args = parser.parse_args(argv)
    settings: Settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    assert_signals_only(settings)
    log = logging.getLogger(f"warp.{group}")
    log.info("process group start", extra={"group": group, "dry_run": args.dry_run})
    if args.dry_run:
        return 0
    if not settings.database_configured:
        log.error("DATABASE_URL is required for this process group")
        return 2

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    state = ProcessState(group, stale_after_s=stale_after_s)
    server = health.serve(state, port=int(os.environ.get("WARP_HEALTH_PORT", health.DEFAULT_PORT)))
    try:
        build(lambda: connect(settings, group, autocommit=True), state, instance_id()).run(stop)
    finally:
        server.shutdown()
        server.server_close()
        log.info("process group stopped", extra={"group": group})
    return 0
