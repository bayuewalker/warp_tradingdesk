import { Badge, Card, Tbl } from "../components";
import { agentState, type Ctx } from "../lib/ctx";
import { short } from "../lib/format";
import { AGENT_NAMES, SIM_ONLY } from "../lib/stations";
import { providerRoute } from "./Overview";

const stBadge = (st: string) => (st === "RUNNING" ? "warn" : st === "DONE" ? "ok" : st === "FAILED" ? "locked" : "");

export function Agents({ c }: { c: Ctx }) {
  const { desk } = c;
  const route = providerRoute(desk);
  const trace = desk.trace;
  const sig = trace.length ? desk.signals.find((s) => s.signal_id === trace[0].signal_id) : undefined;
  return (
    <>
      <div className="card">
        <div className="card-hd">
          <h3>Multi-Agent DAG Orchestration & Provider Routing</h3>
          <small>NVIDIA Primary → OpenRouter Fallback → Fail-Closed</small>
        </div>
        <div className="dag-bar">
          <span className="dag-stage">
            <b>COMMANDER</b> (Orchestrator)
          </span>
          <span>→</span>
          <span className="dag-stage">
            Parallel: <b>VANTAGE</b> · <b>ATLAS</b> · <b>ORACLE</b>
          </span>
          <span>→</span>
          <span className="dag-stage">
            Dependent: <b>QUANT</b> · <b>SENTINEL</b>
          </span>
          <span>→</span>
          <span className="dag-stage">
            Synthesis: <b>AEGIS</b> → Risk Engine
          </span>
        </div>
        <div className="row">
          <button className="btn" disabled title={SIM_ONLY}>
            Inject NVIDIA Outage
          </button>
          <button className="btn" disabled title={SIM_ONLY}>
            Inject OpenRouter Outage
          </button>
          <Badge c={route.c === "up" ? "ok" : route.c === "dn" ? "locked" : "warn"}>
            {route.c === "up" ? "ACTIVE ROUTE: NVIDIA PRIMARY" : route.c === "dn" ? "ALL PROVIDERS DOWN · FAIL CLOSED" : "FAILOVER ROUTE: OPENROUTER"}
          </Badge>
        </div>
      </div>
      <div className="grid ag-grid" style={{ marginBottom: 12 }}>
        {AGENT_NAMES.map((n) => {
          const a = agentState(desk, n);
          const cls = a.st === "RUNNING" ? "run" : a.st === "DONE" ? "ok" : a.st === "FAILED" ? "fail" : "";
          const r = a.run;
          return (
            <div className={`agent-card ${cls}`} key={n}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b style={{ fontSize: 13, letterSpacing: ".06em" }}>{n}</b>
                <Badge c={stBadge(a.st)}>{a.st}</Badge>
              </div>
              <p>{a.txt}</p>
              <div className="mono mu" style={{ fontSize: 10.5 }}>
                {r ? `${r.provider === "NONE" ? "DETERMINISTIC" : r.provider} · ${r.latency_ms ?? 0}ms · ${r.tokens ?? 0} tok` : "Awaiting execution"}
              </div>
            </div>
          );
        })}
      </div>
      <Card
        t="Durable Run Trace & Schema Validation"
        r={sig ? `Run ${short(sig.signal_id)} · ${sig.instrument} · Confidence ≠ Win Probability` : "No active run"}
      >
        <Tbl h={["Agent", "Provider", "Model ID", "Latency", "Tokens", "Retries", "Schema", "Structured Summary"]}>
          {trace.map((t) => (
            <tr key={`${t.agent}-${t.finished_at}`}>
              <td>
                <b>{t.agent}</b>
              </td>
              <td>
                <Badge c={t.provider === "NVIDIA" ? "ok" : t.provider === "NONE" ? "" : "warn"}>{t.provider === "NONE" ? "BACKEND" : t.provider}</Badge>
              </td>
              <td className="mu">{t.model ?? "deterministic"}</td>
              <td>{t.latency_ms ?? 0} ms</td>
              <td>{(t.prompt_tokens ?? 0) + (t.completion_tokens ?? 0)}</td>
              <td>{t.fallback_used ? "fallback" : "0"}</td>
              <td>
                <Badge c={t.status === "COMPLETED" ? "ok" : "locked"}>{t.status === "COMPLETED" ? "VALID" : t.status}</Badge>
              </td>
              <td style={{ whiteSpace: "normal", minWidth: 240 }}>{t.summary ?? t.error ?? "—"}</td>
            </tr>
          ))}
        </Tbl>
      </Card>
    </>
  );
}
