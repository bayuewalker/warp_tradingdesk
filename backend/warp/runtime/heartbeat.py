"""Heartbeat upserts into public.heartbeats (§11 monitor input)."""

from __future__ import annotations

import os
import socket
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


def instance_id() -> str:
    # FLY_MACHINE_ID is set on Fly machines; fall back to hostname + pid locally.
    return os.environ.get("FLY_MACHINE_ID") or f"{socket.gethostname()}-{os.getpid()}"


def beat(conn: psycopg.Connection[Any], group: str, instance: str, details: dict[str, Any]) -> None:
    conn.execute(
        """insert into public.heartbeats (process_group, instance_id, details)
           values (%s, %s, %s)
           on conflict (process_group, instance_id)
           do update set last_seen_at = now(), details = excluded.details""",
        (group, instance, Jsonb(details)),
    )
