"""Signal persistence (§6, PR-019): lifecycle moves go through signal_events (DB-enforced), publication writes the
outbox row in the same transaction (§9 transactional outbox)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from warp.contracts.jobs import Correlation, EntityType, JobEnvelope, JobType
from warp.contracts.lifecycle import Actor, SignalState, transition
from warp.contracts.telegram import TelegramSignalMessage
from warp.queue import postgres as queue

Conn = psycopg.Connection[Any]


def current(conn: Conn, signal_id: uuid.UUID) -> tuple[SignalState, int]:
    row = conn.execute(
        "select state, state_version from public.signals where signal_id = %s for update", (signal_id,)
    ).fetchone()
    if row is None:
        raise LookupError(f"unknown signal {signal_id}")
    return SignalState(row[0]), int(row[1])


def move(conn: Conn, signal_id: uuid.UUID, target: SignalState, reason: str, actor: Actor) -> None:
    """Validated transition (contract + DB trigger). Must run inside a transaction."""
    state, version = current(conn, signal_id)
    ev = transition(
        state,
        target,
        signal_id=signal_id,
        sequence=version + 1,
        reason=reason[:280],
        actor=actor,
        occurred_at=datetime.now(UTC),
    )
    conn.execute(
        """insert into public.signal_events (signal_id, sequence, from_state, to_state, reason, actor, occurred_at)
           values (%s, %s, %s, %s, %s, %s, %s)""",
        (ev.signal_id, ev.sequence, ev.from_state.value, ev.to_state.value, ev.reason, ev.actor.value, ev.occurred_at),
    )


def publish(conn: Conn, message: TelegramSignalMessage) -> None:
    """APPROVED -> PUBLISHED, outbox row and delivery job, atomically."""
    with conn.transaction():
        conn.execute("update public.signals set rank = %s where signal_id = %s", (message.rank, message.signal_id))
        move(conn, message.signal_id, SignalState.PUBLISHED, "ranked signal queued to Telegram outbox", Actor.SYSTEM)
        conn.execute(
            """insert into public.outbox_messages (outbox_id, idempotency_key, signal_id, payload)
               values (%s, %s, %s, %s) on conflict (idempotency_key) do nothing""",
            (message.outbox_id, message.idempotency_key, message.signal_id, Jsonb(message.model_dump(mode="json"))),
        )
        now = datetime.now(UTC)
        queue.enqueue(
            conn,
            JobEnvelope(
                job_id=uuid.uuid4(),
                job_type=JobType.DELIVER_OUTBOX,
                entity_type=EntityType.OUTBOX_MESSAGE,
                entity_id=message.outbox_id,
                idempotency_key=f"deliver:{message.outbox_id}",
                max_attempts=8,
                priority=1,
                created_at=now,
                available_at=now,
                correlation=Correlation(signal_id=message.signal_id),
            ),
        )
