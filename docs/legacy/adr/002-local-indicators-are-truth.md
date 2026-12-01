# ADR 002: Local indicators are the source of truth

## Status

Accepted

## Decision

Bybit public klines feed crypto. Twelve Data feeds XAU/USD and forex. TradingView is used to discover extra symbols and to cross-check RSI, ADX, and EMA. Decisions use indicators computed in this repo from closed candles only.

## Why

TradingView has no supported screener API. The scanner can change or block a client. Aggregator prices also differ from a future MT5 broker, so every signal is a reference price.

## Consequences

A scanner failure skips discovery for that cycle and does not skip the base universe. A divergence above 10 percent relative is a warning, not a reject. The forming candle is never stored.
