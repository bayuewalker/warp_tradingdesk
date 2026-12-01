"""Single-leader scheduler (Fly group `scheduler`, ADR-003): advisory-lock leader enqueues periodic jobs and reaps
expired leases. A standby instance (if ever started) only retries the lock."""

from __future__ import annotations

import contextlib
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import psycopg

from warp.contracts.jobs import Correlation, EntityType, JobEnvelope, JobType
from warp.queue import postgres as queue
from warp.runtime.health import ProcessState
from warp.runtime.heartbeat import beat
from warp.scheduler.leader import LeaderLock

log = logging.getLogger("warp.scheduler")

Connect = Callable[[], psycopg.Connection[Any]]
LOCK_NAME = "scheduler"
TICK_INTERVAL_S = 30.0
HEARTBEAT_PERIOD_S = 60
TICK_NAMESPACE = uuid.UUID("6f1d8a3e-7c1b-4a52-9a0e-5f3b2c1d0e9f")


SCREEN_PERIOD_S = 900
SCREEN_OFFSET_S = 120  # screen 2 minutes after each quarter hour, so the H1 close is in the vendor data


def periodic_job(job_type: JobType, key: str, now: datetime, priority: int) -> JobEnvelope:
    return JobEnvelope(
        job_id=uuid.uuid4(),
        job_type=job_type,
        entity_type=EntityType.SCHEDULE_TICK,
        entity_id=uuid.uuid5(TICK_NAMESPACE, key),
        idempotency_key=key,
        max_attempts=2,
        priority=priority,
        created_at=now,
        available_at=now,
        correlation=Correlation(),
    )


def pipeline_jobs(now: datetime) -> list[JobEnvelope]:
    """M2 cadence: market refresh every minute, universe screen every 15 minutes (idempotent per bucket)."""
    ts = int(now.timestamp())
    return [
        periodic_job(JobType.REFRESH_MARKET, f"refresh:{ts // HEARTBEAT_PERIOD_S}", now, 4),
        periodic_job(JobType.SCREEN_UNIVERSE, f"screen:{(ts - SCREEN_OFFSET_S) // SCREEN_PERIOD_S}", now, 5),
    ]


def heartbeat_job(now: datetime) -> JobEnvelope:
    """One HEARTBEAT job per minute bucket; the idempotency key makes re-enqueues (and failovers) harmless."""
    bucket = int(now.timestamp()) // HEARTBEAT_PERIOD_S
    key = f"heartbeat:{bucket}"
    return JobEnvelope(
        job_id=uuid.uuid4(),
        job_type=JobType.HEARTBEAT,
        entity_type=EntityType.SCHEDULE_TICK,
        entity_id=uuid.uuid5(TICK_NAMESPACE, key),
        idempotency_key=key,
        max_attempts=3,
        priority=9,
        created_at=now,
        available_at=now,
        correlation=Correlation(),
    )


class Scheduler:
    def __init__(
        self,
        connect: Connect,
        state: ProcessState,
        instance: str,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        pipeline_enabled: bool = False,
    ) -> None:
        self.pipeline_enabled = pipeline_enabled
        self._connect = connect
        self.state = state
        self.instance = instance
        self._now = now
        self._conn: psycopg.Connection[Any] | None = None
        self._lock: LeaderLock | None = None
        self.enqueued = 0
        self.reaped = 0

    @property
    def is_leader(self) -> bool:
        return self._lock is not None and self._lock.held

    def _session(self) -> tuple[psycopg.Connection[Any], LeaderLock]:
        if self._conn is None or self._conn.closed or self._lock is None:
            self._conn = self._connect()
            self._conn.autocommit = True
            self._lock = LeaderLock(self._conn, LOCK_NAME)
        return self._conn, self._lock

    def run_once(self) -> bool:
        """One tick. Returns True when this instance is the leader and did the leader work."""
        conn, lock = self._session()
        if lock.held and not lock.still_held():
            log.warning("leader lock lost")
        if not lock.held and lock.try_acquire():
            log.info("leader lock acquired", extra={"instance": self.instance, "lock_key": lock.key})
        if lock.held:
            now = self._now()
            jobs = [heartbeat_job(now), *(pipeline_jobs(now) if self.pipeline_enabled else [])]
            for job in jobs:
                if queue.enqueue(conn, job):
                    self.enqueued += 1
            self.reaped += queue.reap_expired(conn)
        details = {"leader": lock.held, "enqueued": self.enqueued, "reaped": self.reaped}
        beat(conn, "scheduler", self.instance, details)
        self.state.tick(**details)
        return lock.held

    def run(self, stop: threading.Event) -> None:
        backoff = 1.0
        while not stop.is_set():
            try:
                self.run_once()
                backoff = 1.0
                stop.wait(TICK_INTERVAL_S)
            except psycopg.OperationalError as exc:
                log.warning("database unavailable; reconnecting", extra={"error": type(exc).__name__})
                self.close()
                stop.wait(backoff)
                backoff = min(backoff * 2, 30.0)
        self.close()

    def close(self) -> None:
        if self._lock is not None and self._conn is not None and not self._conn.closed:
            with contextlib.suppress(psycopg.Error):
                self._lock.release()
        if self._conn is not None:
            self._conn.close()
        self._conn = None
        self._lock = None
