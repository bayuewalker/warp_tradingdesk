"""Release-gate guard (§13, ADR-003, ADR-005): no broker/exchange/Redis client is reachable from W.A.R.P code."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "backend" / "warp"
FORBIDDEN = {
    "MetaTrader5": "MT5 broker client",
    "mt5": "MT5 broker client",
    "ccxt": "exchange client",
    "py3cw": "3Commas client",
    "threecommas": "3Commas client",
    "redis": "Redis (ADR-003)",
    "arq": "Arq/Redis (ADR-003)",
    "aioredis": "Redis (ADR-003)",
    "deriv_api": "Deriv SDK with trading calls (ADR-008)",
}


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in {
            "import_module",
            "__import__",
        }:
            for arg in node.args[:1]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    roots.add(arg.value.split(".")[0])
    return roots


SOURCES = sorted(PACKAGE.rglob("*.py"))


def test_package_has_sources() -> None:
    assert len(SOURCES) > 10


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_forbidden_imports(path: Path) -> None:
    bad = {root: why for root, why in FORBIDDEN.items() if root in _imported_roots(path)}
    assert not bad, f"{path.relative_to(ROOT)} imports forbidden modules: {bad}"


def test_no_forbidden_dependencies() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    deps = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        deps.extend(extra)
    lowered = [d.lower() for d in deps]
    for name in FORBIDDEN:
        assert not any(d.startswith(name.lower()) for d in lowered), f"forbidden dependency {name}"


def test_no_execution_package() -> None:
    names = {p.name for p in PACKAGE.iterdir() if p.is_dir()}
    assert not names & {"execution", "broker", "brokers", "exchange", "orders", "paper"}


def test_detector_catches_forbidden_import(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text("import redis\nfrom ccxt import binance\nimport importlib\nimportlib.import_module('py3cw')\n")
    assert {"redis", "ccxt", "py3cw"} <= _imported_roots(sample)
