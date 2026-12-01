"""Tiny HTTP liveness endpoint for non-web process groups, polled by Fly machine checks (§11)."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

DEFAULT_PORT = 8081


class ProcessState:
    """Thread-safe liveness state shared between a loop and its health endpoint."""

    def __init__(self, group: str, stale_after_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.group = group
        self.stale_after_s = stale_after_s
        self._clock = clock
        self._lock = threading.Lock()
        self._last_tick: float | None = None
        self._info: dict[str, Any] = {}

    def tick(self, **info: Any) -> None:
        with self._lock:
            self._last_tick = self._clock()
            self._info.update(info)

    def snapshot(self) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            age = None if self._last_tick is None else round(self._clock() - self._last_tick, 1)
            healthy = age is not None and age <= self.stale_after_s
            return healthy, {"group": self.group, "healthy": healthy, "last_tick_age_s": age, **self._info}


def serve(state: ProcessState, port: int = DEFAULT_PORT, host: str = "0.0.0.0") -> ThreadingHTTPServer:  # noqa: S104
    """Start the endpoint on a daemon thread. GET /healthz -> 200 when the loop ticked recently, else 503."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/healthz":
                self.send_error(404)
                return
            healthy, body = state.snapshot()
            payload = json.dumps(body, default=str).encode()
            self.send_response(200 if healthy else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:
            return  # keep logs to structured JSON only

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, name=f"health-{state.group}", daemon=True).start()
    return server
