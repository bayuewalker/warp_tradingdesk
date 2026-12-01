"""Postgres job queue (ADR-003): enqueue, claim with FOR UPDATE SKIP LOCKED, lease, retry with backoff, dead-letter."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from warp.contracts.jobs import JobEnvelope, JobType

Conn = psycopg.Connection[Any]

BACKOFF_BASE_S = 2.0
BACKOFF_CAP_S = 300.0
DEFAULT_LEASE_S = 120
MAX_ERROR_LEN = 2000


@dataclass(frozen=True)
class ClaimedJob:
    job_id: UUID
    job_type: JobType
    entity_type: str
    entity_id: UUID
    idempotency_key: str
    attempt: int
    max_attempts: int
    lease_expires_at: datetime
    payload: dict[str, Any]
    correlation: dict[str, Any]


def backoff_seconds(attempt: int, *, rng: random.Random | None = None) -> float:
    """Exponential backoff with full jitter: uniform(0, min(cap, base * 2**(attempt-1))), floor 1 s."""
    ceiling = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(attempt - 1, 0)))
    r = rng or random.SystemRandom()
    return max(1.0, r.uniform(0, ceiling))


def enqueue(conn: Conn, job: JobEnvelope, payload: dict[str, Any] | None = None) -> bool:
    """Insert a QUEUED job; returns False when the idempotency key already exists (no duplicate work)."""
    with conn.transaction():
        cur = conn.execute(
            """insert into public.jobs (job_id, job_type, entity_type, entity_id, idempotency_key, max_attempts,
                   priority, available_at, created_at, payload, correlation)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (idempotency_key) do nothing""",
            (
                job.job_id,
                job.job_type.value,
                job.entity_type.value,
                job.entity_id,
                job.idempotency_key,
                job.max_attempts,
                job.priority,
                job.available_at,
                job.created_at,
                Jsonb(payload or {}),
                Jsonb(job.correlation.model_dump(mode="json", exclude_none=True)),
            ),
        )
        return cur.rowcount == 1


def claim(
    conn: Conn,
    worker_id: str,
    *,
    job_types: list[JobType] | None = None,
    limit: int = 1,
    lease_seconds: int = DEFAULT_LEASE_S,
) -> list[ClaimedJob]:
    """Atomically lease up to ``limit`` due jobs. Concurrent workers never receive the same job (SKIP LOCKED)."""
    if not 1 <= limit <= 100:
        raise ValueError("limit must be 1..100")
    if lease_seconds < 5:
        raise ValueError("lease_seconds must be >= 5")
    types = [t.value for t in job_types] if job_types else None
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """with due as (
                   select job_id from public.jobs
                    where status in ('QUEUED', 'FAILED')
                      and attempt < max_attempts
                      and available_at <= now()
                      and (%(types)s::text[] is null or job_type = any(%(types)s::text[]))
                    order by priority, available_at
                    limit %(limit)s
                    for update skip locked)
               update public.jobs j
                  set status = 'RUNNING', attempt = j.attempt + 1, locked_by = %(worker)s,
                      lease_expires_at = now() + make_interval(secs => %(lease)s)
                 from due where j.job_id = due.job_id
               returning j.job_id, j.job_type, j.entity_type, j.entity_id, j.idempotency_key, j.attempt,
                         j.max_attempts, j.lease_expires_at, j.payload, j.correlation, j.priority, j.available_at""",
            {"types": types, "limit": limit, "worker": worker_id, "lease": lease_seconds},
        )
        rows = sorted(cur.fetchall(), key=lambda r: (r["priority"], r["available_at"]))
    return [
        ClaimedJob(
            job_id=r["job_id"],
            job_type=JobType(r["job_type"]),
            entity_type=r["entity_type"],
            entity_id=r["entity_id"],
            idempotency_key=r["idempotency_key"],
            attempt=r["attempt"],
            max_attempts=r["max_attempts"],
            lease_expires_at=r["lease_expires_at"],
            payload=r["payload"],
            correlation=r["correlation"],
        )
        for r in rows
    ]


def complete(conn: Conn, job_id: UUID, worker_id: str) -> bool:
    """Mark a leased job SUCCEEDED. False if the lease was lost (reaped or claimed by another worker)."""
    with conn.transaction():
        cur = conn.execute(
            """update public.jobs set status = 'SUCCEEDED', finished_at = now(), lease_expires_at = null,
                      locked_by = null, last_error = null
                where job_id = %s and status = 'RUNNING' and locked_by = %s""",
            (job_id, worker_id),
        )
        return cur.rowcount == 1


def fail(conn: Conn, job_id: UUID, worker_id: str, error: str, *, rng: random.Random | None = None) -> str | None:
    """Record a failure. Returns the new status (FAILED with a backoff, or DEAD when exhausted), None if lease lost."""
    with conn.transaction():
        row = conn.execute(
            "select attempt, max_attempts from public.jobs where job_id = %s and status = 'RUNNING' "
            "and locked_by = %s for update",
            (job_id, worker_id),
        ).fetchone()
        if row is None:
            return None
        attempt, max_attempts = int(row[0]), int(row[1])
        status = "DEAD" if attempt >= max_attempts else "FAILED"
        delay = 0.0 if status == "DEAD" else backoff_seconds(attempt, rng=rng)
        conn.execute(
            """update public.jobs set status = %s, last_error = %s, lease_expires_at = null, locked_by = null,
                      available_at = now() + make_interval(secs => %s),
                      finished_at = case when %s = 'DEAD' then now() else null end
                where job_id = %s""",
            (status, error[:MAX_ERROR_LEN], delay, status, job_id),
        )
        return status


def extend_lease(conn: Conn, job_id: UUID, worker_id: str, lease_seconds: int = DEFAULT_LEASE_S) -> bool:
    with conn.transaction():
        cur = conn.execute(
            """update public.jobs set lease_expires_at = now() + make_interval(secs => %s)
                where job_id = %s and status = 'RUNNING' and locked_by = %s""",
            (lease_seconds, job_id, worker_id),
        )
        return cur.rowcount == 1


def reap_expired(conn: Conn) -> int:
    """Return jobs whose lease expired (crashed worker) to FAILED, or DEAD if attempts are exhausted."""
    with conn.transaction():
        cur = conn.execute(
            """update public.jobs
                  set status = case when attempt >= max_attempts then 'DEAD' else 'FAILED' end,
                      last_error = 'lease expired', lease_expires_at = null, locked_by = null,
                      available_at = greatest(available_at, now()),
                      finished_at = case when attempt >= max_attempts then now() else null end
                where job_id in (select job_id from public.jobs
                                  where status = 'RUNNING' and lease_expires_at < now()
                                  for update skip locked)"""
        )
        return cur.rowcount


def stats(conn: Conn) -> dict[str, Any]:
    """Queue depth per status and age of the oldest due job, for monitoring (§11)."""
    counts = {str(s): int(n) for s, n in conn.execute("select status, count(*) from public.jobs group by status")}
    row = conn.execute(
        "select extract(epoch from now() - min(available_at)) from public.jobs "
        "where status in ('QUEUED', 'FAILED') and attempt < max_attempts and available_at <= now()"
    ).fetchone()
    oldest = float(row[0]) if row and row[0] is not None else None
    return {"counts": counts, "oldest_due_age_seconds": oldest}
