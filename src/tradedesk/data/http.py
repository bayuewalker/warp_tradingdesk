from __future__ import annotations

from typing import Protocol

import httpx


class HttpGet(Protocol):
    def get(self, url: str, params: dict[str, str], timeout: float) -> tuple[int, dict[str, object]]: ...


class _HttpxGet:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def get(self, url: str, params: dict[str, str], timeout: float) -> tuple[int, dict[str, object]]:
        response = self.client.get(url, params=params, timeout=timeout)
        body = response.json()
        return response.status_code, body if isinstance(body, dict) else {}
