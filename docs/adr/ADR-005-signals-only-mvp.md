# ADR-005: Signals-only MVP boundary; paper engine deferred to phase 2

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01 · Deviation from: Blueprint §1/§8 MVP paper mode, §17 `PAPER_TRADING_ENABLED=true`

## Context
Blueprint v1.0 makes paper trading (§8: orders, fills, positions, ledger) part of the MVP. Boss rescoped the MVP to
**real-time signals to Telegram only**. The flow is TradingView screener, then AI analysis, then risk/strategy
validation, then a ranked signal (entry zone/SL/TP) to Telegram and the dashboard.

## Decision
- **No execution path of any kind** in the MVP, live or paper. There are no broker or exchange clients and no broker
  credentials in any layer.
- Enforcement happens at three layers:
  1. **Config:** `LIVE_EXECUTION_ENABLED`, `MT5_EXECUTION_ENABLED`, `THREECOMMAS_EXECUTION_ENABLED`, and
     `PAPER_TRADING_ENABLED` must be `false`. `warp.core.safety` refuses process startup otherwise.
  2. **Code:** no executor, order, or fill module exists. A test fails if any module imports `MetaTrader5`, `ccxt`,
     `py3cw`, `redis`, or `arq`.
  3. **API/UI:** no route accepts orders. The dashboard permanently shows **SIGNALS ONLY · NO EXECUTION**.
- The signal lifecycle (§6) is implemented up to `PUBLISHED`, plus the terminal states `REJECTED`, `EXPIRED`, and
  `INVALIDATED` (`PUBLISHED → INVALIDATED` and `PUBLISHED → EXPIRED` cover a published signal going stale or invalid).
- `ACTIVE` ("paper position open") and `CLOSED` ("paper position completed") are **deferred to phase 2**. They are not
  in the MVP state machine, and transitions into them are rejected.
- `WARP_LIVE_EXECUTION_ACK` and `TRADING_MODE` are not W.A.R.P settings and are never set.

## Consequences
- §15 DoD items about paper fills, ledger, and positions are out of MVP scope. The §13 release gate "no reachable live
  execution path" is extended to "no reachable execution path".
- Phase 2 (paper engine) needs its own ADR. It must add `ACTIVE`/`CLOSED`, flip `PAPER_TRADING_ENABLED`, and relax the
  safety rule only for paper.
