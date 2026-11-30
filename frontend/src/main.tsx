import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { apiLabel, deskSocketUrl, loadDesk, loadSignal } from "./api";
import { PriceChart } from "./Chart";
import { AgentRoom } from "./Room";
import type { Candle, Candidate, Desk, Signal } from "./types";
import { token } from "./types";
import "./styles.css";

const ROLES = [
  { id: "technical", label: "TECHNICAL", color: "#00a8ff" },
  { id: "news", label: "NEWS", color: "#2ee8c0" },
  { id: "bull", label: "BULL", color: "#00d4aa" },
  { id: "bear", label: "BEAR", color: "#a855f7" },
  { id: "research", label: "RESEARCH", color: "#7eb6ff" },
  { id: "trader", label: "TRADER", color: "#00a8ff" },
  { id: "risk", label: "RISK", color: "#c084fc" },
  { id: "portfolio", label: "PORTFOLIO", color: "#00d4aa" },
] as const;

const PENDING_STATUSES = new Set(["PUBLISHED", "HELD", "PENDING_ENTRY"]);
const OPEN_STATUSES = new Set(["OPEN", "TP1_HIT"]);
const ENDED_STATUSES = new Set(["EXPIRED", "INVALIDATED"]);

function App() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState("");
  const [candles, setCandles] = useState<Candle[]>([]);

  useEffect(() => {
    let stop = false;
    const pull = () => {
      loadDesk()
        .then((next) => {
          if (stop) return;
          setDesk(next);
          setError("");
        })
        .catch((reason: unknown) => {
          if (!stop) setError(reason instanceof Error ? reason.message : "desk unavailable");
        });
    };
    pull();
    const timer = window.setInterval(pull, 5000);
    let socket: WebSocket | undefined;
    const socketUrl = deskSocketUrl(token);
    if (socketUrl) {
      socket = new WebSocket(socketUrl);
      socket.onmessage = (event) => {
        const next = JSON.parse(String(event.data)) as Desk;
        if (!stop && Array.isArray(next.signals)) setDesk(next);
      };
    }
    return () => {
      stop = true;
      window.clearInterval(timer);
      socket?.close();
    };
  }, []);

  const signals = desk?.signals ?? [];
  const current = signals.find((row) => row.short_id === selected) ?? signals.find((row) => row.symbol === "XAU/USD") ?? signals[0];

  useEffect(() => {
    if (!current) {
      setCandles([]);
      return;
    }
    let stop = false;
    loadSignal(current.short_id)
      .then((detail) => {
        if (!stop) setCandles(Array.isArray(detail.candles) ? detail.candles : []);
      })
      .catch(() => {
        if (!stop) setCandles([]);
      });
    return () => {
      stop = true;
    };
  }, [current?.short_id]);

  const offline = desk === null;
  const ticks = desk ? tickerRows(desk) : [];
  const pending = signals.filter((row) => PENDING_STATUSES.has(row.status));
  const open = signals.filter((row) => OPEN_STATUSES.has(row.status));
  const closed = signals.filter((row) => row.status.startsWith("CLOSED"));
  const ended = signals.filter((row) => ENDED_STATUSES.has(row.status));
  const other = signals.filter((row) => !PENDING_STATUSES.has(row.status) && !OPEN_STATUSES.has(row.status) && !row.status.startsWith("CLOSED") && !ENDED_STATUSES.has(row.status));

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">WARP<em>DESK</em></div>
        <span className="pill">read only</span>
        <span className="pill quiet">{offline ? "unset" : apiLabel()}</span>
        {desk?.paused ? <span className="pill held">held</span> : null}
      </header>
      {error ? <p className="banner">{error}</p> : null}
      <section className="ticker" aria-label="Screened symbols">
        {offline ? <p className="empty">No feed connected.</p> : null}
        {!offline && ticks.length === 0 ? <p className="empty">No screened symbols yet.</p> : null}
        {ticks.map((tick) => (
          <button
            key={tick.key}
            className={current?.short_id === tick.key ? "tick active" : "tick"}
            onClick={() => tick.signalId && setSelected(tick.signalId)}
          >
            <strong>{tick.symbol}</strong>
            <span>{tick.text}</span>
          </button>
        ))}
      </section>
      <section className="roles" aria-label="Agent status">
        {ROLES.map((role) => {
          const report = current ? roleReport(current, role.id) : "";
          return (
            <article className="role" key={role.id}>
              <header>
                <span>{role.label}</span>
                <small>{offline ? "not connected" : report ? "report" : "no report"}</small>
              </header>
              <p>{offline ? "Waiting for the desk API." : report || "No report on the selected signal."}</p>
            </article>
          );
        })}
      </section>
      {!offline && desk && desk.agents.length === 0 ? <p className="empty">No agent runs yet.</p> : null}
      {!offline && desk && desk.agents.length > 0 ? (
        <ul className="runs">
          {desk.agents.map((run) => (
            <li key={run.id}>
              {run.id.slice(0, 8)} · {run.mode} · {run.status} · {run.model_path} · {run.tokens} tokens
              {run.error ? ` · ${run.error}` : ""}
            </li>
          ))}
        </ul>
      ) : null}
      <AgentRoom
        roles={ROLES.map((role) => ({
          ...role,
          reported: Boolean(current && roleReport(current, role.id)),
        }))}
        chart={
          current && candles.length > 0 ? (
            <>
              <p className="monitor-label">{current.symbol} {current.timeframe}</p>
              <PriceChart signal={current} candles={candles} />
            </>
          ) : (
            <p className="empty">{monitorEmpty(offline, current, candles.length)}</p>
          )
        }
      />
      <section className="panel">
        <h2>Paper outcomes</h2>
        {offline || !desk ? <p className="empty">No feed connected.</p> : <PaperOutcomes desk={desk} />}
      </section>
      <section className="panel">
        <h2>AI analysis</h2>
        {offline ? <p className="empty">No feed connected.</p> : <Analysis signal={current} />}
      </section>
      <section className="panel">
        <h2>Rules</h2>
        {offline || !desk ? <p className="empty">No feed connected.</p> : <Rules desk={desk} />}
      </section>
      <section className="panel">
        <h2>Positions</h2>
        {offline ? <p className="empty">No feed connected.</p> : (
          <Positions pending={pending} open={open} closed={closed} ended={ended} other={other} onPick={setSelected} selected={current?.short_id ?? ""} />
        )}
      </section>
      <p className="foot">Reference levels from the desk API. This page cannot place an order.</p>
    </div>
  );
}

