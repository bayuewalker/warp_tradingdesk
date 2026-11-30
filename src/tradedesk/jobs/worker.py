from __future__ import annotations

import os
from typing import Any

from arq.connections import RedisSettings
from arq.cron import cron

from tradedesk.core.safety import enforce_worker
from tradedesk.core.settings import Settings
from tradedesk.jobs.runtime import execute
from tradedesk.store import Repository, init_database


async def run_cycle_job(ctx: dict[str, Any], timeframe: str) -> dict[str, object]:
    del ctx
    return execute(timeframe)


async def startup(ctx: dict[str, Any]) -> None:
    del ctx
    enforce_worker(Settings())


async def shutdown(ctx: dict[str, Any]) -> None:
    del ctx
    settings = Settings()
    engine, factory = init_database(settings.database_url)
    session = factory()
    try:
        from tradedesk.core.clock import SystemClock

        now = SystemClock().now()
        repo = Repository(session)
        repo.set_state("worker_status", "stopped", "worker", now)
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
    await ctx["redis"].enqueue_job("run_cycle_job", timeframe, _queue_name="arq:queue")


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
