from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from tradedesk.core.clock import Clock, SystemClock
from tradedesk.llm.accounting import Accounting, CallRecord
from tradedesk.llm.limiter import CircuitBreaker, WindowLimiter


class ProviderError(RuntimeError):
    pass


@dataclass
class HttpReply:
    status: int
    body: dict[str, object] | None
    text: str


class Transport(Protocol):
    def post(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> HttpReply: ...


class HttpxTransport:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client()

    def post(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> HttpReply:
        try:
            response = self._client.post(url, headers=headers, json=payload, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise TimeoutError(str(exc)) from exc
        body: dict[str, object] | None
        try:
            parsed = response.json()
            body = parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            body = None
        return HttpReply(response.status_code, body, response.text)


@dataclass
class Completion:
    content: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    fallback: bool
    records: list[CallRecord]


class LLMRouter:
    """NVIDIA first. OpenRouter if the primary fails the failover rules."""

    def __init__(
        self,
        config: dict[str, Any],
        nvidia_key: str,
        openrouter_key: str,
        transport: Transport,
        clock: Clock | None = None,
        accounting: Accounting | None = None,
        spent_tokens: int = 0,
    ) -> None:
        self.config = config
        self.keys = {"nvidia": nvidia_key, "openrouter": openrouter_key}
        self.transport = transport
        self.clock = clock or SystemClock()
        self.accounting = accounting or Accounting()
        primary = _provider(config, "primary")
        fallback = _provider(config, "fallback")
        self.limiters = {
            primary["name"]: WindowLimiter(int(primary["rpm"])),
            fallback["name"]: WindowLimiter(int(fallback["rpm"])),
        }
        self.breakers = {
            primary["name"]: CircuitBreaker(
                int(config.get("circuit_failures", 3)),
                int(config.get("circuit_open_seconds", 300)),
            ),
            fallback["name"]: CircuitBreaker(
                int(config.get("circuit_failures", 3)),
                int(config.get("circuit_open_seconds", 300)),
            ),
        }
        self._daily_tokens = spent_tokens
        self.spent_at_start = spent_tokens

    @property
    def spent(self) -> int:
        return self._daily_tokens

    def complete(self, role: str, system: str, user: str, json_mode: bool) -> Completion:
        now = self.clock.now()
        budget = int(self.config.get("daily_token_budget", 2_000_000))
        if self._daily_tokens >= budget:
            raise ProviderError("daily token budget reached")
        errors: list[str] = []
        records: list[CallRecord] = []
        for index, provider in enumerate((_provider(self.config, "primary"), _provider(self.config, "fallback"))):
            name = provider["name"]
            if not self.breakers[name].allow(now):
                errors.append(f"{name}:circuit_open")
                continue
            if not self.keys.get(name):
                errors.append(f"{name}:no_key")
                continue
            if not self.limiters[name].allow(now):
                errors.append(f"{name}:rate_limit")
                continue
            try:
                reply, record = self._call(provider, role, system, user, json_mode, fallback=index > 0)
            except (TimeoutError, ProviderError) as exc:
                self.breakers[name].failure(now)
                errors.append(f"{name}:{exc}")
                continue
            records.append(record)
            self.accounting.add(record)
            self._daily_tokens += record.tokens_in + record.tokens_out
            if record.http_status == 200 and reply:
                self.breakers[name].success()
                return Completion(
                    content=reply,
                    provider=name,
                    model=record.model_id,
                    tokens_in=record.tokens_in,
                    tokens_out=record.tokens_out,
                    latency_ms=record.latency_ms,
                    fallback=index > 0,
                    records=records,
                )
            self.breakers[name].failure(self.clock.now())
            errors.append(f"{name}:http_{record.http_status}")
        raise ProviderError("; ".join(errors) or "no provider")

    def _call(
        self,
        provider: dict[str, str],
        role: str,
        system: str,
        user: str,
        json_mode: bool,
        fallback: bool,
    ) -> tuple[str, CallRecord]:
        model = _model(self.config, role, provider["name"])
        payload: dict[str, object] = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        started = self.clock.now()
        timeout = float(self.config.get("call_timeout_seconds", 60))
        retries = int(self.config.get("max_retries", 2))
        last_status = 0
        for attempt in range(retries + 1):
            try:
                reply = self.transport.post(
                    provider["base_url"].rstrip("/") + "/chat/completions",
                    {"Authorization": f"Bearer {self.keys[provider['name']]}"},
                    payload,
                    timeout,
                )
            except TimeoutError:
                last_status = 0
                if attempt >= retries:
                    raise
                continue
            last_status = reply.status
            if reply.status == 200 and reply.body is not None:
                content = _content(reply.body)
                if json_mode and not _json_object(content):
                    if attempt == 0:
                        continue
                    break
                elapsed = int((self.clock.now() - started).total_seconds() * 1000)
                tokens_in, tokens_out = _usage(reply.body)
                record = CallRecord(
                    role, provider["name"], model, tokens_in, tokens_out, elapsed, fallback, 200
                )
                return content, record
            if reply.status not in {429, 500, 502, 503, 504}:
                break
        elapsed = int((self.clock.now() - started).total_seconds() * 1000)
        record = CallRecord(role, provider["name"], model, 0, 0, elapsed, fallback, last_status)
        return "", record


def _provider(config: dict[str, Any], slot: str) -> dict[str, str]:
    raw = config[slot]
    if not isinstance(raw, dict):
        raise ValueError(f"llm.{slot} must be a mapping")
    return {
        "name": str(raw["provider"]),
        "base_url": str(raw["base_url"]),
        "rpm": str(raw["rpm"]),
    }


def _model(config: dict[str, Any], role: str, provider: str) -> str:
    models = config.get("models", {})
    if not isinstance(models, dict):
        raise ValueError("llm.models must be a mapping")
    named = {
        "commander": "analyst",
        "vantage": "analyst",
        "atlas": "analyst",
        "oracle": "analyst",
        "quant": "risk",
        "sentinel": "risk",
        "aegis": "portfolio",
    }
    family = named.get(role, "analyst" if role in {"technical", "news", "research"} else role)
    if family in {"bull", "bear"}:
        family = "debater"
    if family in {"aggressive", "neutral", "conservative"}:
        family = "risk"
    if family == "portfolio":
        family = "portfolio"
    if family == "trader":
        family = "trader"
    chosen = models.get(family, models.get("analyst"))
    if not isinstance(chosen, dict) or provider not in chosen:
        raise ValueError(f"no pinned model for {role}/{provider}")
    model = str(chosen[provider])
    if model == "latest":
        raise ValueError("model ids must be pinned")
    return model


def _content(body: dict[str, object]) -> str:
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content", "")
    return content if isinstance(content, str) else ""


def _usage(body: dict[str, object]) -> tuple[int, int]:
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return 0, 0
    prompt = usage.get("prompt_tokens", 0)
    completion = usage.get("completion_tokens", 0)
    return int(prompt) if isinstance(prompt, int) else 0, int(completion) if isinstance(completion, int) else 0


def _json_object(content: str) -> bool:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return False
    return isinstance(parsed, dict)
