"""PR-008: fly.toml runs api + worker + scheduler, every execution flag stays false (ADR-005)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
FLY: dict[str, Any] = tomllib.loads((ROOT / "fly.toml").read_text())


def test_process_groups() -> None:
    assert FLY["processes"] == {
        "api": "python -m warp.entrypoints.web",
        "worker": "python -m warp.entrypoints.worker",
        "scheduler": "python -m warp.entrypoints.scheduler",
    }


def test_only_api_is_public() -> None:
    assert FLY["http_service"]["processes"] == ["api"]


def test_background_groups_have_health_checks() -> None:
    checked = {g for c in FLY["checks"].values() for g in c["processes"]}
    assert checked == {"worker", "scheduler"}
    for check in FLY["checks"].values():
        assert (check["type"], check["port"], check["path"]) == ("http", 8081, "/healthz")


def test_every_group_has_a_vm() -> None:
    assert {g for vm in FLY["vm"] for g in vm["processes"]} == set(FLY["processes"])


def test_execution_flags_false_and_no_ack() -> None:
    env = FLY["env"]
    for flag in ("PAPER_TRADING_ENABLED", "LIVE_EXECUTION_ENABLED", "MT5_EXECUTION_ENABLED"):
        assert env[flag] == "false"
    assert env["THREECOMMAS_EXECUTION_ENABLED"] == "false"
    assert "WARP_LIVE_EXECUTION_ACK" not in env
    assert "TRADING_MODE" not in env
