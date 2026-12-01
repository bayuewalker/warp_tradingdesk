# ADR-006: Provider routing — NVIDIA primary, OpenRouter fallback; ids pending verification

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01

## Context
Blueprint §5 and §17 name NVIDIA as primary and OpenRouter as fallback. They state: "Model IDs, NVIDIA endpoint and
market-data vendor are deployment decisions to verify during M0/M2. Do not guess model names."

## Decision
- `warp.providers` exposes one provider interface with two adapters. NVIDIA is primary and OpenRouter is the fallback.
  Each call has a bounded timeout, a bounded retry with backoff and jitter, and a circuit breaker. Usage, latency, the
  error, and the fallback reason are captured per call (§5).
- `NVIDIA_MODEL_DEFAULT`, `OPENROUTER_MODEL_DEFAULT`, and `NVIDIA_BASE_URL` stay `<APPROVED_MODEL_ID>` and
  `<DOCUMENTED_ENDPOINT>` placeholders until a documented smoke test passes with boss-provided keys. Code never
  hard-codes a model id.
- Tests use fakes only. No test makes a real LLM call.

## Consequences
- M3 PR-014/015 cannot be completed until boss provides keys and approves model ids.
- The keys seen earlier in chat are treated as compromised and must be rotated before use.
