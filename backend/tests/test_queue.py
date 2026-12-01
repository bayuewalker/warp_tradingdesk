"""PR-006 integration tests: Postgres job queue (SKIP LOCKED) and advisory-lock leader election."""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from warp.contracts.jobs import Correlation, EntityType, JobEnvelope, JobType
from warp.queue import postgres as q
from warp.scheduler.leader import LeaderLock, lock_key

Conn = psycopg.Connection[Any]


def _job(
    *,
    key: str | None = None,
    job_type: JobType = JobType.ANALYZE_CANDIDATE,
    priority: int = 5,
    max_attempts: int = 3,
    delay_s: int = 0,
) -> JobEnvelope:
    now = datetime.now(UTC) - timedelta(seconds=1)
    return JobEnvelope(
        job_id=uuid.uuid4(),
        job_type=job_type,
        entity_type=EntityType.CANDIDATE_EVENT,
        entity_id=uuid.uuid4(),
        idempotency_key=key or f"test:{uuid.uuid4()}",
        max_attempts=max_attempts,
        priority=priority,
        created_at=now,
        available_at=now + timedelta(seconds=delay_s),
        correlation=Correlation(event_id=uuid.uuid4()),
    )


def _status(db: Conn, job_id: uuid.UUID) -> tuple[str, int]:
    row = db.execute("select status, attempt from jobs where job_id = %s", (job_id,)).fetchone()
    assert row is not None
    return str(row[0]), int(row[1])


def test_jobs_table_has_rls_and_no_policy(db: Conn) -> None:
    row = db.execute("select rowsecurity from pg_tables where tablename = 'jobs'").fetchone()
    assert row == (True,)
    assert db.execute("select count(*) from pg_policies where tablename = 'jobs'").fetchone() == (0,)


def test_enqueue_is_idempotent(db: Conn) -> None:
    job = _job(key="idem:abc123")
    assert q.enqueue(db, job, {"x": 1}) is True
    assert q.enqueue(db, _job(key="idem:abc123")) is False
    assert db.execute("select count(*) from jobs").fetchone() == (1,)


def test_claim_complete_round_trip(db: Conn) -> None:
    job = _job()
    q.enqueue(db, job, {"symbol": "XAUUSD"})
    [claimed] = q.claim(db, "w1")
    assert claimed.job_id == job.job_id
    assert claimed.attempt == 1
    assert claimed.payload == {"symbol": "XAUUSD"}
    assert claimed.correlation["event_id"] == str(job.correlation.event_id)
    assert q.claim(db, "w2") == []  # leased
    assert q.complete(db, job.job_id, "w2") is False  # not the lease holder
    assert q.complete(db, job.job_id, "w1") is True
    assert _status(db, job.job_id) == ("SUCCEEDED", 1)


def test_skip_locked_concurrent_workers_get_distinct_jobs(db_dsn: str) -> None:
    with psycopg.connect(db_dsn, autocommit=True) as a, psycopg.connect(db_dsn, autocommit=True) as b:
        jobs = [_job() for _ in range(3)]
        for j in jobs:
            q.enqueue(a, j)
        with a.transaction():
            got_a = q.claim(a, "wa", limit=2)  # row locks held until this outer transaction commits
            got_b = q.claim(b, "wb", limit=2)  # must skip a's locked rows, not block
            assert len(got_a) == 2
            assert len(got_b) == 1
            assert {j.job_id for j in got_a}.isdisjoint({j.job_id for j in got_b})
        assert q.claim(b, "wb", limit=5) == []


def test_priority_and_availability_order(db: Conn) -> None:
    low, high, later = _job(priority=7), _job(priority=1), _job(priority=0, delay_s=3600)
    for j in (low, high, later):
        q.enqueue(db, j)
    got = q.claim(db, "w", limit=10)
    assert [j.job_id for j in got] == [high.job_id, low.job_id]


def test_job_type_filter(db: Conn) -> None:
    a, b = _job(job_type=JobType.DELIVER_OUTBOX), _job(job_type=JobType.RUN_AGENT)
    q.enqueue(db, a)
    q.enqueue(db, b)
    got = q.claim(db, "w", job_types=[JobType.RUN_AGENT], limit=5)
    assert [j.job_id for j in got] == [b.job_id]


