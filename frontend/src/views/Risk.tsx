import { Badge, Card, Field } from "../components";
import type { Ctx } from "../lib/ctx";

const POLICY_FIELDS: [string, string][] = [
  ["min_rr", "Minimum R:R ratio"],
  ["max_active", "Max concurrent active signals"],
  ["max_daily", "Max published signals per day"],
  ["max_correlated", "Max correlated same-direction"],
  ["max_spread_atr", "Spread cap (× ATR)"],
  ["stop_min_atr", "Stop distance min (× ATR)"],
  ["stop_max_atr", "Stop distance max (× ATR)"],
  ["min_confidence", "Min mean model confidence"],
];

export function Risk({ c }: { c: Ctx }) {
  const { desk } = c;
  const k = desk.counts;
  const kill = desk.kill_switch?.enabled ?? false;
  const maxA = Number(desk.policy.max_active),
    maxD = Number(desk.policy.max_daily);
  return (
    <div className="grid two-grid">
      <Card t="Deterministic Server-Side Risk Policy" r={`${desk.policy.version} · enforced before publication`}>
        {POLICY_FIELDS.map(([key, l]) => (
          <Field key={key} label={l}>
            <input type="number" value={String(desk.policy[key] ?? "")} readOnly aria-label={l} title="Policy is versioned in code (ADR-009); changes ship as a reviewed PR" />
          </Field>
        ))}
        <div className="row" style={{ marginTop: 12 }}>
          <button className={`btn danger ${kill ? "armed" : ""}`} onClick={c.kill}>
            {kill ? "Release Publication Kill Switch" : "Trigger Emergency Kill Switch"}
          </button>
          <button className="btn" disabled title="Scanner cadence is owned by the scheduler; pause via the kill switch">
            Pause Market Scanner
          </button>
        </div>
        <p className="mu" style={{ fontSize: 11.5, margin: "10px 0 0" }}>
          The kill switch (admin token required) immediately holds Telegram publication. No broker or exchange APIs exist in the MVP.
        </p>
      </Card>
      <div>
        <Card t="Live Exposure & Daily Signal Guardrails">
          <div className="row" style={{ justifyContent: "space-between", fontSize: 12 }}>
            <span>Concurrent Active Signals</span>
            <b className="mono">
              {k.signals_active} / {maxA}
            </b>
          </div>
          <div className="prog-bar">
            <i style={{ width: `${Math.min(100, (k.signals_active / maxA) * 100)}%` }} />
          </div>
          <div className="row" style={{ justifyContent: "space-between", fontSize: 12 }}>
            <span>Published Today vs Daily Cap</span>
            <b className="mono">
              {k.published_today} / {maxD}
            </b>
          </div>
          <div className="prog-bar">
            <i style={{ width: `${Math.min(100, (k.published_today / maxD) * 100)}%`, background: "var(--red)" }} />
          </div>
        </Card>
        <Card t="Rejected Proposal Reason Codes">
          {desk.rejections.length ? (
            desk.rejections.map((r) => (
              <Field key={r.code} label={<span className="mono">{r.code}</span>}>
                <Badge c="locked">{r.n} rejected</Badge>
              </Field>
            ))
          ) : (
            <span className="mu" style={{ fontSize: 12 }}>
              No rejections recorded yet.
            </span>
          )}
        </Card>
        <Card t="Execution Boundary Enforcement">
          <Field label={<span className="mono">LIVE_EXECUTION_ENABLED</span>}>
            <Badge c="locked">{String(desk.flags.LIVE_EXECUTION_ENABLED)} · hard-disabled</Badge>
          </Field>
          <Field label={<span className="mono">BROKER_ADAPTER_ROUTES</span>}>
            <Badge c="locked">omitted from MVP build</Badge>
          </Field>
        </Card>
      </div>
    </div>
  );
}
