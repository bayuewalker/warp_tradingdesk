"""Single-leader guard via a Postgres session advisory lock (ADR-003).

The lock lives as long as the session, so the connection must be a dedicated, direct or *session*-pooled
connection (Supabase port 5432), never the transaction pooler. A crashed leader's lock is released by Postgres.
"""

from __future__ import annotations

import hashlib
from typing import Any

import psycopg


def lock_key(name: str) -> int:
    """Stable signed 64-bit key for a lock name (independent of PYTHONHASHSEED)."""
    return int.from_bytes(hashlib.sha256(f"warp:{name}".encode()).digest()[:8], "big", signed=True)


class LeaderLock:
    def __init__(self, conn: psycopg.Connection[Any], name: str) -> None:
        if not conn.autocommit:
            raise ValueError("LeaderLock needs an autocommit session connection")
        self._conn = conn
        self.name = name
        self.key = lock_key(name)
        self._held = False

    @property
    def held(self) -> bool:
        return self._held

    def try_acquire(self) -> bool:
        if not self._held:
            row = self._conn.execute("select pg_try_advisory_lock(%s)", (self.key,)).fetchone()
            self._held = bool(row and row[0])
        return self._held

    def still_held(self) -> bool:
        """Re-verify against pg_locks (e.g. after a reconnect). A bigint advisory key maps to classid/objid halves."""
        unsigned = self.key & 0xFFFF_FFFF_FFFF_FFFF
        row = self._conn.execute(
            """select exists(select 1 from pg_locks
                where locktype = 'advisory' and pid = pg_backend_pid() and granted
                  and classid = %s::bigint::oid and objid = %s::bigint::oid and objsubid = 1)""",
            (unsigned >> 32, unsigned & 0xFFFF_FFFF),
        ).fetchone()
        self._held = bool(row and row[0])
        return self._held

    def release(self) -> None:
        if self._held:
            self._conn.execute("select pg_advisory_unlock(%s)", (self.key,))
            self._held = False
