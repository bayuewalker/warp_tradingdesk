from __future__ import annotations

import json
from typing import Any

import httpx

TRADER_SYSTEM = (
    'Reply with JSON only: {"action":"LONG|SHORT|NO_TRADE","entry_type":"LIMIT|MARKET",'
    '"entry_price":0,"stop_loss":0,"take_profit":[0,0],"rationale":""}'
)
TRADER_USER = "symbol: XAU/USD\ntimeframe: 1H\nbias: LONG\nclose: 4376\natr: 8\nUse only these figures."


def catalog_has_model(body: dict[str, Any], model: str) -> bool:
    rows = body.get("data")
    if not isinstance(rows, list):
        return False
    return any(isinstance(row, dict) and row.get("id") == model for row in rows)


def completion_reason(content: str) -> str | None:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return "json_invalid"
    if not isinstance(parsed, dict):
        return "json_invalid"
    if parsed.get("action") not in {"LONG", "SHORT", "NO_TRADE"}:
        return "trader_schema"
    targets = parsed.get("take_profit")
    if not isinstance(targets, list) or not targets:
        return "trader_schema"
    return None


def probe_provider(base_url: str, key: str, model: str, provider: str) -> dict[str, Any]:
    """One catalog lookup and one JSON-mode trader call. The key is never copied into the result."""
    if model == "latest":
        return _result(provider, model, False, "unpinned", 0, 0, 0)
    if not key:
        return _result(provider, model, False, "no_key", 0, 0, 0)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    root = base_url.rstrip("/")
    try:
        catalog = httpx.get(f"{root}/models", headers=headers, timeout=30)
    except httpx.HTTPError:
        return _result(provider, model, False, "catalog_unavailable", 0, 0, 0)
    if catalog.status_code != 200:
        return _result(provider, model, False, f"http_{catalog.status_code}", 0, 0, catalog.status_code)
    try:
        catalog_body = catalog.json()
    except json.JSONDecodeError:
        return _result(provider, model, False, "catalog_invalid", 0, 0, catalog.status_code)
    if not isinstance(catalog_body, dict) or not catalog_has_model(catalog_body, model):
        return _result(provider, model, False, "model_missing", 0, 0, catalog.status_code)
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 180,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": TRADER_SYSTEM},
            {"role": "user", "content": TRADER_USER},
        ],
    }
    try:
        reply = httpx.post(f"{root}/chat/completions", headers=headers, json=payload, timeout=60)
    except httpx.HTTPError:
        return _result(provider, model, False, "completion_unavailable", 0, 0, 0)
    if reply.status_code != 200:
        return _result(provider, model, False, f"http_{reply.status_code}", 0, 0, reply.status_code)
    try:
        body = reply.json()
    except json.JSONDecodeError:
        return _result(provider, model, False, "json_invalid", 0, 0, reply.status_code)
    if not isinstance(body, dict):
        return _result(provider, model, False, "json_invalid", 0, 0, reply.status_code)
    content = _message(body)
    reason = completion_reason(content)
    prompt, completion = _usage(body)
    return _result(provider, model, reason is None, reason or "json_mode", prompt, completion, reply.status_code)


def _message(body: dict[str, Any]) -> str:
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    message = choices[0].get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content", "")
    return content if isinstance(content, str) else ""


def _usage(body: dict[str, Any]) -> tuple[int, int]:
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return 0, 0
    prompt = usage.get("prompt_tokens", 0)
    completion = usage.get("completion_tokens", 0)
    return (
        int(prompt) if isinstance(prompt, int) else 0,
        int(completion) if isinstance(completion, int) else 0,
    )


def _result(
    provider: str,
    model: str,
    ok: bool,
    reason: str,
    prompt_tokens: int,
    completion_tokens: int,
    http_status: int,
) -> dict[str, Any]:
    return {
        "provider": provider,
        "model": model,
        "ok": ok,
        "reason": reason,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "http_status": http_status,
    }
