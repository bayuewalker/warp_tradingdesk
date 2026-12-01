# Reference repositories: patterns only

Policy (ADR-004): `bayuewalker/TradingAgents` (Apache-2.0, fork of TauricResearch/TradingAgents, Python v0.2.1 line) and
`bayuewalker/Vibe-Trading` are **references only**. No code from them is copied, vendored, imported, or translated
line by line into W.A.R.P. W.A.R.P re-implements any useful idea from Blueprint v1.0 with its own contracts and tests.
Neither repo is a dependency.

## Patterns noted (by name only)

| Pattern | Seen in | How W.A.R.P uses the idea | Blueprint home |
| --- | --- | --- | --- |
| Specialist analyst roles feeding a coordinator | TradingAgents graph stages | Seven W.A.R.P roles (COMMANDER, VANTAGE, ATLAS, ORACLE, QUANT, SENTINEL, AEGIS), each one structured call | §5, PR-016 |
| Bull/bear adversarial review | TradingAgents researcher debate | At most a single bounded counter-argument field inside SENTINEL's structured result; no free-text debate loops | §5 |
| Layered parallel DAG with per-node timeout + retry | Vibe-Trading swarm runtime | Fan-out/fan-in durable graph with persisted checkpoints | §5, PR-017 |
| Context/token budget estimation before send | Vibe-Trading context budget; upstream TA budget | Per-run token cap; trim the oldest evidence first | §5, PR-013 |
| Mandate-style caps (notional, exposure, trades/day, whitelist) | Vibe-Trading live mandate model | Deterministic Risk Engine policy columns (shape in PR-004, logic in PR-018) | §7 |
| Single-machine discipline for leaders | Vibe-Trading Fly deploy check | `scheduler` and `telegram` stay at exactly 1 machine; Postgres advisory lock is the leader guard | §11, ADR-003 |
| Vendor routing with fallback chain | TradingAgents dataflows interface | Market-data adapter interface with explicit provenance and fallback | §4, PR-010 |

## Patterns explicitly avoided

- Unbounded ReAct/tool loops and debate histories that grow as concatenated strings (token burn).
- LLM re-parsing of free text to extract BUY/SELL/HOLD. W.A.R.P uses schema-validated JSON only (§5, §6).
- LLM "reflection" that rewrites future prompts or memory. That is self-modification and not auditable.
- An LLM-only risk layer. W.A.R.P's Risk Engine is deterministic (§7).
- Hard-coded model-name lists. Model ids stay `<APPROVED_MODEL_ID>` until a smoke test passes (§17, ADR-006).
- Any live-broker module from either repo (§1, ADR-005).
