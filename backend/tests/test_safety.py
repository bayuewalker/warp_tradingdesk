from __future__ import annotations

import pytest

from warp.core.safety import EXECUTION_FLAGS, ExecutionRefusedError, assert_signals_only, enabled_execution_flags
from warp.core.settings import Settings


def test_defaults_are_signals_only() -> None:
    settings = Settings()
    assert enabled_execution_flags(settings) == []
    assert_signals_only(settings)


@pytest.mark.parametrize("flag", EXECUTION_FLAGS)
def test_any_execution_flag_refuses_startup(flag: str) -> None:
    settings = Settings(**{flag: True})  # type: ignore[arg-type]
    with pytest.raises(ExecutionRefusedError, match=flag):
        assert_signals_only(settings)


@pytest.mark.parametrize("flag", EXECUTION_FLAGS)
def test_flag_from_environment_refuses_startup(flag: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(flag, "true")
    with pytest.raises(ExecutionRefusedError):
        assert_signals_only(Settings())


def test_paper_is_an_execution_flag() -> None:
    assert "PAPER_TRADING_ENABLED" in EXECUTION_FLAGS


def test_create_app_refuses_when_flag_enabled() -> None:
    from warp.api.app import create_app

    with pytest.raises(ExecutionRefusedError):
        create_app(Settings(LIVE_EXECUTION_ENABLED=True))


def test_model_ids_unverified_until_real_values() -> None:
    assert Settings().model_ids_verified is False
    placeholders = Settings(NVIDIA_MODEL_DEFAULT="<APPROVED_MODEL_ID>", OPENROUTER_MODEL_DEFAULT="<APPROVED_MODEL_ID>")
    assert placeholders.model_ids_verified is False
