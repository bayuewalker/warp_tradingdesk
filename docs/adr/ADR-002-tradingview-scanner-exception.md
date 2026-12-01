# ADR-002: TradingView public scanner exception + Binance public crypto fallback

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01

## Context
Blueprint §4 asks W.A.R.P to "avoid undocumented internal APIs and scraping" and to treat TradingView alerts as one input
source. Boss chose the TradingView public screener (`scanner.tradingview.com`) as the MVP screener. The XAU/FX candle
vendor is still undecided (§17).

## Decision
- The TradingView public scanner is an **approved exception** to the §1/§4 non-goal. It is used only for **candidate
  discovery and screening context**.
- **Binance public klines** (no key) are the fallback candle source for crypto.
- TradingView alert webhooks (§4) remain a supported input, authenticated with `TRADINGVIEW_WEBHOOK_SECRET`.
- Mitigations, all required when the adapter lands (M2):
  - A bounded request timeout and a bounded retry with backoff and jitter.
  - Strict schema validation of every scanner response. Unknown shapes are rejected, never coerced.
  - On failure or invalid data, fall back to the configured base universe and never block the pipeline.
  - A freshness/last-seen alert when the scanner or the alerts stop (§4 heartbeat).
  - Scanner values are **never** used as a price for entry, SL, TP, R:R, or any fill. Those come from validated candle
    records with provenance (§4).
  - Rate-limit politely. Hold no login, cookie, or session.

## Consequences
- The endpoint can change or disappear without notice. The fallback keeps the system up, and monitoring reports it.
- The XAU/FX candle vendor remains an open boss decision. Until then, XAU/FX signals cannot be priced from validated
  candles and will not publish.
