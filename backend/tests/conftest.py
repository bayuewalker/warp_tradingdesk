from __future__ import annotations

from collections.abc import Iterator

import pytest

from warp.core.safety import EXECUTION_FLAGS
from warp.core.settings import get_settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate tests from the host environment: no execution flags, no secrets, no frontend."""
    for name in (*EXECUTION_FLAGS, "DATABASE_URL", "FRONTEND_DIST_DIR", "APP_ENV", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# ---------------------------------------------------------------- PostgreSQL integration fixtures
import itertools  # noqa: E402
import os  # noqa: E402
from typing import Any  # noqa: E402

import pg  # noqa: E402
import psycopg  # noqa: E402

_db_counter = itertools.count()


@pytest.fixture(scope="session")
def pg_cluster() -> Iterator[str]:
    if not pg.available():
        if os.environ.get("WARP_SKIP_DB_TESTS") == "1":
            pytest.skip("PostgreSQL server binaries not installed")
        pytest.fail("PostgreSQL server binaries (initdb, pg_ctl) are required; install postgresql")
    with pg.cluster() as dsn:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("create database warp_template")
        template_dsn = dsn.replace("dbname=postgres", "dbname=warp_template")
        with psycopg.connect(template_dsn, autocommit=True) as conn:
            conn.execute(pg.SUPABASE_STUBS.encode())
            from warp.db.migrate import apply_all

            apply_all(conn)
        yield dsn


@pytest.fixture
def db_dsn(pg_cluster: str) -> str:
    """A fresh, fully migrated database per test (cloned from the migrated template)."""
    name = f"warp_t{next(_db_counter)}"
    with psycopg.connect(pg_cluster, autocommit=True) as conn:
        conn.execute(f"create database {name} template warp_template".encode())
    return pg_cluster.replace("dbname=postgres", f"dbname={name}")


@pytest.fixture
def db(db_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(db_dsn, autocommit=True) as conn:
        yield conn
