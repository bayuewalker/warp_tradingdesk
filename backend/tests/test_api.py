from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from warp.api.app import create_app
from warp.core.settings import Settings


def test_healthz_ok_without_database() -> None:
    client = TestClient(create_app(Settings()))
    res = client.get("/healthz")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["mode"] == "SIGNALS_ONLY"
    assert body["execution"] == "DISABLED"
    assert body["database_configured"] is False


def test_healthz_never_leaks_database_url() -> None:
    secret = "postgresql://user:s3cr3t@example.invalid:5432/db"
    client = TestClient(create_app(Settings(DATABASE_URL=secret)))  # type: ignore[arg-type]
    res = client.get("/healthz")
    assert res.json()["database_configured"] is True
    assert "s3cr3t" not in res.text


def test_serves_frontend_when_dist_present(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>W.A.R.P</title>")
    client = TestClient(create_app(Settings(FRONTEND_DIST_DIR=str(tmp_path))))
    assert client.get("/healthz").status_code == 200
    res = client.get("/")
    assert res.status_code == 200
    assert "W.A.R.P" in res.text


def test_no_frontend_mount_without_dist() -> None:
    client = TestClient(create_app(Settings()))
    assert client.get("/").status_code == 404
