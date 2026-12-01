"""ADR-008 release gate: Deriv is MARKET DATA ONLY. Trading/account/auth message types can never be built or sent."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path
from typing import Any

import pytest

from warp.core.settings import Settings
from warp.market import deriv
from warp.market.deriv import (
    DERIV_PUBLIC_WS_URL,
    FORBIDDEN_MESSAGE_TYPES,
    DerivForbiddenRequestError,
    candles_request,
    validate_request,
    validate_url,
)

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "backend" / "warp"
GUARD = PACKAGE / "market" / "deriv.py"
MUST_BE_FORBIDDEN = {"buy", "sell", "proposal", "proposal_open_contract", "authorize", "otp", "cashier", "balance"}


def test_core_trading_types_are_on_the_deny_list() -> None:
    assert MUST_BE_FORBIDDEN <= FORBIDDEN_MESSAGE_TYPES
    assert not FORBIDDEN_MESSAGE_TYPES & deriv.ALLOWED_MESSAGE_TYPES


@pytest.mark.parametrize("kind", sorted(FORBIDDEN_MESSAGE_TYPES))
def test_forbidden_message_type_is_refused(kind: str) -> None:
    with pytest.raises(DerivForbiddenRequestError, match="forbidden"):
        validate_request({kind: 1})


@pytest.mark.parametrize("kind", sorted(MUST_BE_FORBIDDEN))
def test_forbidden_type_smuggled_next_to_allowed_type_is_refused(kind: str) -> None:
    with pytest.raises(DerivForbiddenRequestError):
        validate_request({"ticks_history": "frxXAUUSD", "style": "candles", "granularity": 60, kind: 1})


@pytest.mark.parametrize("msg", [{}, {"unknown_call": 1}, {"ping": 1, "time": 1}, {"ticks": "frxXAUUSD"}])
def test_non_allowlisted_or_ambiguous_requests_are_refused(msg: dict[str, Any]) -> None:
    with pytest.raises(DerivForbiddenRequestError):
        validate_request(msg)


@pytest.mark.parametrize("granularity", sorted(deriv.CANDLE_GRANULARITIES))
def test_candles_request_for_xau_and_fx(granularity: int) -> None:
    for symbol in ("frxXAUUSD", "frxEURUSD"):
        msg = candles_request(symbol, granularity, count=100)
        assert msg == {
            "ticks_history": symbol,
            "style": "candles",
            "granularity": granularity,
            "count": 100,
            "end": "latest",
        }


@pytest.mark.parametrize(
    "msg",
    [
        {"ticks_history": "R_100", "style": "candles", "granularity": 60},
        {"ticks_history": "frxXAUUSD", "style": "ticks", "granularity": 60},
        {"ticks_history": "frxXAUUSD", "style": "candles", "granularity": 30},
        {"ticks_history": "frxXAUUSD", "style": "candles", "granularity": 172800},
        {"ticks_history": "frxXAUUSD", "style": "candles", "granularity": 60, "count": 0},
        {"ticks_history": "frxXAUUSD", "style": "candles", "granularity": 60, "count": 10_000},
    ],
)
def test_candles_constraints(msg: dict[str, Any]) -> None:
    with pytest.raises(DerivForbiddenRequestError):
        validate_request(msg)


@pytest.mark.parametrize("msg", [{"ping": 1}, {"time": 1}, {"active_symbols": "brief"}, {"forget_all": "candles"}])
def test_read_only_utility_calls_allowed(msg: dict[str, Any]) -> None:
    assert validate_request(msg) == msg


def test_url_is_pinned_to_public_endpoint() -> None:
    assert validate_url(DERIV_PUBLIC_WS_URL) == DERIV_PUBLIC_WS_URL
    assert DERIV_PUBLIC_WS_URL.endswith("/ws/public")
    for url in ("wss://api.derivws.com/trading/v1/options/ws", "wss://ws.derivws.com/websockets/v3?app_id=1"):
        with pytest.raises(DerivForbiddenRequestError):
            validate_url(url)


def test_deriv_settings_are_optional_and_unused() -> None:
    s = Settings()
    assert s.DERIV_API_TOKEN is None
    assert s.DERIV_APP_ID is None
    for path in PACKAGE.rglob("*.py"):
        used = {
            n.attr
            for n in ast.walk(ast.parse(path.read_text()))
            if isinstance(n, ast.Attribute) and n.attr in {"DERIV_API_TOKEN", "DERIV_APP_ID"}
        }
        assert not used, f"{path.relative_to(ROOT)} reads {used} (ADR-008: optional and unused)"


def test_only_the_guard_module_knows_the_deriv_endpoint() -> None:
    offenders = [
        str(p.relative_to(ROOT)) for p in PACKAGE.rglob("*.py") if p != GUARD and "derivws.com" in p.read_text()
    ]
    assert not offenders, f"Deriv endpoint referenced outside the guard: {offenders}"


def _dict_keys(path: Path) -> set[str]:
    keys: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Dict):
            keys.update(k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str))
    return keys


def test_no_market_module_builds_a_forbidden_message() -> None:
    for path in (PACKAGE / "market").rglob("*.py"):
        bad = _dict_keys(path) & FORBIDDEN_MESSAGE_TYPES
        assert not bad, f"{path.relative_to(ROOT)} builds forbidden Deriv messages: {bad}"


def test_no_deriv_sdk_dependency() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    deps = [d.lower() for d in project.get("dependencies", [])]
    assert not any("deriv" in d for d in deps)