function PaperOutcomes({ desk }: { desk: Desk }) {
  const stats = desk.performance;
  const edge = stats.edge;
  const minimum = edge.thresholds.min_closed;
  return (
    <>
      {stats.count === 0 ? <p className="empty">No closed paper outcomes yet.</p> : (
        <div className="stats">
          <p>Closed {stats.count}</p>
          <p>Win rate {(stats.win_rate * 100).toFixed(1)}%</p>
          <p>Expectancy {stats.expectancy.toFixed(2)}R</p>
          <p>Profit factor {stats.profit_factor.toFixed(2)}</p>
          <p>Max drawdown {stats.max_drawdown.toFixed(2)}R</p>
        </div>
      )}
      <p className="muted">Edge {edge.pass ? "pass" : "not passed"} · closed {edge.closed}{typeof minimum === "number" ? ` / ${minimum}` : ""}</p>
      {edge.reasons.length > 0 ? <p className="muted">{edge.reasons.join(", ")}</p> : null}
    </>
  );
}

function Analysis({ signal }: { signal: Signal | undefined }) {
  if (!signal) return <p className="empty">No setup analysed yet.</p>;
  const notes = Object.entries(signal.rationale).filter(([, value]) => value.trim());
  return (
    <>
      <p className="muted">{signal.symbol} {signal.timeframe} · {signal.direction} · confidence {signal.confidence} · prefilter {signal.prefilter.score.toFixed(1)} · {signal.agents.model_path}</p>
      {notes.length === 0 ? <p className="empty">No setup analysed yet.</p> : notes.map(([key, value]) => (
        <p key={key}><strong>{key}.</strong> {value}</p>
      ))}
    </>
  );
}

