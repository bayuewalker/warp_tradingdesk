"""PR-007 tests: readiness DB round-trip, admin auth, kill switch + audit log, security headers."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from warp.api.app import create_app
from warp.api.db import database_check, expected_schema_version
from warp.api.security import FailureLimiter
from warp.core.settings import Settings

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(db_dsn: str) -> Iterator[TestClient]:
    app = create_app(Settings(DATABASE_URL=db_dsn, ADMIN_API_TOKEN=TOKEN))  # type: ignore[arg-type]
    with TestClient(app) as c:
        yield c


@pytest.fixture
def no_db_client() -> Iterator[TestClient]:
    with TestClient(create_app(Settings())) as c:
        yield c


def test_readyz_real_round_trip(client: TestClient) -> None:
    res = client.get("/readyz")
    assert res.status_code == 200, res.text
    db = res.json()["database"]
    assert db["status"] == "ok"
    assert db["schema_version"] == db["expected_schema_version"] == expected_schema_version() >= 2
    assert db["latency_ms"] >= 0
    assert "server_time" in db


def test_readyz_without_database(no_db_client: TestClient) -> None:
    res = no_db_client.get("/readyz")
    assert res.status_code == 503
    assert res.json()["database"] == {"status": "not_configured"}


def test_readyz_reports_unreachable_db_without_leaking() -> None:
    secret_dsn = "host=/nonexistent-socket-dir port=1 user=u password=hunter2hunter2 dbname=x"
    app = create_app(Settings(DATABASE_URL=secret_dsn))  # type: ignore[arg-type]
    pool = app.state.pool
    pool.open(wait=False)
    try:
        result = database_check(pool)
    finally:
        pool.close()
    assert result["status"] == "error"
    assert "hunter2" not in str(result)


def test_readyz_schema_behind(client: TestClient, db_dsn: str) -> None:
    with psycopg.connect(db_dsn, autocommit=True) as conn:
        conn.execute(
            "delete from warp_schema_migrations where version = (select max(version) from warp_schema_migrations)"
        )
    res = client.get("/readyz")
    assert res.status_code == 503
    assert res.json()["database"]["status"] == "schema_behind"


def test_healthz_still_liveness_only(client: TestClient) -> None:
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json()["database_configured"] is True


def test_security_headers_and_request_id(client: TestClient) -> None:
    res = client.get("/healthz", headers={"X-Request-ID": "abc123"})
    assert res.headers["X-Request-ID"] == "abc123"
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert len(client.get("/healthz").headers["X-Request-ID"]) == 32


def test_public_status(client: TestClient, no_db_client: TestClient) -> None:
    body = client.get("/api/v1/status").json()
    assert body["mode"] == "SIGNALS_ONLY"
    assert body["execution"] == "DISABLED"
    assert body["publication_kill_switch"] == {"enabled": False}
    assert no_db_client.get("/api/v1/status").json()["publication_kill_switch"] is None
    assert client.get("/api/v1/status").json()["processes"] == []
    assert no_db_client.get("/api/v1/status").json()["processes"] is None


ADMIN_PATHS = [
    "/api/v1/admin/queue",
    "/api/v1/admin/kill-switch",
    "/api/v1/admin/audit",
    "/api/v1/admin/processes",
]


@pytest.mark.parametrize("path", ADMIN_PATHS)
def test_admin_requires_token(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get(path, headers={"Authorization": f"Basic {TOKEN}"}).status_code == 401
    assert client.get(path, headers=AUTH).status_code == 200


def test_admin_disabled_without_token(db_dsn: str) -> None:
    with TestClient(create_app(Settings(DATABASE_URL=db_dsn))) as c:  # type: ignore[arg-type]
        assert c.get("/api/v1/admin/queue", headers=AUTH).status_code == 503


def test_admin_needs_database(no_db_client: TestClient) -> None:
    app = create_app(Settings(ADMIN_API_TOKEN=TOKEN))  # type: ignore[arg-type]
    with TestClient(app) as c:
        assert c.get("/api/v1/admin/queue", headers=AUTH).status_code == 503


def test_weak_admin_token_rejected_at_startup() -> None:
    with pytest.raises(ValueError, match="at least 32"):
        Settings(ADMIN_API_TOKEN="short")  # type: ignore[arg-type]


def test_failed_auth_is_rate_limited(client: TestClient) -> None:
    bad = {"Authorization": "Bearer nope", "Fly-Client-IP": "203.0.113.9"}
    codes = [client.get("/api/v1/admin/queue", headers=bad).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429
    # Even the right token is refused while blocked; other clients are unaffected.
    assert client.get("/api/v1/admin/queue", headers={**AUTH, "Fly-Client-IP": "203.0.113.9"}).status_code == 429
    assert client.get("/api/v1/admin/queue", headers={**AUTH, "Fly-Client-IP": "203.0.113.10"}).status_code == 200


def test_failure_limiter_window() -> None:
    lim = FailureLimiter(max_failures=2, window_s=10)
    lim.record("k", now=0)
    lim.record("k", now=1)
    assert lim.blocked("k", now=2)
    assert not lim.blocked("k", now=12)


def test_admin_queue_stats(client: TestClient) -> None:
    assert client.get("/api/v1/admin/queue", headers=AUTH).json() == {"counts": {}, "oldest_due_age_seconds": None}


def test_kill_switch_round_trip_writes_audit(client: TestClient, db_dsn: str) -> None:
    res = client.post("/api/v1/admin/kill-switch", json={"enabled": True, "reason": "maintenance"}, headers=AUTH)
    assert res.status_code == 200, res.text
    assert res.json()["enabled"] is True
    assert res.json()["updated_by"] == "admin-api"
    assert client.get("/api/v1/status").json()["publication_kill_switch"] == {"enabled": True}
    audit: list[dict[str, Any]] = client.get("/api/v1/admin/audit", headers=AUTH).json()
    assert audit[0]["action"] == "KILL_SWITCH_ENABLED"
    assert audit[0]["details"]["previous"] is False
    client.post("/api/v1/admin/kill-switch", json={"enabled": False, "reason": "done"}, headers=AUTH)
    with psycopg.connect(db_dsn) as conn:
        rows = conn.execute("select action from audit_log order by id").fetchall()
    assert [r[0] for r in rows] == ["KILL_SWITCH_ENABLED", "KILL_SWITCH_DISABLED"]


@pytest.mark.parametrize(
    "body", [{"enabled": True}, {"enabled": True, "reason": "x"}, {"enabled": True, "reason": "ok!", "extra": 1}]
)
def test_kill_switch_validation(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/api/v1/admin/kill-switch", json=body, headers=AUTH).status_code == 422


def test_no_execution_routes(client: TestClient) -> None:
    paths = {getattr(r, "path", "") for r in client.app.routes}  # type: ignore[attr-defined]
    for word in ("order", "trade", "execute", "position", "fill", "paper"):
        assert not any(word in p for p in paths), paths


def test_admin_processes_lists_heartbeats(client: TestClient, db: Any) -> None:
    db.execute(
        "insert into heartbeats (process_group, instance_id, details) values ('scheduler', 'm1', '{\"leader\": true}')"
    )
    body = client.get("/api/v1/admin/processes", headers=AUTH).json()
    assert body["processes"][0]["group"] == "scheduler"
    assert body["processes"][0]["details"] == {"leader": True}


def test_public_status_summarises_processes_without_ids(client: TestClient, db: Any) -> None:
    db.execute(
        """insert into heartbeats (process_group, instance_id, details, last_seen_at) values
           ('scheduler', 'sched-a', '{"leader": true}', now()),
           ('worker', 'wk-a', '{}', now()),
           ('worker', 'wk-old', '{}', now() - interval '1 hour')"""
    )
    body = client.get("/api/v1/status").json()
    by_group = {p["group"]: p for p in body["processes"]}
    assert by_group["scheduler"]["alive"] == 1
    assert by_group["scheduler"]["leader"] is True
    assert by_group["worker"]["alive"] == 1
    assert "leader" not in by_group["worker"]
    assert "sched-a" not in str(body)
    assert "wk-a" not in str(body)
