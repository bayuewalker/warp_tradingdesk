# ADR-009 — M2 signal pipeline: verified model ids, LLM budgets, risk policy

Status: Accepted · 2026-12-01 (WIB) · Supersedes the "ids pending" part of ADR-006

## Context
Blueprint §14 M2/M3/M4 asks for screening → agent analysis → backend risk → published signal → Telegram.
ADR-006 left the NVIDIA/OpenRouter model ids unverified. The boss asked for a live pipeline with real data only.

## Decision
**Models (probed live from the Fly `sin` api machine, 2026-12-01).**
- Primary: NVIDIA NIM `https://integrate.api.nvidia.com/v1`, model `nvidia/nemotron-3.5-lightning-30b-a3b`,
  sent with `chat_template_kwargs: {"enable_thinking": false}` (with thinking on, a 700-token cap returned empty
  content). ~2–3 s per call; returned schema-valid JSON in every probe. Many other catalog ids answered 410 Gone.
- Fallback: OpenRouter `deepseek/deepseek-chat-v3.1` (paid key, key limit 50; `:free` slugs 404 for this key).
- Ids live in `fly.toml [env]` (`NVIDIA_MODEL_DEFAULT`, `OPENROUTER_MODEL_DEFAULT`); keys stay Fly secrets.

**Budgets (enforced from `agent_runs`, fail closed when exhausted).**
NVIDIA ≤ 600 calls/day; OpenRouter ≤ 50 calls/day and ≤ 150k tokens/day; ≤ 8 analyses/hour.
3 LLM calls per candidate (VANTAGE, ATLAS, AEGIS); ORACLE, QUANT, SENTINEL, COMMANDER are deterministic.

**Model output is never a price.** LLM agents return `{recommendation, confidence, summary, risk_flags,
assumptions}` validated by Pydantic; invalid output = provider failure → fallback → fail closed (signal EXPIRED).
QUANT (backend) computes entry zone, stop (swing-12 low/high ∓ 0.25 ATR, at least 1 ATR), target (72-bar swing or
3-ATR projection) and R:R.

**Risk policy `risk-policy-2026.12-v1`.** R:R ≥ 2.00; stop 0.5–3.0 ATR; target ≤ 12 ATR; spread ≤ 0.25 ATR;
data age ≤ 2 h; session open; ≤ 3 active, ≤ 6 published/day, ≤ 2 same-direction correlated; 6-bar symbol cooldown;
AEGIS must agree with the candidate side and with VANTAGE or ATLAS; mean confidence ≥ 60; kill switch blocks.

**Universe.** XAUUSD, EURUSD, GBPUSD, USDJPY (Deriv public WS candles, market data only — ADR-008 guard), BTCUSDT,
ETHUSDT, SOLUSDT (Binance public klines). TradingView public scanner supplies the screen ratings (ADR-002);
timeframe H1; screen every 15 min, market refresh every minute.

**Delivery.** PUBLISHED signals write an outbox row (idempotency `sig:{id}:telegram:publish`) to the chats in
`TELEGRAM_ALLOWED_CHAT_IDS`; ≥ 5 s between sends, ≤ 12/hour; kill switch defers; non-PUBLISHED rows go DEAD.

## Consequences
- `PIPELINE_ENABLED` / `TELEGRAM_DELIVERY_ENABLED` are pipeline switches, not execution flags; all execution flags stay
  false and the process still refuses to start otherwise.
- No news feed yet: ORACLE reports "no calendar" and `NEWS_BLACKOUT` never triggers (debt).
- Deriv candles carry no spread; FX/XAU spread check uses 0 until a quote feed exists (debt).
