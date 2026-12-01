# contracts/

Generated JSON Schemas (draft 2020-12) for the canonical W.A.R.P contracts, `schema_version` **1.0**.
The source of truth is the Pydantic v2 models in `backend/warp/contracts/`. Never hand-edit these files; regenerate with:

```bash
python -m warp.contracts.schema_export --out contracts          # write
python -m warp.contracts.schema_export --out contracts --check  # fail if stale (also enforced by pytest)
```

| Schema | Model | Blueprint |
| --- | --- | --- |
| `candidate_event.schema.json` | `CandidateEvent` | §6 candidate event |
| `agent_result.schema.json` | `AgentResult` (+ provider/model/usage/latency) | §5, §6 agent result |
| `trade_proposal.schema.json` | `TradeProposal` — **no R:R field**; R:R is computed by the backend | §6 trade proposal |
| `risk_check_input.schema.json` | `RiskCheckInput` | §7 (shape only) |
| `risk_decision.schema.json` | `RiskDecision` with `RiskReasonCode` | §7 (shape only) |
| `telegram_signal_message.schema.json` | `TelegramSignalMessage` (ranked signal, `mode = SIGNALS_ONLY`) | §9, ADR-005 |
| `job_envelope.schema.json` | `JobEnvelope` (Postgres queue) | ADR-003 |
| `signal_event.schema.json` | `SignalEvent` (append-only `signal_events` row) | §6 lifecycle |

Rules shared by every contract:
- Unknown and extra fields are rejected (`additionalProperties: false`).
- Models are immutable.
- Timestamps must carry a timezone and are normalised to UTC (§4).
- Prices are positive decimals.
- Model confidence is typed `MODEL_CONFIDENCE_NOT_WIN_PROBABILITY`.

Signal lifecycle (`warp.contracts.lifecycle`, §6 restricted by ADR-005):

```
DETECTED → ANALYZING | REJECTED
ANALYZING → VALIDATING | REJECTED | EXPIRED
VALIDATING → APPROVED | REJECTED
APPROVED → PUBLISHED | EXPIRED
PUBLISHED → EXPIRED | INVALIDATED          (PUBLISHED → ACTIVE deferred to phase 2)
REJECTED, EXPIRED, INVALIDATED: terminal   (ACTIVE, CLOSED: deferred, unreachable)
```
