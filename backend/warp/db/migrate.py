"""Single controlled migration runner (§11). Plain SQL files in warp/db/migrations, applied in order.

Each migration file records itself in ``public.warp_schema_migrations`` as its last statement, so files applied
through the Supabase MCP ``apply_migration`` and files applied by this runner are tracked identically.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from dataclasses import dataclass
from importlib import resources
from typing import Any

import psycopg

from warp.core.logging import configure_logging
from warp.core.settings import get_settings
from warp.db.connection import connect

log = logging.getLogger("warp.db.migrate")
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
LOCK_KEY = 0x5741_5250_0001  # "WARP" + 1: serialises concurrent runners


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def discover() -> list[Migration]:
    found: list[Migration] = []
    for entry in resources.files("warp.db.migrations").iterdir():
        match = _NAME.match(entry.name)
        if match:
            found.append(Migration(int(match.group(1)), match.group(2), entry.read_text(encoding="utf-8")))
    found.sort(key=lambda m: m.version)
    versions = [m.version for m in found]
    if versions != list(range(1, len(versions) + 1)):
        raise RuntimeError(f"migration versions must be contiguous from 1, got {versions}")
    for m in found:
        marker = f"values ({m.version}, '{m.name}')"
        if marker not in m.sql:
            raise RuntimeError(f"migration {m.version:04d} must record itself in warp_schema_migrations")
    return found


def applied_versions(conn: psycopg.Connection[Any]) -> dict[int, str]:
    row = conn.execute("select to_regclass('public.warp_schema_migrations')").fetchone()
    if row is None or row[0] is None:
        return {}
    return {int(v): str(n) for v, n in conn.execute("select version, name from public.warp_schema_migrations")}


def pending(conn: psycopg.Connection[Any], migrations: list[Migration]) -> list[Migration]:
    done = applied_versions(conn)
    for m in migrations:
        if m.version in done and done[m.version] != m.name:
            raise RuntimeError(f"migration {m.version:04d} recorded as {done[m.version]!r}, file is {m.name!r}")
    return [m for m in migrations if m.version not in done]


def apply_all(conn: psycopg.Connection[Any]) -> list[int]:
    """Apply pending migrations, each in its own transaction, under a session advisory lock."""
    migrations = discover()
    conn.autocommit = True
    conn.execute("select pg_advisory_lock(%s)", (LOCK_KEY,))
    try:
        todo = pending(conn, migrations)
        for m in todo:
            with conn.transaction():
                conn.execute(m.sql.encode())
            log.info("migration applied", extra={"version": m.version, "migration": m.name})
        return [m.version for m in todo]
    finally:
        conn.execute("select pg_advisory_unlock(%s)", (LOCK_KEY,))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="warp-migrate")
    parser.add_argument("--check", action="store_true", help="exit 1 if migrations are pending; apply nothing")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    if not settings.database_configured:
        log.warning("DATABASE_URL not configured; skipping migrations")
        return 0
    with connect(settings, "migrate", autocommit=True) as conn:
        if args.check:
            todo = pending(conn, discover())
            log.info("migration check", extra={"pending": [m.version for m in todo]})
            return 1 if todo else 0
        versions = apply_all(conn)
        log.info("migrations complete", extra={"applied": versions})
    return 0


if __name__ == "__main__":
    sys.exit(main())
