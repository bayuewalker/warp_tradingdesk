# PROJECT_STATE — W.A.R.P Trading Desk

Last updated: 2026-12-01 (WIB) · Source of truth: Blueprint v1.0 (ADR-001) · MVP: signals only (ADR-005)

## Phase
**M6 started**: PR-027 security hardening in review as #23 (Postgres auth limiter, token rotation, audit redaction, hardened headers; rollback bug fixed and pinned by regression tests). Next: PR-028 failure injection, PR-029 soak, PR-030 runbook after #23 merges and 0006 is applied to Supabase. M5 Dashboard live (PR-022…026 merged #20/#21, Fly v12, realtime SSE). M2–M4 signal pipeline live (PR-009…019 + PR-025, #19, Fly v10, ADR-009). M1 complete (PR-005…008, Fly v9). M0 complete (PR-001…004 merged; deployed to Fly `warp-tradingdesk` v1).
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
| PR-008 | M1 | Fly process groups (api + worker + scheduler) | Merged (#18, f7329f6); Fly release v9 |
| PR-009 | M2 | Symbol registry | Merged (#19, 67633fd); Fly v10 |
| PR-010 | M2 | Market data adapter (vendors decided, ADR-008) | Merged (#19, 67633fd); Fly v10 |
| PR-011 | M2 | TradingView webhook + public scanner (ADR-002) | Merged (#19, 67633fd); Fly v10 |
| PR-012 | M2 | Screening rules | Merged (#19, 67633fd); Fly v10 |
| PR-013 | M3 | Provider abstraction | Merged (#19, 67633fd); Fly v10 |
| PR-014 | M3 | NVIDIA adapter (ids pending, ADR-006) | Merged (#19, 67633fd); Fly v10 |
| PR-015 | M3 | OpenRouter fallback | Merged (#19, 67633fd); Fly v10 |
| PR-016 | M3 | Agents | Merged (#19, 67633fd); Fly v10 |
| PR-017 | M3 | Durable graph | Merged (#19, 67633fd); Fly v10 |
| PR-018 | M4 | Risk engine | Merged (#19, 67633fd); Fly v10 |
| PR-019 | M4 | Signal lifecycle (persistence) | Merged (#19, 67633fd); Fly v10 |
| PR-020 | M4 | Paper order / fills | **Deferred to phase 2** (ADR-005) |
| PR-021 | M4 | Ledger / analytics | **Deferred to phase 2** (signal analytics only in MVP) |
| PR-022 | M5 | Dashboard shell | Merged (#20 3e97128, #21 e2a80f9); Fly v12 |
| PR-023 | M5 | Screener / agent room | Merged (#20 3e97128, #21 e2a80f9); Fly v12 |
| PR-024 | M5 | Paper desk | **Re-scoped**: signal desk merged (#20, #21; Fly v12); paper view phase-2 placeholder (ADR-005) |
| PR-025 | M5 | Telegram / outbox | Merged (#19, 67633fd); Fly v10 |
| PR-026 | M5 | Monitoring | Merged (#20 3e97128, #21 e2a80f9); Fly v12 |
| PR-027 | M6 | Security hardening | **In review (#23)**: Postgres auth limiter, rotation, audit redaction, headers; rollback bug fixed |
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
- ADR-009 Verified model ids (NVIDIA nemotron-3.5-lightning-30b-a3b → OpenRouter deepseek-chat-v3.1), LLM budgets, risk policy R:R ≥ 2.
- ADR-008 M2 vendors: TradingView scanner, Deriv public WS for XAU/FX candles (market data only, guarded), Binance public for crypto.
- ADR-010 (PR-027) Auth failure limiting lives in Postgres (`auth_failures`), not process memory: the block must survive restarts and hold across machines; limiter writes commit before any HTTP error is raised (raising inside the transaction rolls back and wipes the block). Token rotation via `ADMIN_API_TOKEN_PREVIOUS` (unset after rotation). Audit logs never hold raw client IPs (salted prefix only).

## Known limitations
- GitHub Actions is billing-locked. All gates run locally, and results are pasted into PR bodies.
- Deriv `DERIV_API_TOKEN`/`DERIV_APP_ID` are set on Fly but unused by design (ADR-008); the token sees a REAL account.
- No news/economic calendar feed: NEWS_BLACKOUT never triggers (ADR-009 debt).
- Deriv candles carry no spread; FX/XAU spread check is a no-op until a quote feed exists.
- Public dashboard shows agent summaries, risk codes and model ids (no secrets, no chat ids).
- Single worker: a running analysis (≈10 s of LLM calls) delays the next market refresh.
- Supabase `WARP_TDesk` (ap-south-1) vs Fly `sin`: cross-region DB latency. The PR-027 limiter adds one small DB round-trip per admin request.
- Fly machine checks on worker/scheduler report a stale loop (503) but do not restart the machine by themselves.

## Open questions for boss
1. Approved model ids for NVIDIA and OpenRouter, plus fresh (rotated) keys.
2. Minimum R:R for the Risk Engine: blueprint 1:2 vs legacy 1.5R.
3. What to do with legacy PRs #9 and #10 (superseded; left open).
4. PR-027 rollout: set `ADMIN_API_TOKEN_PREVIOUS` on Fly during rotation, then unset it. Confirm when you want migration 0006 applied and the new release deployed.