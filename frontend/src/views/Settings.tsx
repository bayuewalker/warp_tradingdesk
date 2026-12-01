import { Card, Field } from "../components";
import type { Ctx } from "../lib/ctx";

const RO = "Configuration is deployed from fly.toml and Fly secrets (ADR-009); the dashboard is read-only";

export function Settings({ c }: { c: Ctx }) {
  const { desk } = c;
  const pc = desk.provider_config;
  return (
    <>
      <Card t="Configured Market Universe">
        {desk.markets.map((m) => (
          <Field
            key={m.symbol}
            label={
              <>
                <b>{m.symbol}</b> <span className="mu">· {m.market} ({m.unit}) · {m.source}</span>
              </>
            }
          >
            <input type="checkbox" checked readOnly disabled aria-label={`${m.symbol} enabled`} title={RO} />
          </Field>
        ))}
      </Card>
      <Card t="Provider & Notification Configuration">
        <Field label="NVIDIA Primary Model ID">
          <input type="text" value={pc.primary.model ?? ""} placeholder="not configured" readOnly title={RO} />
        </Field>
        <Field label="OpenRouter Fallback Model ID">
          <input type="text" value={pc.fallback.model ?? ""} placeholder="not configured" readOnly title={RO} />
        </Field>
        <Field label="Market Scan Interval">
          <select disabled title={RO} value="15m">
            <option value="15m">15m screen · 1m refresh</option>
          </select>
        </Field>
        <Field label="Telegram Allowed Chat IDs">
          <input type="text" value={desk.telegram.chats ? `${desk.telegram.chats} allow-listed (hidden)` : ""} placeholder="not configured" readOnly title={RO} />
        </Field>
        <Field label="Notify on Published Signals">
          <input type="checkbox" checked={desk.flags.TELEGRAM_DELIVERY_ENABLED} readOnly disabled title={RO} />
        </Field>
        <Field label="Signal Pipeline Enabled">
          <input type="checkbox" checked={desk.flags.PIPELINE_ENABLED} readOnly disabled title={RO} />
        </Field>
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn" disabled title={RO}>
            Save Configuration
          </button>
          <button className="btn" disabled title="Live MT5 execution is excluded from Blueprint v1.0 MVP">
            Connect MT5 · Disabled
          </button>
          <button className="btn" disabled title="Live 3Commas execution is excluded from Blueprint v1.0 MVP">
            Connect 3Commas · Disabled
          </button>
        </div>
        <p className="mu" style={{ fontSize: 11.5, margin: "10px 0 0" }}>
          Model ids verified live (ADR-009). Budgets: NVIDIA {pc.primary.daily_calls} calls/day · OpenRouter {pc.fallback.daily_calls} calls & {pc.fallback.daily_tokens.toLocaleString()} tokens/day · {pc.max_analyses_per_hour} analyses/hour. Live execution credentials are omitted by design.
        </p>
      </Card>
    </>
  );
}
