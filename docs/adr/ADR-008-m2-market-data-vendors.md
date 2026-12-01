# ADR-008: M2 market-data vendors — TradingView scanner, Deriv public WS (XAU/FX), Binance public (crypto)

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01 · Resolves the §17 XAU/FX vendor question left open by ADR-002

## Context
M2 (PR-009 … PR-012) needs a screener and validated candles for every symbol class. ADR-002 approved the TradingView
public scanner and Binance public klines but left the XAU/FX candle vendor open, so XAU/FX signals could not be priced.

## Decision
| Use | Vendor | Access |
| --- | --- | --- |
| Screening / candidate discovery | TradingView public scanner (`scanner.tradingview.com`) | No login; ADR-002 mitigations apply |
| XAU and FX candles | Deriv public WebSocket `wss://api.derivws.com/trading/v1/options/ws/public` | **No auth**; `ticks_history` with `style=candles`, symbols `frxXAUUSD` and `frx*` FX pairs, granularity 60 … 86400 s |
| Crypto candles | Binance public market data (klines) | No key |

### Deriv is MARKET DATA ONLY (hard rule)
- W.A.R.P never calls `buy`, `sell`, `proposal`, `proposal_open_contract`, `authorize`, OTP, cashier, balance,
  portfolio/statement, account, transfer, MT5 or any other trading/account endpoint. The available `DERIV_API_TOKEN`
  sees a **REAL** account, so a single mistaken call could move real money.
- `DERIV_API_TOKEN` and `DERIV_APP_ID` exist as optional settings (Fly secrets) but are **unused**. Nothing reads them;
  the public endpoint needs neither. Using them requires a new ADR.
- Enforcement (PR-008, `warp.market.deriv`):
  - The connection URL is pinned to the public endpoint (`validate_url`).
  - Every request must pass `validate_request`: an allowlist (`ticks_history`, `active_symbols`, `forget`,
    `forget_all`, `ping`, `time`) plus an explicit deny list. `ticks_history` is further limited to `style=candles`,
    `frx[A-Z]{6}` symbols, granularity in {60, 120, 180, 300, 600, 900, 1800, 3600, 7200, 14400, 28800, 86400} and
    count 1 … 5000.
  - Release-gate tests (`test_deriv_guard.py`): every forbidden type is refused (also when smuggled next to an allowed
    one); no module other than the guard names the Deriv host; no `warp.market` module builds a dict with a forbidden
    key; nothing reads the Deriv settings; the `deriv_api` SDK (which carries trading calls) is a banned import and a
    forbidden dependency.
- Deriv candles are subject to the same §4 provenance and freshness validation as any other candle source.

## Consequences
- XAU/FX signals can be priced from validated candles once PR-010 lands; the "no XAU/FX vendor" limitation is closed.
- Deriv prices are a broker's quotes, not a consolidated feed; spreads and weekend gaps differ from other venues.
  Candle provenance records the vendor so analytics can tell sources apart.
- If the public endpoint changes or rate-limits, XAU/FX signals stop publishing (fail closed) and monitoring alerts.
