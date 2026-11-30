from __future__ import annotations

import os
from typing import Any

from arq.connections import RedisSettings
from arq.cron import cron

from tradedesk.jobs.runtime import execute


async def run_cycle_job(ctx: dict[str, Any], timeframe: str) -> dict[str, object]:
    del ctx
    return execute(timeframe)


class WorkerSettings:
    functions = [run_cycle_job]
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
