"""Scheduler process entry. Fly starts it with `arq tradedesk.jobs.worker.SchedulerSettings`."""

from tradedesk.jobs.worker import SchedulerSettings

__all__ = ["SchedulerSettings"]
