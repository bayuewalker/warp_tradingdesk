# ADR 005: The runtime agent graph lives in this repo

## Status

Accepted

## Decision

Warp runs its own role graph shaped after TradingAgents. It does not import that package.

## Why

TradingAgents 0.2.1 is an equity research graph. The trader returns prose ending in `FINAL TRANSACTION PROPOSAL`, and the data tools call yfinance or Alpha Vantage. Pinning it as a runtime dependency would either leak those tools into forex and crypto or require a fork patch before this repo can boot.

The locked roles are Commander, Vantage, Atlas, Oracle, Quant, Sentinel, and Aegis. Commander schedules the others and does not invent prices. Sentinel cannot change risk policy. Aegis cannot override the deterministic validator.

## Consequences

Structured output is validated here. Tools read the candle cache and honour `as_of`. A later patch to the TradingAgents fork can replace the inner graph if it grows the same cache tools and the same JSON contract. Until that patch exists, this repo is the source of the run.
