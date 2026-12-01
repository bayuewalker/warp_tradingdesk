import { Badge, Card, Field, Tbl } from "../components";
import type { Ctx } from "../lib/ctx";

const ROLES: Record<string, string> = {
  api: "FastAPI HTTP, dashboard & SSE stream",
  worker: "Pipeline jobs: market, screen, analyze, deliver",
  scheduler: "Advisory-lock leader · periodic jobs",
};

export function Monitor({ c }: { c: Ctx }) {
  const { desk } = c;
  const queued = (types?: string[]) =>
    desk.queue.filter((q) => (q.status === "QUEUED" || q.status === "RUNNING") && (!types || types.includes(q.job_type))).reduce((a, q) => a + q.n, 0);
  const rows = [
    { group: "api", alive: 1, age: Math.max(0, (c.now - new Date(desk.generated_at).getTime()) / 1000), leader: null as boolean | null, depth: desk.counts.outbox_pending },
    ...desk.processes.map((p) => ({ group: p.group, alive: p.alive, age: p.age_s, leader: p.leader, depth: p.group === "worker" ? queued() : 0 })),
  ];
  const provs = [desk.provider_config.primary, desk.provider_config.fallback];
  return (
    <>
      <Card t="Fly.io Process Group Topology" r="Single image · independently scalable process groups">
        <Tbl h={["Process Group", "Responsibility", "Status", "Heartbeat", "Queue Depth"]}>
          {rows.map((p) => (
            <tr key={p.group}>
              <td>
                <b>{p.group}</b>
              </td>
              <td className="mu">
                {ROLES[p.group] ?? "—"}
                {p.leader === true ? " · leader held" : p.leader === false ? " · NO LEADER" : ""}
              </td>
              <td>
                <Badge c={p.alive ? "ok" : "locked"}>{p.alive ? "RUNNING" : "DOWN"}</Badge>
              </td>
              <td>{Math.round(p.age)}s ago</td>
              <td>{p.depth}</td>
            </tr>
          ))}
        </Tbl>
      </Card>
      <div className="grid two-grid">
        <Card t="AI Provider Telemetry" r="Today (UTC) · from agent_runs">
          <Tbl h={["Provider", "Role", "Model", "Calls", "Failovers", "Avg Latency", "Total Tokens"]}>
            {provs.map((pc, i) => {
              const s = desk.providers.find((p) => p.provider === pc.provider);
              return (
                <tr key={pc.provider}>
                  <td>
                    <b>{pc.provider === "OPENROUTER" ? "OpenRouter" : pc.provider}</b>
                  </td>
                  <td>{i === 0 ? "Primary" : "Fallback"}</td>
                  <td className="mu">{pc.model ?? "not configured"}</td>
                  <td>
                    {s?.calls ?? 0} / {pc.daily_calls}
                  </td>
                  <td>{s?.fallbacks ?? 0}</td>
                  <td>{s?.avg_latency_ms ?? 0} ms</td>
                  <td>{(s?.tokens ?? 0).toLocaleString()}</td>
                </tr>
              );
            })}
          </Tbl>
        </Card>
        <Card t="Locked MVP Environment Flags">
          {Object.entries(desk.flags).map(([key, v]) => (
            <Field key={key} label={<span className="mono">{key}</span>}>
              <Badge c={v ? "ok" : "locked"}>{String(v)}</Badge>
            </Field>
          ))}
        </Card>
      </div>
    </>
  );
}
