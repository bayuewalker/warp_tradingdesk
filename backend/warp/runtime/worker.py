"""Generic queue worker (Fly group `worker`): claims due jobs with SKIP LOCKED and dispatches registered handlers."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import psycopg

from warp.contracts.jobs import JobType
from warp.queue import postgres as queue
from warp.queue.postgres import ClaimedJob
from warp.runtime.health import ProcessState
from warp.runtime.heartbeat import beat

log = logging.getLogger("warp.worker")

Handler = Callable[[psycopg.Connection[Any], ClaimedJob], None]
Connect = Callable[[], psycopg.Connection[Any]]

POLL_INTERVAL_S = 2.0
HEARTBEAT_INTERVAL_S = 15.0
CLAIM_BATCH = 1  # one job at a time: analysis jobs are long; leases must not expire mid-run
LEASE_S = 600


class Worker:
    def __init__(
        self,
        connect: Connect,
        state: ProcessState,
        instance: str,
        handlers: dict[JobType, Handler] | None = None,
        extra_handlers: dict[JobType, Handler] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._connect = connect
        self.state = state
        self.instance = instance
        self.worker_id = f"worker:{instance}"
        self.handlers: dict[JobType, Handler] = (
            dict(handlers) if handlers is not None else {JobType.HEARTBEAT: self._handle_heartbeat}
        )
        self.handlers.update(extra_handlers or {})
        self.last_heartbeat_job: str | None = None
        self._clock = clock
        self._conn: psycopg.Connection[Any] | None = None
        self._last_beat = float("-inf")
        self.processed = 0
        self.failed = 0

    def _handle_heartbeat(self, conn: psycopg.Connection[Any], job: ClaimedJob) -> None:
        """HEARTBEAT jobs prove the scheduler -> queue -> worker path end to end (visible in heartbeats.details)."""
        self.last_heartbeat_job = job.idempotency_key
        beat(conn, "worker", self.instance, self._details())

    def _details(self) -> dict[str, Any]:
        return {"processed": self.processed, "failed": self.failed, "last_heartbeat_job": self.last_heartbeat_job}

    def _connection(self) -> psycopg.Connection[Any]:
        if self._conn is None or self._conn.closed:
            self._conn = self._connect()
        return self._conn

    def run_once(self) -> int:
        """One poll: heartbeat if due, claim a batch, run handlers. Returns the number of jobs handled."""
        conn = self._connection()
        now = self._clock()
        if now - self._last_beat >= HEARTBEAT_INTERVAL_S:
            beat(conn, "worker", self.instance, self._details())
            self._last_beat = now
        jobs = queue.claim(
            conn, self.worker_id, job_types=list(self.handlers), limit=CLAIM_BATCH, lease_seconds=LEASE_S
        )
        for job in jobs:
            try:
                # Handlers own their transactions (LLM calls must never run inside an open transaction).
                self.handlers[job.job_type](conn, job)
            except Exception as exc:
                self.failed += 1
                status = queue.fail(conn, job.job_id, self.worker_id, f"{type(exc).__name__}: {exc}")
                log.warning("job failed", extra={"job_id": str(job.job_id), "job_type": job.job_type, "status": status})
            else:
                self.processed += 1
                queue.complete(conn, job.job_id, self.worker_id)
        self.state.tick(processed=self.processed, failed=self.failed, last_batch=len(jobs))
        return len(jobs)

    def run(self, stop: threading.Event) -> None:
        backoff = 1.0
        while not stop.is_set():
            try:
                handled = self.run_once()
                backoff = 1.0
                if handled == 0:
                    stop.wait(POLL_INTERVAL_S)
            except psycopg.OperationalError as exc:
                log.warning("database unavailable; reconnecting", extra={"error": type(exc).__name__})
                self.close()
                stop.wait(backoff)
                backoff = min(backoff * 2, 30.0)
        self.close()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
