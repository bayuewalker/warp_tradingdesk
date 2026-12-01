# PROJECT_STATE — W.A.R.P Trading Desk

Last updated: 2026-12-01 (WIB) · Source of truth: Blueprint v1.0 (ADR-001) · MVP: signals only (ADR-005)

## Phase
**M1 Infrastructure** (PR-005 … PR-008). M0 complete (PR-001…004 merged; deployed to Fly `warp-tradingdesk` v1).
Legacy frozen at tag `legacy-v0` → `9fd79a1`.

## PR status (Blueprint §14)

| PR | Milestone | Title | Status |
| --- | --- | --- | --- |
| PR-001 | M0 | Repo audit / docs / ADRs | Merged (#11, ea237cd) |
| PR-002 | M0 | Monorepo scaffold | Merged (#12, 1727574) |
| PR-003 | M0 | CI / lint / type / test | Merged (#13, ff74e65) |
| PR-004 | M0 | Canonical contracts + lifecycle | Merged (#14, beb5e6d) |
| PR-005 | M1 | DB migrations / RLS | Merged (#15, 9ffb16b); applied to Supabase |
| PR-006 | M1 | Postgres job queue (ADR-003, replaces Redis queue) | Merged (#16, fecb6e3); applied to Supabase |
| PR-007 | M1 | API / auth / health | Merged (#17, cc7cc88); Fly release v7 |
| PR-008 | M1 | Fly process groups (api + worker + scheduler) | In review |
| PR-009 | M2 | Symbol registry | Not started |
| PR-010 | M2 | Market data adapter (vendors decided, ADR-008) | Not started |
| PR-011 | M2 | TradingView webhook + public scanner (ADR-002) | Not started |
| PR-012 | M2 | Screening rules | Not started |
| PR-013 | M3 | Provider abstraction | Not started |
| PR-014 | M3 | NVIDIA adapter (ids pending, ADR-006) | Not started |
| PR-015 | M3 | OpenRouter fallback | Not started |
| PR-016 | M3 | Agents | Not started |
| PR-017 | M3 | Durable graph | Not started |
| PR-018 | M4 | Risk engine | Not started |
| PR-019 | M4 | Signal lifecycle (persistence) | Not started |
| PR-020 | M4 | Paper order / fills | **Deferred to phase 2** (ADR-005) |
| PR-021 | M4 | Ledger / analytics | **Deferred to phase 2** (signal analytics only in MVP) |
| PR-022 | M5 | Dashboard shell | Not started |
| PR-023 | M5 | Screener / agent room | Not started |
| PR-024 | M5 | Paper desk | **Re-scoped**: signal desk, no paper (ADR-005) |
| PR-025 | M5 | Telegram / outbox | Not started |
| PR-026 | M5 | Monitoring | Not started |
| PR-027 | M6 | Security hardening | Not started |
| PR-028 | M6 | Failure injection | Not started |
| PR-029 | M6 | Soak (72 h) | Not started |
| PR-030 | M6 | Production runbook | Not started |

## Decisions (ADRs)
- ADR-001 Blueprint v1.0 is the source of truth; legacy frozen at `legacy-v0`.
- ADR-002 TradingView public scanner exception + Binance public crypto fallback.
- ADR-003 Postgres job queue + advisory-lock scheduler; no Redis.
- ADR-004 Reference repos are patterns only.
- ADR-005 Signals-only MVP; no execution (live or paper); paper engine deferred to phase 2.
- ADR-006 NVIDIA primary → OpenRouter fallback; model ids pending verification.
- ADR-007 Plain-SQL migrations + psycopg 3; RLS on every table; lifecycle enforced by DB triggers.
- ADR-008 M2 vendors: TradingView scanner, Deriv public WS for XAU/FX candles (market data only, guarded), Binance public for crypto.

## Known limitations
- GitHub Actions is billing-locked. All gates run locally, and results are pasted into PR bodies.
- Deriv `DERIV_API_TOKEN`/`DERIV_APP_ID` are set on Fly but unused by design (ADR-008); the token sees a REAL account.
- No verified model ids or NVIDIA endpoint (ADR-006).
- Supabase `WARP_TDesk` (ap-south-1) vs Fly `sin`: cross-region DB latency.
- Admin auth is a single shared bearer token with an in-process failure limiter (one api machine).
- Fly machine checks on worker/scheduler report a stale loop (503) but do not restart the machine by themselves.

## Open questions for boss
1. Approved model ids for NVIDIA and OpenRouter, plus fresh (rotated) keys.
2. Minimum R:R for the Risk Engine: blueprint 1:2 vs legacy 1.5R.
3. What to do with legacy PRs #9 and #10 (superseded; left open).
