from __future__ import annotations

import importlib
import logging

import pytest

GROUPS = ["web", "worker", "scanner", "orchestrator", "ai_worker", "signal_worker", "telegram", "scheduler", "monitor"]


@pytest.mark.parametrize("module", GROUPS)
def test_entrypoint_dry_run_exits_zero(module: str) -> None:
    mod = importlib.import_module(f"warp.entrypoints.{module}")
    assert mod.main(["--dry-run"]) == 0


@pytest.mark.parametrize("module", GROUPS)
def test_entrypoint_refuses_execution_flags(module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from warp.core.safety import ExecutionRefusedError
    from warp.core.settings import get_settings

    monkeypatch.setenv("MT5_EXECUTION_ENABLED", "true")
    get_settings.cache_clear()
    mod = importlib.import_module(f"warp.entrypoints.{module}")
    with pytest.raises(ExecutionRefusedError):
        mod.main(["--dry-run"])


def test_logging_redacts_secret_fields() -> None:
    from warp.core.logging import REDACTED, JsonFormatter

    record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", None, None)
    record.telegram_bot_token = "123:abc"
    record.group = "web"
    out = JsonFormatter().format(record)
    assert "123:abc" not in out
    assert REDACTED in out
    assert '"group": "web"' in out


def test_all_subpackages_have_docstrings() -> None:
    names = [
        "api",
        "core",
        "contracts",
        "market",
        "orchestration",
        "agents",
        "providers",
        "risk",
        "signals",
        "delivery",
        "queue",
        "scheduler",
        "monitor",
        "db",
        "runtime",
    ]
    for name in names:
        mod = importlib.import_module(f"warp.{name}")
        assert mod.__doc__, name
        assert mod.__doc__.strip(), name
