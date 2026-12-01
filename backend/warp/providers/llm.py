"""OpenAI-compatible chat clients with NVIDIA-primary -> OpenRouter-fallback routing and budget caps (ADR-006/009).

Fail closed: if both providers fail or are over budget, callers get ProvidersUnavailableError and no signal is made.
Outputs must be a single JSON object; it is validated against a pydantic schema by the caller.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Final, Protocol

import httpx
import psycopg

from warp.contracts.agents import Provider
from warp.core.settings import Settings

log = logging.getLogger("warp.providers")
Conn = psycopg.Connection[Any]

NVIDIA_BASE_URL: Final = "https://integrate.api.nvidia.com/v1"
OPENROUTER_BASE_URL: Final = "https://openrouter.ai/api/v1"
TIMEOUT_S: Final = 45.0
MAX_TOKENS: Final = 700


class ProviderError(RuntimeError):
    """One provider call failed (HTTP, timeout, empty or non-JSON output)."""


class ProvidersUnavailableError(RuntimeError):
    """Every provider failed or is over budget: fail closed (§5)."""


@dataclass(frozen=True)
class Completion:
    provider: Provider
    model: str
    data: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    fallback_used: bool
    fallback_reason: str | None


class ChatClient(Protocol):
    provider: Provider
    model: str

    def complete(self, system: str, user: str) -> tuple[str, int, int]: ...


_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def extract_json(text: str) -> dict[str, Any]:
    """Accept a bare JSON object, optionally fenced. Anything else is a provider error (never coerced)."""
    m = _JSON_OBJECT.search(text or "")
    if not m:
        raise ProviderError("no JSON object in model output")
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError as exc:
        raise ProviderError("model output is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ProviderError("model output is not a JSON object")
    return data


class OpenAICompatClient:
    def __init__(
        self,
        provider: Provider,
        base_url: str,
        api_key: str,
        model: str,
        extra_body: dict[str, Any] | None = None,
        http: httpx.Client | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self._extra = extra_body or {}
        self._http = http or httpx.Client(base_url=base_url, timeout=TIMEOUT_S)
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    def complete(self, system: str, user: str) -> tuple[str, int, int]:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.1,
            "max_tokens": MAX_TOKENS,
            **self._extra,
        }
        try:
            r = self._http.post("/chat/completions", json=body, headers=self._headers)
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.provider} transport error: {type(exc).__name__}") from exc
        if r.status_code != 200:
            raise ProviderError(f"{self.provider} HTTP {r.status_code}")
        try:
            d = r.json()
            text = d["choices"][0]["message"].get("content") or ""
            usage = d.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.provider} malformed response") from exc
        return text, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


def build_clients(settings: Settings) -> list[ChatClient]:
    """Primary first. A provider without key or model id is simply absent (fail closed if none)."""
    out: list[ChatClient] = []
    if settings.NVIDIA_API_KEY and settings.NVIDIA_MODEL_DEFAULT:
        out.append(
            OpenAICompatClient(
                Provider.NVIDIA,
                settings.NVIDIA_BASE_URL or NVIDIA_BASE_URL,
                settings.NVIDIA_API_KEY.get_secret_value(),
                settings.NVIDIA_MODEL_DEFAULT,
                # Nemotron 3.5 is a reasoning model; structured agents need the answer, not the thought trace.
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
        )
    if settings.OPENROUTER_API_KEY and settings.OPENROUTER_MODEL_DEFAULT:
        out.append(
            OpenAICompatClient(
                Provider.OPENROUTER,
                OPENROUTER_BASE_URL,
                settings.OPENROUTER_API_KEY.get_secret_value(),
                settings.OPENROUTER_MODEL_DEFAULT,
            )
        )
    return out


def usage_today(conn: Conn, provider: Provider) -> tuple[int, int]:
    row = conn.execute(
        """select count(*), coalesce(sum(prompt_tokens + completion_tokens), 0) from public.agent_runs
            where provider = %s and created_at >= date_trunc('day', now())""",
        (provider.value,),
    ).fetchone()
    return (int(row[0]), int(row[1])) if row else (0, 0)


class Router:
    def __init__(self, clients: list[ChatClient], settings: Settings, conn: Conn | None = None) -> None:
        self.clients = clients
        self.settings = settings
        self.conn = conn

    def _over_budget(self, provider: Provider) -> str | None:
        if self.conn is None:
            return None
        calls, tokens = usage_today(self.conn, provider)
        if provider is Provider.NVIDIA and calls >= self.settings.LLM_NVIDIA_DAILY_CALLS:
            return "NVIDIA daily call cap reached"
        if provider is Provider.OPENROUTER:
            if calls >= self.settings.LLM_OPENROUTER_DAILY_CALLS:
                return "OpenRouter daily call cap reached"
            if tokens >= self.settings.LLM_OPENROUTER_DAILY_TOKENS:
                return "OpenRouter daily token cap reached"
        return None

    def complete_json(self, system: str, user: str) -> Completion:
        reason: str | None = None
        for idx, client in enumerate(self.clients):
            over = self._over_budget(client.provider)
            if over:
                reason = over
                continue
            for attempt in range(2):  # one retry per provider for transient/invalid output
                t0 = time.monotonic()
                try:
                    text, pt, ct = client.complete(system, user)
                    data = extract_json(text)
                except ProviderError as exc:
                    reason = str(exc)[:200]
                    log.warning("provider call failed", extra={"provider": client.provider, "attempt": attempt})
                    continue
                return Completion(
                    provider=client.provider,
                    model=client.model,
                    data=data,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    latency_ms=round((time.monotonic() - t0) * 1000),
                    fallback_used=idx > 0,
                    fallback_reason=reason if idx > 0 else None,
                )
        raise ProvidersUnavailableError(reason or "no provider configured")
