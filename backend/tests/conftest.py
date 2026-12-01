from __future__ import annotations

from collections.abc import Iterator

import pytest

from warp.core.safety import EXECUTION_FLAGS
from warp.core.settings import get_settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate tests from the host environment: no execution flags, no secrets, no frontend."""
    for name in (*EXECUTION_FLAGS, "DATABASE_URL", "FRONTEND_DIST_DIR", "APP_ENV", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