def test_fail_retries_with_backoff_then_dead(db: Conn) -> None:
    job = _job(max_attempts=2)
    q.enqueue(db, job)
    [c] = q.claim(db, "w")
    assert q.fail(db, c.job_id, "w", "boom", rng=random.Random(1)) == "FAILED"
    row = db.execute("select available_at > now(), last_error from jobs where job_id = %s", (job.job_id,)).fetchone()
    assert row == (True, "boom")
    assert q.claim(db, "w") == []  # backing off
    db.execute("update jobs set available_at = now() where job_id = %s", (job.job_id,))
    [c2] = q.claim(db, "w")
    assert c2.attempt == 2
    assert q.fail(db, c2.job_id, "w", "boom again") == "DEAD"
    assert _status(db, job.job_id) == ("DEAD", 2)
    assert q.claim(db, "w") == []
    assert q.fail(db, c2.job_id, "w", "late") is None


def test_lease_extend_and_reap(db: Conn) -> None:
    job = _job(max_attempts=1)
    q.enqueue(db, job)
    [c] = q.claim(db, "w", lease_seconds=5)
    assert q.extend_lease(db, c.job_id, "w", 60) is True
    assert q.extend_lease(db, c.job_id, "other", 60) is False
    db.execute("update jobs set lease_expires_at = now() - interval '1 second' where job_id = %s", (job.job_id,))
    assert q.reap_expired(db) == 1
    assert _status(db, job.job_id) == ("DEAD", 1)  # attempts exhausted -> dead-letter

    retry = _job(max_attempts=3)
    q.enqueue(db, retry)
    q.claim(db, "w")
    db.execute("update jobs set lease_expires_at = now() - interval '1 second' where job_id = %s", (retry.job_id,))
    assert q.reap_expired(db) == 1
    assert _status(db, retry.job_id) == ("FAILED", 1)
    [again] = q.claim(db, "w2")
    assert again.attempt == 2


def test_stats(db: Conn) -> None:
    assert q.stats(db) == {"counts": {}, "oldest_due_age_seconds": None}
    q.enqueue(db, _job())
    q.enqueue(db, _job())
    [c] = q.claim(db, "w")
    q.complete(db, c.job_id, "w")
    s = q.stats(db)
    assert s["counts"] == {"QUEUED": 1, "SUCCEEDED": 1}
    assert s["oldest_due_age_seconds"] >= 0


def test_running_requires_lease_constraint(db: Conn) -> None:
    job = _job()
    q.enqueue(db, job)
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("update jobs set status = 'RUNNING' where job_id = %s", (job.job_id,))


@pytest.mark.parametrize(("limit", "lease"), [(0, 60), (101, 60), (1, 1)])
def test_claim_argument_bounds(db: Conn, limit: int, lease: int) -> None:
    with pytest.raises(ValueError, match="must be"):
        q.claim(db, "w", limit=limit, lease_seconds=lease)


def test_backoff_bounds() -> None:
    rng = random.Random(7)
    for attempt in range(1, 15):
        delay = q.backoff_seconds(attempt, rng=rng)
        assert 1.0 <= delay <= q.BACKOFF_CAP_S
    assert q.backoff_seconds(1) <= q.BACKOFF_BASE_S


# ---------------------------------------------------------------- leader election


def test_lock_key_stable() -> None:
    assert lock_key("scheduler") == lock_key("scheduler")
    assert lock_key("scheduler") != lock_key("monitor")
    assert -(2**63) <= lock_key("scheduler") < 2**63


def test_single_leader(db_dsn: str) -> None:
    with psycopg.connect(db_dsn, autocommit=True) as a, psycopg.connect(db_dsn, autocommit=True) as b:
        la, lb = LeaderLock(a, "scheduler"), LeaderLock(b, "scheduler")
        assert la.try_acquire() is True
        assert la.try_acquire() is True  # re-entrant for the holder
        assert lb.try_acquire() is False
        assert la.still_held() is True
        assert lb.still_held() is False
        la.release()
        assert la.held is False
        assert lb.try_acquire() is True
        lb.release()


def test_leader_released_when_session_dies(db_dsn: str) -> None:
    a = psycopg.connect(db_dsn, autocommit=True)
    assert LeaderLock(a, "scheduler").try_acquire()
    a.close()
    with psycopg.connect(db_dsn, autocommit=True) as b:
        assert LeaderLock(b, "scheduler").try_acquire()


def test_leader_requires_autocommit(db_dsn: str) -> None:
    with psycopg.connect(db_dsn) as conn, pytest.raises(ValueError, match="autocommit"):
        LeaderLock(conn, "scheduler")
