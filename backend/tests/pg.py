"""Ephemeral local PostgreSQL for integration tests (no Docker, no network).

Starts a throwaway cluster with initdb/pg_ctl on a unix socket, adds the Supabase roles and a minimal
``auth.jwt()`` stub so the real migrations (RLS policies included) run unchanged. Set WARP_SKIP_DB_TESTS=1
to skip when PostgreSQL server binaries are unavailable (the coverage gate will then fail by design).
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SUPABASE_STUBS = """
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create schema auth;
grant usage on schema auth to anon, authenticated, service_role;
create function auth.jwt() returns jsonb language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb
$$;
grant execute on function auth.jwt() to anon, authenticated, service_role;
"""


def _bin(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    candidates = sorted(glob.glob(f"/usr/lib/postgresql/*/bin/{name}"))
    return candidates[-1] if candidates else None


def available() -> bool:
    return all(_bin(n) for n in ("initdb", "pg_ctl"))


@contextmanager
def cluster() -> Iterator[str]:
    """Yield a libpq DSN (superuser ``postgres``) to a fresh cluster; stopped and deleted afterwards."""
    initdb, pg_ctl = _bin("initdb"), _bin("pg_ctl")
    assert initdb is not None
    assert pg_ctl is not None
    root = Path(tempfile.mkdtemp(prefix="warp-pg-"))
    data, sock = root / "data", root / "sock"
    sock.mkdir()
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    subprocess.run(  # noqa: S603
        [initdb, "-D", str(data), "-U", "postgres", "--auth=trust", "-E", "UTF8"],
        check=True,
        capture_output=True,
        env=env,
    )
    opts = f"-c listen_addresses='' -k {sock} -c fsync=off -c synchronous_commit=off -c full_page_writes=off"
    subprocess.run(  # noqa: S603
        [pg_ctl, "-D", str(data), "-o", opts, "-w", "-l", str(root / "log"), "start"],
        check=True,
        capture_output=True,
        env=env,
    )
    try:
        yield f"host={sock} port=5432 user=postgres dbname=postgres"
    finally:
        subprocess.run([pg_ctl, "-D", str(data), "-m", "immediate", "stop"], capture_output=True, env=env)  # noqa: S603
        shutil.rmtree(root, ignore_errors=True)
