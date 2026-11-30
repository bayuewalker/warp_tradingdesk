# ADR 004: XAU/USD gets a reserved analysis slot

## Status

Accepted

## Decision

The screener always includes gold, forex, and crypto. XAU/USD is processed first. If its prefilter score is at least 60, one of the top-N agent slots is reserved for it. Equal confidence ranks gold ahead of other symbols.

## Why

Gold is the market this desk is built around. A pure score sort can crowd it out with correlated FX or a noisy crypto bar. Forcing a signal when the score is weak would fake that priority.

## Consequences

Risk caps are unchanged for gold. The edge gate still fails a track record in which any one symbol, gold included, is more than 40 percent of net R.
