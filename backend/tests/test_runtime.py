"""PR-008: worker / scheduler process groups on the Postgres queue and advisory-lock leader (ADR-003)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from warp.contracts.jobs import JobType
from warp.queue import postgres as q
from warp.queue.postgres import ClaimedJob
from warp.runtime import health
from warp.runtime.health import ProcessState
from warp.runtime.scheduler import Scheduler, heartbeat_job
from warp.runtime.worker import Worker
from warp.scheduler.leader import lock_key

Conn = psycopg.Connection[Any]


def _connector(dsn: str) -> Any:
    opened: list[Conn] = []

    def connect() -> Conn:
        conn = psycopg.connect(dsn, autocommit=True)
        opened.append(conn)
        return conn

    connect.opened = opened  # type: ignore[attr-defined]
    return connect


def _heartbeat(db: Conn, group: str, instance: str) -> dict[str, Any]:
    row = db.execute(
        "select details from heartbeats where process_group = %s and instance_id = %s", (group, instance)
    ).fetchone()
    assert row is not None
    return dict(row[0])


def test_heartbeat_job_is_idempotent_per_minute() -> None:
    t = datetime(2026, 12, 1, 12, 0, 5, tzinfo=UTC)
    a, b = heartbeat_job(t), heartbeat_job(t.replace(second=55))
    assert a.idempotency_key == b.idempotency_key
    assert a.entity_id == b.entity_id
    assert heartbeat_job(t.replace(minute=1)).idempotency_key != a.idempotency_key


def test_single_leader_and_failover(db: Conn, db_dsn: str) -> None:
    s1 = Scheduler(_connector(db_dsn), ProcessState("scheduler", 90), "s1")
    s2 = Scheduler(_connector(db_dsn), ProcessState("scheduler", 90), "s2")
    try:
        assert s1.run_once() is True
        assert s2.run_once() is False
        assert s1.run_once() is True  # still leader; same-minute heartbeat job is not duplicated
        assert db.execute("select count(*) from jobs where job_type = 'HEARTBEAT'").fetchone() == (1,)
        locks = db.execute(
            "select count(*) from pg_locks where locktype = 'advisory' and granted and objsubid = 1 "
            "and ((classid::bigint << 32) | objid::bigint) = %s",
            (lock_key("scheduler") & 0xFFFF_FFFF_FFFF_FFFF,),
        ).fetchone()
        assert locks == (1,)
        assert _heartbeat(db, "scheduler", "s1")["leader"] is True
        assert _heartbeat(db, "scheduler", "s2")["leader"] is False
        s1.close()  # leader stops -> standby takes over on its next tick
        assert s2.run_once() is True
        assert s2.is_leader
    finally:
        s1.close()
        s2.close()


def test_scheduler_detects_lost_lock_and_reacquires(db: Conn, db_dsn: str) -> None:
    connect = _connector(db_dsn)
    s = Scheduler(connect, ProcessState("scheduler", 90), "s1")
    try:
        assert s.run_once() is True
        conn = connect.opened[0]
        conn.execute("select pg_advisory_unlock_all()")  # simulate a lost lock
        assert s.run_once() is True  # notices and re-acquires (nobody else holds it)
    finally:
        s.close()


def test_scheduler_reaps_expired_leases(db: Conn, db_dsn: str) -> None:
    job = heartbeat_job(datetime.now(UTC))
    q.enqueue(db, job)
    q.claim(db, "dead-worker", lease_seconds=5)
    db.execute("update jobs set lease_expires_at = now() - interval '1 minute'")
    s = Scheduler(_connector(db_dsn), ProcessState("scheduler", 90), "s1")
    try:
        s.run_once()
        assert s.reaped == 1
    finally:
        s.close()


def test_worker_processes_scheduler_heartbeat_end_to_end(db: Conn, db_dsn: str) -> None:
    s = Scheduler(_connector(db_dsn), ProcessState("scheduler", 90), "s1")
    w = Worker(_connector(db_dsn), ProcessState("worker", 62), "w1")
    try:
        s.run_once()
        assert w.run_once() == 1
        status = db.execute("select status from jobs where job_type = 'HEARTBEAT'").fetchone()
        assert status == ("SUCCEEDED",)
        details = _heartbeat(db, "worker", "w1")
        assert w.processed == 1
        assert str(details["last_heartbeat_job"]).startswith("heartbeat:")
        assert w.run_once() == 0
        assert w.state.snapshot()[0] is True
    finally:
        s.close()
        w.close()


def test_worker_failure_goes_through_retry_path(db: Conn, db_dsn: str) -> None:
    def boom(conn: Conn, job: ClaimedJob) -> None:
        raise RuntimeError("handler exploded")

    q.enqueue(db, heartbeat_job(datetime.now(UTC)))
    w = Worker(_connector(db_dsn), ProcessState("worker", 62), "w1", handlers={JobType.HEARTBEAT: boom})
    try:
        assert w.run_once() == 1
        assert w.failed == 1
        row = db.execute("select status, last_error from jobs").fetchone()
        assert row is not None
        assert row[0] == "FAILED"
        assert "handler exploded" in row[1]
    finally:
        w.close()


def test_worker_only_claims_types_it_handles(db: Conn, db_dsn: str) -> None:
    from test_queue import _job

    q.enqueue(db, _job(job_type=JobType.ANALYZE_CANDIDATE))
    w = Worker(_connector(db_dsn), ProcessState("worker", 62), "w1")
    try:
        assert w.run_once() == 0
        assert db.execute("select status from jobs").fetchone() == ("QUEUED",)
    finally:
        w.close()


def test_run_loops_stop_on_event(db_dsn: str) -> None:
    stop = threading.Event()
    w = Worker(_connector(db_dsn), ProcessState("worker", 62), "w1")
    s = Scheduler(_connector(db_dsn), ProcessState("scheduler", 90), "s1")
    threads = [threading.Thread(target=x.run, args=(stop,)) for x in (w, s)]
    for t in threads:
        t.start()
    stop.set()
    for t in threads:
        t.join(timeout=10)
        assert not t.is_alive()


def test_worker_reconnects_after_operational_error(db_dsn: str) -> None:
    calls = {"n": 0}
    real = _connector(db_dsn)
    stop = threading.Event()

    def flaky() -> Conn:
        calls["n"] += 1
        if calls["n"] == 1:
            raise psycopg.OperationalError("db down")
        stop.set()
        return real()

    Worker(flaky, ProcessState("worker", 62), "w1").run(stop)
    assert calls["n"] == 2


def _get(port: int) -> tuple[int, dict[str, Any]]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_health_endpoint_reflects_loop_liveness() -> None:
    now = {"t": 100.0}
    state = ProcessState("scheduler", stale_after_s=10, clock=lambda: now["t"])
    server = health.serve(state, port=0, host="127.0.0.1")
    port = server.server_address[1]
    try:
        assert _get(port)[0] == 503  # never ticked
        state.tick(leader=True)
        code, body = _get(port)
        assert code == 200
        assert body["leader"] is True
        assert body["group"] == "scheduler"
        now["t"] += 11
        assert _get(port)[0] == 503  # stale loop -> Fly restarts the machine
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/other", timeout=5)
    finally:
        server.shutdown()
        server.server_close()


def test_process_requires_database(monkeypatch: pytest.MonkeyPatch) -> None:
    from warp.entrypoints import scheduler, worker

    assert worker.main([]) == 2
    assert scheduler.main([]) == 2


def test_process_runs_and_stops_on_sigterm(monkeypatch: pytest.MonkeyPatch, db_dsn: str) -> None:
    import os
    import signal

    from warp.entrypoints import worker

    monkeypatch.setenv("DATABASE_URL", db_dsn.replace(" ", " "))
    monkeypatch.setenv("WARP_HEALTH_PORT", "0")
    timer = threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        assert worker.main([]) == 0
    finally:
        timer.cancel()
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.default_int_handler)


def test_scheduler_enqueues_pipeline_jobs_when_enabled(db: Conn, db_dsn: str) -> None:
    s = Scheduler(_connector(db_dsn), ProcessState("scheduler", 90), "s1", pipeline_enabled=True)
    try:
        s.run_once()
        types = {r[0] for r in db.execute("select job_type from jobs").fetchall()}
        assert types == {"HEARTBEAT", "REFRESH_MARKET", "SCREEN_UNIVERSE"}
    finally:
        s.close()


def test_worker_build_registers_pipeline_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    from warp.core.settings import get_settings
    from warp.entrypoints import worker as wk

    monkeypatch.setenv("PIPELINE_ENABLED", "true")
    get_settings.cache_clear()
    w = wk._build(lambda: None, ProcessState("worker", 62), "w1")
    assert {JobType.HEARTBEAT, JobType.ANALYZE_CANDIDATE, JobType.DELIVER_OUTBOX} <= set(w.handlers)
    monkeypatch.delenv("PIPELINE_ENABLED")
    get_settings.cache_clear()
    assert set(wk._build(lambda: None, ProcessState("worker", 62), "w1").handlers) == {JobType.HEARTBEAT}
