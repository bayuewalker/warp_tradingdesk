from __future__ import annotations

import pytest

from warp.core.settings import get_settings
from warp.db import migrate
from warp.db.connection import DatabaseNotConfiguredError, connect, connect_kwargs, dsn, tls_kwargs


def test_skips_without_database() -> None:
    assert migrate.main([]) == 0


def test_dsn_requires_configuration() -> None:
    with pytest.raises(DatabaseNotConfiguredError):
        dsn(get_settings())


def test_connect_kwargs_pooler_safe() -> None:
    kw = connect_kwargs("web")
    assert kw["prepare_threshold"] is None
    assert kw["application_name"] == "warp-web"
    assert "statement_timeout" in kw["options"]


def test_cli_applies_and_checks(pg_cluster: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import psycopg

    with psycopg.connect(pg_cluster, autocommit=True) as conn:
        conn.execute("create database warp_cli")
    target = pg_cluster.replace("dbname=postgres", "dbname=warp_cli")
    with psycopg.connect(target, autocommit=True) as conn:
        from pg import SUPABASE_STUBS

        stubs = "\n".join(line for line in SUPABASE_STUBS.splitlines() if not line.startswith("create role"))
        conn.execute(stubs.encode())
    monkeypatch.setenv("DATABASE_URL", target)
    get_settings.cache_clear()
    assert migrate.main(["--check"]) == 1  # everything pending on an empty database
    assert migrate.main([]) == 0
    assert migrate.main(["--check"]) == 0
    with connect(get_settings(), "test") as conn:
        assert set(migrate.applied_versions(conn)) == {m.version for m in migrate.discover()}


@pytest.mark.parametrize(
    ("conninfo", "expected"),
    [
        ("postgresql://u:p@aws-0-x.pooler.supabase.com:5432/postgres", {"sslmode": "require"}),
        ("postgresql://u:p@db.example.com/postgres?sslmode=verify-full", {}),
        ("host=/tmp/sock dbname=x", {}),
        ("postgresql://u@localhost/x", {}),
        ("dbname=x", {}),
    ],
)
def test_tls_required_for_network_hosts(conninfo: str, expected: dict[str, str]) -> None:
    assert tls_kwargs(conninfo) == expected
