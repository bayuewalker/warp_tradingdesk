"""PR-027 tests: Postgres-backed auth limiter, token rotation, audit redaction, hardened headers.

Regression note: the limiter must commit its writes BEFORE raising. Raising the 429 inside
pool.connection() would roll the transaction back, the failure rows would vanish, and a
brute-force client would never actually be locked out. test_block_persists_after_429 pins that.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from warp.api.app import create_app
from warp.api.auth_limit import MAX_FAILURES
from warp.core.settings import Settings
from warp.db import migrate

TOKEN = "t" * 40
OLD_TOKEN = "o" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(db_dsn: str) -> Iterator[TestClient]:
    app = create_app(Settings(DATABASE_URL=db_dsn, ADMIN_API_TOKEN=TOKEN))  # type: ignore[arg-type]
    with TestClient(app) as c:
        yield c


def test_auth_failures_table_exists_rls_no_policy(db: Any) -> None:
    rows = db.execute(
        "select rowsecurity from pg_tables where schemaname='public' and tablename='auth_failures'"
    ).fetchall()
    assert rows == [(True,)]
    assert db.execute("select count(*) from pg_policies where tablename='auth_failures'").fetchone() == (0,)


def test_pending_migrations_empty_after_0006(db: Any) -> None:
    assert migrate.pending(db, migrate.discover()) == []
    assert migrate.applied_versions(db).get(6) == "auth_failures"


def test_failed_auth_persisted_and_blocks(client: TestClient, db: Any) -> None:
    """The MAX_FAILURES-th bad attempt itself is refused with 429 (fail-closed at the threshold)."""
    bad = {"Authorization": "Bearer nope", "Fly-Client-IP": "203.0.113.9"}
    codes = [client.get("/api/v1/admin/queue", headers=bad).status_code for _ in range(MAX_FAILURES + 1)]
    assert codes[: MAX_FAILURES - 1] == [401] * (MAX_FAILURES - 1)
    assert codes[MAX_FAILURES - 1] == 429
    assert codes[MAX_FAILURES] == 429  # stays blocked
    assert db.execute("select count(*) from auth_failures").fetchone() == (MAX_FAILURES,)
    actions = [r[0] for r in db.execute("select action from audit_log order by id").fetchall()]
    assert "AUTH_BLOCK" in actions


def test_block_persists_after_429(client: TestClient, db: Any) -> None:
    """Regression: the failure rows that caused the 429 must survive the 429 response itself."""
    bad = {"Authorization": "Bearer nope", "Fly-Client-IP": "203.0.113.9"}
    for _ in range(MAX_FAILURES):
        assert client.get("/api/v1/admin/queue", headers=bad).status_code in (401, 429)
    assert db.execute("select count(*) from auth_failures").fetchone() == (MAX_FAILURES,)
    # Blocked client retries: no new failure rows, no repeated AUTH_BLOCK audit spam.
    for _ in range(3):
        assert client.get("/api/v1/admin/queue", headers=bad).status_code == 429
    assert db.execute("select count(*) from auth_failures").fetchone() == (MAX_FAILURES,)
    assert db.execute("select count(*) from audit_log where action = 'AUTH_BLOCK'").fetchone() == (1,)


def test_block_survives_new_client_instance(client: TestClient) -> None:
    """The limit must hold across processes: a fresh app against the same DB is still blocked."""
    bad = {"Authorization": "Bearer nope", "Fly-Client-IP": "198.51.100.7"}
    for _ in range(MAX_FAILURES):
        client.get("/api/v1/admin/queue", headers=bad)
    dsn = client.app.state.settings.DATABASE_URL.get_secret_value()  # type: ignore[attr-defined]
    app2 = create_app(Settings(DATABASE_URL=dsn, ADMIN_API_TOKEN=TOKEN))  # type: ignore[arg-type]
    with TestClient(app2) as c2:
        assert c2.get("/api/v1/admin/queue", headers={**AUTH, "Fly-Client-IP": "198.51.100.7"}).status_code == 429


def test_good_token_and_other_clients_unaffected(client: TestClient) -> None:
    other = {"Authorization": "Bearer nope", "Fly-Client-IP": "203.0.113.9"}
    for _ in range(MAX_FAILURES):
        client.get("/api/v1/admin/queue", headers=other)
    assert client.get("/api/v1/admin/queue", headers={**AUTH, "Fly-Client-IP": "203.0.113.10"}).status_code == 200
    assert client.get("/api/v1/admin/queue", headers={**AUTH, "Fly-Client-IP": "203.0.113.9"}).status_code == 429


def test_rotation_previous_token_accepted(db_dsn: str) -> None:
    settings = Settings(DATABASE_URL=db_dsn, ADMIN_API_TOKEN=TOKEN, ADMIN_API_TOKEN_PREVIOUS=OLD_TOKEN)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as c:
        res = c.get("/api/v1/admin/queue", headers={"Authorization": f"Bearer {OLD_TOKEN}"})
        assert res.status_code == 200, res.text


def test_weak_previous_token_rejected() -> None:
    with pytest.raises(ValueError, match="at least 32"):
        Settings(ADMIN_API_TOKEN=TOKEN, ADMIN_API_TOKEN_PREVIOUS="short")  # type: ignore[arg-type]


def test_audit_no_raw_client_ip(client: TestClient) -> None:
    client.post("/api/v1/admin/kill-switch", json={"enabled": True, "reason": "maintenance"}, headers=AUTH)
    rows = client.get("/api/v1/admin/audit", headers=AUTH).json()
    blob = str(rows)
    assert "127.0.0.1" not in blob and "testclient" not in blob.lower()
    assert all(str(r["details"].get("client", "")).startswith("ip:") for r in rows)


def test_hardened_security_headers(client: TestClient) -> None:
    res = client.get("/healthz")
    csp = res.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp and "object-src 'none'" in csp
    assert res.headers["Strict-Transport-Security"].startswith("max-age=31536000")
    assert "camera" in res.headers["Permissions-Policy"]
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"


def test_blocked_client_does_not_spam_desk_refresh(client: TestClient, db: Any) -> None:
    """audit_log has a desk-notify trigger: an already-blocked client must not add rows on every retry."""
    bad = {"Authorization": "Bearer nope", "Fly-Client-IP": "203.0.113.77"}
    for _ in range(MAX_FAILURES):
        client.get("/api/v1/admin/queue", headers=bad)
    before = db.execute("select count(*) from audit_log").fetchone()[0]
    for _ in range(5):
        client.get("/api/v1/admin/queue", headers=bad)
    after = db.execute("select count(*) from audit_log").fetchone()[0]
    assert after == before