"""Postgres job queue envelope (ADR-003): every job references a persisted entity and is retry-safe."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, model_validator

from warp.contracts.base import ContractModel, SchemaVersion, UtcDatetime


class JobType(StrEnum):
    SCREEN_UNIVERSE = "SCREEN_UNIVERSE"
    REFRESH_MARKET = "REFRESH_MARKET"
    ANALYZE_CANDIDATE = "ANALYZE_CANDIDATE"
    RUN_AGENT = "RUN_AGENT"
    VALIDATE_SIGNAL = "VALIDATE_SIGNAL"
    PUBLISH_SIGNAL = "PUBLISH_SIGNAL"
    DELIVER_OUTBOX = "DELIVER_OUTBOX"
    EXPIRE_SIGNALS = "EXPIRE_SIGNALS"
    HEARTBEAT = "HEARTBEAT"


class EntityType(StrEnum):
    CANDIDATE_EVENT = "CANDIDATE_EVENT"
    AGENT_RUN = "AGENT_RUN"
    SIGNAL = "SIGNAL"
    OUTBOX_MESSAGE = "OUTBOX_MESSAGE"
    SCHEDULE_TICK = "SCHEDULE_TICK"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"  # will retry while attempt < max_attempts
    DEAD = "DEAD"  # retries exhausted; needs operator attention


class Correlation(ContractModel):
    """Correlation ids carried into structured logs (§11)."""

    event_id: UUID | None = None
    run_id: UUID | None = None
    signal_id: UUID | None = None


class JobEnvelope(ContractModel):
    schema_version: SchemaVersion = "1.0"
    job_id: UUID
    job_type: JobType
    entity_type: EntityType
    entity_id: UUID
    idempotency_key: Annotated[str, Field(min_length=8, max_length=200)]
    status: JobStatus = JobStatus.QUEUED
    attempt: Annotated[int, Field(ge=0)] = 0
    max_attempts: Annotated[int, Field(ge=1, le=20)] = 5
    priority: Annotated[int, Field(ge=0, le=9)] = 5
    available_at: UtcDatetime
    created_at: UtcDatetime
    lease_expires_at: UtcDatetime | None = None
    correlation: Correlation = Correlation()

    @model_validator(mode="after")
    def _rules(self) -> JobEnvelope:
        if self.attempt > self.max_attempts:
            raise ValueError("attempt cannot exceed max_attempts")
        if self.status is JobStatus.RUNNING and self.lease_expires_at is None:
            raise ValueError("a RUNNING job needs lease_expires_at")
        if self.status is JobStatus.DEAD and self.attempt < self.max_attempts:
            raise ValueError("a job is DEAD only after max_attempts")
        if self.available_at < self.created_at:
            raise ValueError("available_at cannot precede created_at")
        return self
