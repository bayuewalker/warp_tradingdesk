import { Fragment, useEffect, useState } from "react";
import { VIEWS } from "./views";

export const MODE_LABEL = "SIGNALS ONLY · NO EXECUTION";

interface Health {
  status: string;
  version: string;
  mode: string;
  execution: string;
  database_configured: boolean;
}

type HealthState = { kind: "loading" } | { kind: "ok"; data: Health } | { kind: "down"; reason: string };

interface Readiness {
  status: string;
  database: { status: string; schema_version?: number; latency_ms?: number };
}

function useReadiness(): Readiness | null {
  const [state, setState] = useState<Readiness | null>(null);
  useEffect(() => {
    let cancelled = false;
    // /readyz answers 503 with a JSON body when not ready; both are real states worth showing.
    fetch("/readyz", { headers: { Accept: "application/json" } })
      .then(async (res) => (await res.json()) as Readiness)
      .then((data) => {
        if (!cancelled) setState(data);
      })
      .catch(() => {
        if (!cancelled) setState({ status: "unreachable", database: { status: "unknown" } });
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return state;
}

function describeDb(r: Readiness | null): string {
  if (r === null) return "checking…";
  const db = r.database;
  if (db.status !== "ok") return db.status.replace("_", " ");
  return `ok · schema v${db.schema_version ?? "?"} · ${db.latency_ms ?? "?"} ms`;
}

function useHealth(): HealthState {
  const [state, setState] = useState<HealthState>({ kind: "loading" });
  useEffect(() => {
    let cancelled = false;
    fetch("/healthz", { headers: { Accept: "application/json" } })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as Health;
        if (!cancelled) setState({ kind: "ok", data });
      })
      .catch((err: unknown) => {
        if (!cancelled) setState({ kind: "down", reason: err instanceof Error ? err.message : "unreachable" });
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return state;
}

export interface ProcessSummary {
  group: string;
  alive: number;
  leader?: boolean;
  last_seen_at: string;
}

interface DeskStatus {
  publication_kill_switch?: { enabled: boolean } | null;
  processes?: ProcessSummary[] | null;
}

type DeskState = { kind: "loading" } | { kind: "ok"; data: DeskStatus } | { kind: "down" };

const STATUS_REFRESH_MS = 30_000;

function useDeskStatus(): DeskState {
  const [state, setState] = useState<DeskState>({ kind: "loading" });
  useEffect(() => {
    let cancelled = false;
    const load = () =>
      fetch("/api/v1/status", { headers: { Accept: "application/json" } })
        .then(async (res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const data = (await res.json()) as DeskStatus;
          if (!cancelled) setState({ kind: "ok", data });
        })
        .catch(() => {
          if (!cancelled) setState({ kind: "down" });
        });
    void load();
    const timer = setInterval(() => void load(), STATUS_REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);
  return state;
}

export function describeProcess(p: ProcessSummary): string {
  const alive = p.alive === 1 ? "1 alive" : `${p.alive} alive`;
  if (p.group === "scheduler") return `${alive} · leader ${p.leader ? "held" : "none"}`;
  return alive;
}

function describePublication(s: DeskStatus): string {
  const k = s.publication_kill_switch;
  if (k === undefined || k === null) return "unknown";
  return k.enabled ? "PAUSED (kill switch on)" : "active";
}

function DeskStatusCard({ state }: { state: DeskState }) {
  return (
    <section className="card">
      <div className="card-hd">
        <h3>Desk Status</h3>
        <small>/api/v1/status</small>
      </div>
      {state.kind === "loading" && <p className="empty">Checking…</p>}
      {state.kind === "down" && <p className="empty">Status unavailable.</p>}
      {state.kind === "ok" && (
        <dl className="kv" data-testid="desk-status">
          <dt>publication</dt>
          <dd>{describePublication(state.data)}</dd>
          {(state.data.processes ?? []).map((p) => (
            <Fragment key={p.group}>
              <dt>{p.group}</dt>
              <dd>{describeProcess(p)}</dd>
            </Fragment>
          ))}
          {(state.data.processes ?? []).length === 0 && (
            <>
              <dt>processes</dt>
              <dd>no heartbeats yet</dd>
            </>
          )}
          <dt>signals</dt>
          <dd>none published yet</dd>
        </dl>
      )}
    </section>
  );
}

export function App() {
  const [active, setActive] = useState(VIEWS[0].id);
  const health = useHealth();
  const readiness = useReadiness();
  const desk = useDeskStatus();
  const view = VIEWS.find((v) => v.id === active) ?? VIEWS[0];

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">W</div>
            <div>
              <div className="brand-title">
                W.A.R.P <span>TRADING DESK</span>
              </div>
              <div className="brand-sub">AUTONOMOUS INTELLIGENCE · BLUEPRINT v1.0</div>
            </div>
          </div>
          <div className="status-cluster">
            <span className="badge signals" data-testid="mode-label">
              <span className="dot" />
              {MODE_LABEL}
            </span>
            <span className="badge locked">LIVE EXECUTION DISABLED</span>
          </div>
        </div>
      </header>

      <div className="nav-wrap">
        <nav aria-label="Primary views">
          {VIEWS.map((v) => (
            <button key={v.id} className={v.id === active ? "on" : ""} onClick={() => setActive(v.id)} type="button">
              {v.label}
            </button>
          ))}
        </nav>
      </div>

      <main className="wrap">
        <div className="grid two-grid">
          <section className="card">
            <div className="card-hd">
              <h3>{view.label}</h3>
              <small>{view.milestone}</small>
            </div>
            <p className="empty">
              {view.purpose} Not connected yet — this view arrives in {view.milestone}. No data is shown until the
              backend provides it.
            </p>
          </section>
          <section className="card">
            <div className="card-hd">
              <h3>API Health</h3>
              <small>/healthz</small>
            </div>
            {health.kind === "loading" && <p className="empty">Checking…</p>}
            {health.kind === "down" && <p className="empty">API unreachable ({health.reason}).</p>}
            {health.kind === "ok" && (
              <dl className="kv">
                <dt>status</dt>
                <dd>{health.data.status}</dd>
                <dt>version</dt>
                <dd>{health.data.version}</dd>
                <dt>mode</dt>
                <dd>{health.data.mode}</dd>
                <dt>execution</dt>
                <dd>{health.data.execution}</dd>
                <dt>database</dt>
                <dd data-testid="db-status">
                  {health.data.database_configured ? describeDb(readiness) : "not configured"}
                </dd>
              </dl>
            )}
          </section>
          <DeskStatusCard state={desk} />
        </div>
      </main>

      <footer className="foot">
        <span>W.A.R.P · M1 infrastructure</span>
        <span>{MODE_LABEL}</span>
      </footer>
    </>
  );
}
