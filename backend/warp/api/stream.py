"""Realtime push for the dashboard (§10): one LISTEN connection per api process fans Postgres NOTIFY events out to
Server-Sent-Event subscribers. Notifications only carry a table name; clients refetch the snapshot. If the listener
is down the stream still pings and reports `listening: false`, and the dashboard falls back to polling."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, Final

import psycopg

from warp.core.settings import Settings
from warp.db.connection import connect_kwargs, dsn, tls_kwargs

log = logging.getLogger("warp.api.stream")

CHANNEL: Final = "warp_desk"
PING_S: Final = 15.0
DEBOUNCE_S: Final = 1.0  # market refresh writes 7 snapshots in a burst: coalesce them
RETRY_MS: Final = 3000
MAX_SUBSCRIBERS: Final = 64
QUEUE_MAX: Final = 256


class ChangeHub:
    """Thread-safe fan-out of table-change notifications to asyncio subscriber queues."""

    def __init__(self) -> None:
        self._subs: dict[asyncio.Queue[str], asyncio.AbstractEventLoop] = {}
        self._lock = threading.Lock()
        self.listening = False
        self.seq = 0

    def subscribe(self) -> asyncio.Queue[str] | None:
        with self._lock:
            if len(self._subs) >= MAX_SUBSCRIBERS:
                return None
            q: asyncio.Queue[str] = asyncio.Queue(QUEUE_MAX)
            self._subs[q] = asyncio.get_running_loop()
            return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        with self._lock:
            self._subs.pop(q, None)

    @property
    def subscribers(self) -> int:
        return len(self._subs)

    def publish(self, table: str) -> None:
        self.seq += 1
        with self._lock:
            targets = list(self._subs.items())
        for q, loop in targets:
            with contextlib.suppress(RuntimeError):  # loop already closed: subscriber is going away
                loop.call_soon_threadsafe(_offer, q, table)


def _offer(q: asyncio.Queue[str], table: str) -> None:
    with contextlib.suppress(asyncio.QueueFull):  # a slow client just gets a coalesced refresh
        q.put_nowait(table)


class PgListener:
    """Background thread: LISTEN on a dedicated connection, reconnect with backoff, never raise."""

    def __init__(self, settings: Settings, hub: ChangeHub) -> None:
        self.settings = settings
        self.hub = hub
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="warp-pg-listener", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        backoff = 1.0
        conninfo = dsn(self.settings)
        while not self._stop.is_set():
            try:
                with psycopg.connect(
                    conninfo, autocommit=True, **{**connect_kwargs("web-listen"), **tls_kwargs(conninfo)}
                ) as conn:
                    conn.execute(f"listen {CHANNEL}")
                    self.hub.listening = True
                    backoff = 1.0
                    while not self._stop.is_set():
                        for n in conn.notifies(timeout=5.0):
                            self.hub.publish(_table(n.payload))
                        conn.execute("select 1")  # keepalive through the pooler
            except Exception as exc:  # reconnect on any failure; the stream keeps pinging meanwhile
                log.warning("desk listener reconnecting", extra={"error": type(exc).__name__})
            self.hub.listening = False
            self._stop.wait(backoff)
            backoff = min(backoff * 2, 30.0)


def _table(payload: str) -> str:
    try:
        return str(json.loads(payload).get("t", "unknown"))[:64]
    except (ValueError, AttributeError):
        return "unknown"


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def event_stream(
    hub: ChangeHub,
    q: asyncio.Queue[str],
    is_disconnected: Callable[[], Awaitable[bool]],
    ping_s: float = PING_S,
    max_events: int | None = None,
) -> AsyncIterator[str]:
    """SSE body: `hello`, then debounced `change` events ({tables, seq}); a ping comment every `ping_s`."""
    sent = 0
    yield f"retry: {RETRY_MS}\n" + _sse("hello", {"listening": hub.listening, "ts": time.time()})
    try:
        while max_events is None or sent < max_events:
            if await is_disconnected():
                break
            try:
                first = await asyncio.wait_for(q.get(), timeout=ping_s)
            except TimeoutError:
                yield f": ping {int(time.time())}\n" + _sse("status", {"listening": hub.listening})
                continue
            await asyncio.sleep(DEBOUNCE_S)
            tables = {first}
            while not q.empty():
                tables.add(q.get_nowait())
            yield _sse("change", {"tables": sorted(tables), "seq": hub.seq})
            sent += 1
    finally:
        hub.unsubscribe(q)
