# ADR 001: The MVP ends when Telegram has the signal

## Status

Accepted

## Decision

The running cycle may screen, analyse, validate, publish, and track a paper outcome. It may not place an order, including a paper order at a broker.

## Why

Signal quality, model cost, and delivery are the risks that have to be proven first. A dashboard and a broker adapter can read the same signal row later. Giving the model a trading key would make a bad parse a live position.

## Consequences

`NullExecutor` is the only executor the cycle calls. Pause stops publication and still records the signal as `HELD`.
