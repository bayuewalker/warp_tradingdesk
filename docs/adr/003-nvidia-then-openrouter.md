# ADR 003: NVIDIA primary, OpenRouter fallback

## Status

Accepted

## Decision

One router serves every agent call. NVIDIA is tried first. OpenRouter is the fallback. The upstream TradingAgents provider switch is not on this path.

## Why

Both APIs speak the OpenAI chat format, so one client covers both. The free NVIDIA tier is rate limited. A second provider keeps a cycle from dying on HTTP 429.

## Consequences

Client limit is 35 requests per minute for NVIDIA. Three consecutive failures open a five-minute circuit. Any fallback call tags the signal `model_path=fallback` and costs 3 confidence points. Model ids stay pinned. The ids in config are not yet confirmed against a live `/v1/models` list; that spike is still required before soak. NVIDIA's free tier is for the soak only. A paid path has to be chosen before any real-money phase.
