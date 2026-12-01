import { useCallback, useEffect, useState } from "react";
import { Card } from "./components";
import { useDesk, type ConnState } from "./lib/api";
import type { Ctx } from "./lib/ctx";
import { NAV } from "./lib/stations";
import { Agents } from "./views/Agents";
import { Analytics } from "./views/Analytics";
import { Desk } from "./views/Desk";
import { Monitor } from "./views/Monitor";
import { Overview } from "./views/Overview";
import { Paper } from "./views/Paper";
import { Risk } from "./views/Risk";
import { Screener } from "./views/Screener";
import { Settings } from "./views/Settings";
import { Signals } from "./views/Signals";

export const MODE_LABEL = "SIGNALS ONLY · NO EXECUTION";

// Admin token lives only in this module's memory for the tab session (never persisted, never rendered).
const session: { token: string | null; toastTimer: number | undefined } = { token: null, toastTimer: undefined };

const CONN_LABEL: Record<ConnState, string> = {
  connecting: "CONNECTING",
  live: "LIVE · SSE",
  polling: "POLLING 15s",
  offline: "API OFFLINE",
};

export function App() {
  const { desk, conn, error, reload } = useDesk();
  const [scr, setScr] = useState("overview");
  const [selId, setSelId] = useState<string | null>(null);
  const [sym, setSym] = useState("XAUUSD");
  const [now, setNow] = useState(() => Date.now());
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const toast = useCallback((m: string) => {
    setToastMsg(m);
    window.clearTimeout(session.toastTimer);
    session.toastTimer = window.setTimeout(() => setToastMsg(null), 2600);
  }, []);

  const adminPost = useCallback(
    async (url: string, body?: unknown) => {
      if (!session.token) session.token = window.prompt("Admin API token (kept in memory for this tab only)") || null;
      if (!session.token) return null;
      const r = await fetch(url, {
        method: "POST",
        headers: { Authorization: `Bearer ${session.token}`, "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (r.status === 401 || r.status === 403) session.token = null;
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return (await r.json()) as Record<string, unknown>;
    },
    [],
  );

  const kill = useCallback(() => {
    if (!desk) return;
    const enable = !desk.kill_switch?.enabled;
    const reason = window.prompt(enable ? "Reason for engaging the publication kill switch" : "Reason for releasing the kill switch");
    if (!reason || reason.trim().length < 3) return;
    adminPost("/api/v1/admin/kill-switch", { enabled: enable, reason: reason.trim() })
      .then((r) => {
        if (r) {
          toast(enable ? "Kill switch engaged: publication held" : "Kill switch released");
          void reload();
        }
      })
      .catch((e: Error) => toast(`Kill switch not changed: ${e.message}`));
  }, [desk, adminPost, toast, reload]);

  const scan = useCallback(() => {
    adminPost("/api/v1/admin/scan")
      .then((r) => r && toast(r.queued ? "Universe screen queued" : "A screen is already queued for this minute"))
      .catch((e: Error) => toast(`Scan not queued: ${e.message}`));
  }, [adminPost, toast]);

  const go = useCallback((v: string) => {
    setScr(v);
    window.scrollTo?.(0, 0);
  }, []);

  const sel = desk ? (desk.signals.find((s) => s.signal_id === selId) ?? desk.signals[0] ?? null) : null;
  const k = desk?.counts;
  const killOn = desk?.kill_switch?.enabled ?? false;
  const ctx: Ctx | null = desk ? { desk, now, go, sel, select: setSelId, toast, kill, scan, sym, setSym } : null;
  const nvUp = desk?.provider_config.primary.configured ?? false;
  const orUp = desk?.provider_config.fallback.configured ?? false;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">W</div>
            <div>
              <div className="brand-title">
                W.A.R.P <span style={{ color: "var(--blue)" }}>TRADING DESK</span>
              </div>
              <div className="brand-sub">AUTONOMOUS INTELLIGENCE · BLUEPRINT v1.0</div>
            </div>
          </div>
          <div className="status-cluster">
            <span className="badge paper" data-testid="mode-label">
              <span className="dot pulse" />
              {MODE_LABEL}
            </span>
            <span className="badge locked">LIVE EXECUTION DISABLED</span>
            <span className="badge mono">{new Date(now).toISOString().substring(11, 19)} UTC</span>
            <button className={`btn danger sm ${killOn ? "armed" : ""}`} onClick={kill} disabled={!desk}>
              {killOn ? "Kill Switch ON" : "Kill Switch"}
            </button>
          </div>
        </div>
      </header>

      <div className="nav-wrap">
        <nav aria-label="Primary Trading Desk Views">
          {NAV.map(([key, label]) => (
            <button key={key} className={key === scr ? "on" : ""} onClick={() => go(key)}>
              {label}
              {key === "agents" && k?.signals_running ? <span className="pill-cnt">{k.signals_running}</span> : null}
              {key === "signals" && k?.signals_active ? <span className="pill-cnt">{k.signals_active}</span> : null}
            </button>
          ))}
        </nav>
      </div>

      <main className="wrap">
        {ctx ? (
          <>
            {scr === "overview" && <Overview c={ctx} />}
            {scr === "screener" && <Screener c={ctx} />}
            {scr === "agents" && <Agents c={ctx} />}
            {scr === "desk" && <Desk c={ctx} />}
            {scr === "signals" && <Signals c={ctx} />}
            {scr === "paper" && <Paper />}
            {scr === "analytics" && <Analytics c={ctx} />}
            {scr === "risk" && <Risk c={ctx} />}
            {scr === "monitor" && <Monitor c={ctx} />}
            {scr === "settings" && <Settings c={ctx} />}
          </>
        ) : (
          <Card t={conn === "offline" ? "Desk API unreachable" : "Connecting to desk"} r={CONN_LABEL[conn]}>
            <span className="mu" data-testid="desk-empty">
              {error ? `No data shown: ${error}. Retrying every 15s.` : "Loading the live desk snapshot from /api/v1/desk…"}
            </span>
          </Card>
        )}
      </main>

      <footer className="foot">
        <div className="foot-group">
          <span>NVIDIA {nvUp ? <b className="up">●</b> : <b className="dn">○</b>}</span>
          <span>OPENROUTER {orUp ? <b className="up">●</b> : <b className="dn">○</b>}</span>
          <span>
            DAG RUNS <b>{k?.signals_running ?? "—"}</b>
          </span>
          <span>
            OUTBOX <b>{k?.outbox_pending ?? "—"}</b>
          </span>
        </div>
        <div className="foot-group">
          <span>KILL SWITCH {killOn ? <b className="dn">ARMED</b> : "off"}</span>
          <span className={`conn ${conn}`} data-testid="conn-state" title="Realtime connection (SSE, polling fallback)">
            <span className="dot pulse" />
            {CONN_LABEL[conn]}
          </span>
          <span data-testid="last-updated" title="Last snapshot from the API (UTC)">
            {desk ? new Date(desk.generated_at).toISOString().substring(11, 19) : "—"}
          </span>
          <span className="foot-mode" style={{ color: "var(--amber)" }}>
            {MODE_LABEL}
          </span>
        </div>
      </footer>
      <div id="toast" className={toastMsg ? "on" : ""} role="status" aria-live="polite">
        {toastMsg}
      </div>
    </>
  );
}
