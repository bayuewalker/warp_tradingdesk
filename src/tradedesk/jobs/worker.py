from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

from arq.connections import RedisSettings
from arq.cron import cron

from tradedesk.core.clock import SystemClock, bar_close_time, last_closed_open
from tradedesk.core.safety import enforce_worker
from tradedesk.core.settings import Settings
from tradedesk.jobs.runtime import execute
from tradedesk.store import Repository, init_database


async def run_cycle_job(ctx: dict[str, Any], timeframe: str) -> dict[str, object]:
    del ctx
    return execute(timeframe)


def cycle_job_id(timeframe: str, now: datetime) -> str:
    """One queue id per closed bar, so a repeated scheduler tick does not enqueue a second cycle."""
    closed = bar_close_time(last_closed_open(now, timeframe), timeframe).astimezone(UTC)
    return f"cycle:{timeframe}:{closed.strftime('%Y%m%dT%H%M%SZ')}"


async def startup(ctx: dict[str, Any]) -> None:
    del ctx
    settings = Settings()
    enforce_worker(settings)
    _record_worker(settings, "idle")


async def shutdown(ctx: dict[str, Any]) -> None:
    del ctx
    _record_worker(Settings(), "stopped")


def _record_worker(settings: Settings, status: str) -> None:
    engine, factory = init_database(settings.database_url)
    session = factory()
    try:
        now = SystemClock().now()
        repo = Repository(session)
        if status != "stopped":
            repo.set_state("worker_heartbeat", now.isoformat(), "worker", now)
        repo.set_state("worker_status", status, "worker", now)
        repo.commit()
    finally:
        session.close()
        engine.dispose()


class WorkerSettings:
    functions = [run_cycle_job]
    on_startup = startup
    on_shutdown = shutdown
    queue_name = "arq:queue"
    redis_settings = RedisSettings.from_dsn(os.environ.get("REDIS_URL", "redis://localhost:6379"))


async def enqueue_cycle(ctx: dict[str, Any], timeframe: str) -> None:
    await ctx["redis"].enqueue_job(
        "run_cycle_job",
        timeframe,
        _job_id=cycle_job_id(timeframe, SystemClock().now()),
        _queue_name="arq:queue",
    )


async def enqueue_1h(ctx: dict[str, Any]) -> None:
    await enqueue_cycle(ctx, "1H")


async def enqueue_4h(ctx: dict[str, Any]) -> None:
    await enqueue_cycle(ctx, "4H")


class SchedulerSettings:
    functions = [enqueue_1h, enqueue_4h]
    queue_name = "arq:scheduler"
    cron_jobs = [
        cron(enqueue_1h, minute={0}, second=20),
        cron(enqueue_4h, hour={0, 4, 8, 12, 16, 20}, minute={0}, second=20),
    ]
    redis_settings = RedisSettings.from_dsn(os.environ.get("REDIS_URL", "redis://localhost:6379"))
