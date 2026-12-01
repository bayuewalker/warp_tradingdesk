# ADR-001: Blueprint v1.0 is the source of truth; legacy frozen at `legacy-v0`

Status: Accepted (boss, 2026-12-01) · Date: 2026-12-01

## Context
`main` held a legacy MVP. It used a cron cycle, Arq/Redis, an R-only paper tracker, a static Pages desk, and 33 tests.
Its architecture, contracts, and lifecycle names diverge from Blueprint v1.0 (see `docs/audit/legacy-v0-audit.md`).
Boss decided to build W.A.R.P from scratch per the blueprint and improve it as we go.

## Decision
- Blueprint v1.0 (01 Dec 2026) is the source of truth for scope, architecture, contracts, and the PR plan (§14).
  Deviations exist only as ADRs that boss accepted.
- The legacy tree is frozen under the annotated tag `legacy-v0` → `9fd79a1`. The tag is never moved or rewritten.
- PR-002 removes the legacy layout from the working tree. Git history is kept, and everything stays recoverable from the tag.
- Legacy PRs #9 and #10 are superseded. They are left open for boss to decide.

## Consequences
- No legacy module is imported. Useful behaviour is re-implemented against the new contracts (audit §3).
- §18 discipline applies: each PR states objective, scope, dependencies, acceptance criteria, and risks.
  `PROJECT_STATE.md` and `IMPLEMENTATION_LOG.md` are maintained on every PR.
