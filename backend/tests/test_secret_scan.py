from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "secret_scan.py"
spec = importlib.util.spec_from_file_location("secret_scan", SCRIPT)
assert spec is not None
assert spec.loader is not None
secret_scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secret_scan)

# Synthetic shapes only, assembled at runtime so this file never contains a token-shaped literal.
SAMPLES = {
    "nvidia_api_key": "nvapi-" + "A" * 40,
    "openrouter_key": "sk-or-v1-" + "b" * 40,
    "github_token": "ghp_" + "C" * 36,
    "telegram_bot_token": "1234567890:" + "D" * 35,
    "postgres_url_with_password": "postgresql://postgres.ref:"
    + "p" * 12
    + "@aws-0-x.pooler.supabase.com:5432/postgres",
}


@pytest.mark.parametrize(("name", "sample"), SAMPLES.items())
def test_patterns_detect_samples(name: str, sample: str) -> None:
    assert secret_scan.PATTERNS[name].search(sample)


def test_placeholders_are_not_findings() -> None:
    line = "DATABASE_URL=<SUPABASE_POSTGRES_CONNECTION> NVIDIA_API_KEY=<SECRET> TELEGRAM_BOT_TOKEN=<SECRET>"
    assert not any(p.search(line) for p in secret_scan.PATTERNS.values())


def test_repository_is_clean() -> None:
    assert secret_scan.scan(Path(__file__).resolve().parents[2]) == []
