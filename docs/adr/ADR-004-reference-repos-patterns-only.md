# ADR-004: Reference repositories are patterns only

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01

## Context
Boss shared `bayuewalker/TradingAgents` and `bayuewalker/Vibe-Trading` as references: "just references, not imported".

## Decision
- No code from either repo is copied, vendored, imported, or translated line by line. Neither is a dependency.
- Patterns may be noted by name (`docs/audit/reference-repos.md`) and re-implemented from Blueprint v1.0 with W.A.R.P's
  own contracts and tests.

## Consequences
- There are no license-attribution obligations from those repos, because nothing is copied.
- Reviewers reject any PR that contains recognisable code from either repo.