function Rules({ desk }: { desk: Desk }) {
  const edge = desk.performance.edge;
  const rows = Object.entries(edge.thresholds);
  if (rows.length === 0) return <p className="empty">No rule thresholds on this desk.</p>;
  return (
    <ul className="rules">
      {rows.map(([key, value]) => (
        <li key={key}><span>{key}</span><span>{value}</span></li>
      ))}
    </ul>
  );
}

function Positions({ pending, open, closed, ended, other, onPick, selected }: {
  pending: Signal[];
  open: Signal[];
  closed: Signal[];
  ended: Signal[];
  other: Signal[];
  onPick: (id: string) => void;
  selected: string;
}) {
  if (pending.length + open.length + closed.length + ended.length + other.length === 0) {
    return <p className="empty">No published signals yet.</p>;
  }
  const groups = [
    ["Pending", pending, "No pending setups."],
    ["Open", open, "No open positions."],
    ["Closed", closed, "No closed outcomes."],
    ["Ended", ended, "No expired or invalidated signals."],
    ...(other.length > 0 ? [["Other", other, ""] as [string, Signal[], string]] : []),
  ] as [string, Signal[], string][];
  return (
    <>
      {groups.map(([title, rows, empty]) => (
        <div key={title}>
          <h3>{title} · {rows.length}</h3>
          {rows.length === 0 ? <p className="empty">{empty}</p> : rows.map((row) => (
            <PositionRow key={row.short_id} row={row} active={row.short_id === selected} onPick={onPick} />
          ))}
        </div>
      ))}
    </>
  );
}

function PositionRow({ row, active, onPick }: { row: Signal; active: boolean; onPick: (id: string) => void }) {
  return (
    <button className={active ? "position active" : "position"} onClick={() => onPick(row.short_id)}>
      <strong className={row.direction === "LONG" ? "long" : "short"}>{row.direction} {row.symbol}</strong>
      <span>{row.timeframe} · {row.status} · {row.entry.type} {formatPrice(row.entry.price)}</span>
      <span>Stop {formatPrice(row.stop_loss)} · {row.take_profit.map((target) => `${formatPrice(target.price)} (${target.r}R)`).join(" · ")}</span>
    </button>
  );
}

function monitorEmpty(offline: boolean, signal: Signal | undefined, candleCount: number): string {
  if (offline) return "No feed connected.";
  if (!signal) return "No published signal.";
  if (candleCount === 0) return `No candles for ${signal.symbol} ${signal.timeframe}.`;
  return "";
}

function tickerRows(desk: Desk): { key: string; signalId: string; symbol: string; text: string }[] {
  const fromSignals = desk.signals.map((row) => ({
    key: row.short_id,
    signalId: row.short_id,
    symbol: row.symbol,
    text: `${row.direction} ${formatPrice(row.reference_price)}`,
  }));
  const seen = new Set(desk.signals.map((row) => row.symbol));
  const fromScreen = desk.screener.candidates
    .filter((row) => !seen.has(row.symbol))
    .map((row) => ({
      key: `screen-${row.symbol}`,
      signalId: "",
      symbol: row.symbol,
      text: candidateText(row),
    }));
  return [...fromSignals, ...fromScreen];
}

function candidateText(row: Candidate): string {
  const parts = [row.direction, `score ${row.score.toFixed(1)}`].filter((part): part is string => Boolean(part));
  return parts.join(" · ");
}

function roleReport(signal: Signal, role: string): string {
  const text = signal.rationale;
  if (role === "technical") return text.technical?.trim() ?? "";
  if (role === "news") return text.news?.trim() ?? "";
  if (role === "bull") return text.bull?.trim() ?? "";
  if (role === "bear") return text.bear?.trim() ?? "";
  if (role === "research") return text.research?.trim() ?? "";
  if (role === "trader") return text.decision?.trim() ?? "";
  if (role === "portfolio") return text.risk?.trim() ?? "";
  if (role === "risk") {
    return Object.entries(signal.agents.risk_votes).map(([name, vote]) => `${name} ${vote}`).join(" · ");
  }
  return "";
}

function formatPrice(value: number): string {
  if (value >= 100) return value.toFixed(2);
  if (value >= 1) return value.toFixed(4);
  return value.toFixed(5);
}

createRoot(document.getElementById("root")!).render(<App />);
