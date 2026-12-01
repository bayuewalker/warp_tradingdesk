# ADR 006: Executor adapters refuse orders in this build

## Status

Accepted

## Decision

`ExecutorAdapter` is the only way a signal could become an order. `NullExecutor` records that nothing was sent. `Mt5Gateway` and `ThreeCommasAdapter` implement the same method and always return `disabled`. They open no socket and read no broker secret.

## Why

The signal schema and the kill switch need a real seam so Phase 3 does not rewrite the cycle. Shipping a half-wired broker client would violate the MVP boundary the moment a key appeared in the environment.

## Consequences

Phase 3 is a Windows VPS gateway that pulls a signal a human has approved, then re-prices it on the broker quote. Phase 4 picks either a 3Commas Signal Bot or a Smart Trade, not a DCA bot and not a grid. Neither ships in this build.
