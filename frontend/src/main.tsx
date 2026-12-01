import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { apiLabel, deskSocketUrl, loadDesk, loadSignal } from "./api";
import { TradingFloor } from "./Floor";
import { formatPercent, formatPrice, formatR, formatStamp, seatLabel } from "./format";
import type { AgentStep, Candle, Candidate, Desk, Signal } from "./types";
import { token } from "./types";
import "./styles.css";

const ROLES = [
  { id: "commander", name: "COMMANDER", title: "Commander", badge: "Run", task: "Creates the analysis run, schedules the specialists, enforces deadlines, and records state.", color: "#fbbf24", rx: 0.78, ry: 0.67 },
  { id: "vantage", name: "VANTAGE", title: "Vantage", badge: "Regime", task: "Reads market regime and directional bias, and writes a context summary.", color: "#22d3ee", rx: 0.22, ry: 0.43 },
  { id: "atlas", name: "ATLAS", title: "Atlas", badge: "Structure", task: "Reads technical structure, liquidity, and fair-value gaps, and proposes entry and invalidation candidates.", color: "#60a5fa", rx: 0.5, ry: 0.43 },
  { id: "oracle", name: "ORACLE", title: "Oracle", badge: "Context", task: "Summarises macro and news context and event risk, with source timestamps.", color: "#c084fc", rx: 0.83, ry: 0.86 },
  { id: "quant", name: "QUANT", title: "Quant", badge: "Stats", task: "Reports risk-to-reward, statistical context, sample size, and uncertainty. Confidence is not a win probability.", color: "#34d399", rx: 0.22, ry: 0.67 },
  { id: "sentinel", name: "SENTINEL", title: "Sentinel", badge: "Risk", task: "Checks exposure, spread, volatility, and invalidation. Does not change risk policy.", color: "#fb7185", rx: 0.16, ry: 0.86 },
  { id: "aegis", name: "AEGIS", title: "Aegis", badge: "Decision", task: "Checks consistency across the specialists and writes the final recommendation. Does not override the risk engine.", color: "#f59e0b", rx: 0.5, ry: 0.67 },
] as const;

const PENDING = new Set(["PUBLISHED", "HELD", "PENDING_ENTRY"]);
const OPEN = new Set(["OPEN", "TP1_HIT"]);
const ENDED = new Set(["EXPIRED", "INVALIDATED"]);

function App() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [error, setError] = useState("");
  const [selectedSignal, setSelectedSignal] = useState("");
  const [selectedRole, setSelectedRole] = useState("");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [rulesOpen, setRulesOpen] = useState(false);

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
      socket.onopen = () => socket?.send(JSON.stringify({ token }));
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

  const offline = desk === null;
  const stale = Boolean(error) && desk !== null;
  const signals = desk?.signals ?? [];
  const current = signals.find((row) => row.short_id === selectedSignal) ?? signals.find((row) => row.symbol === "XAU/USD") ?? signals[0];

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

  const pending = signals.filter((row) => PENDING.has(row.status));
  const open = signals.filter((row) => OPEN.has(row.status));
  const closed = signals.filter((row) => row.status.startsWith("CLOSED"));
  const ended = signals.filter((row) => ENDED.has(row.status));
  const role = ROLES.find((item) => item.id === selectedRole);
  const latestRun = desk?.agents[0];
  const report = role?.id === "commander" ? commanderReport(latestRun) : current && role ? roleReport(current, role.id) : "";
  const ticks = desk ? tickerRows(desk) : [];

  return (
    <>
      <header className="top">
        <div className="bar head">
          <div className="brand">
            <div className="mark" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                <path d="M4 17l6-6 4 4 6-8" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="20" cy="7" r="2" fill="currentColor" />
              </svg>
            </div>
            <div className="brand-copy">
              <h1><span className="short-name">W.A.R.P</span><span className="long-name">W.A.R.P DESK</span></h1>
              <p className="sub">Paper · read only{offline ? "" : ` · ${apiLabel()}`}</p>
            </div>
          </div>
          <div className="head-actions">
            <span className={offline || stale || desk?.paused ? "badge off" : "badge"}>
              <span className={offline || stale || desk?.paused ? "dot" : "dot live"} />
              {offline ? "UNSET" : stale ? "STALE" : desk?.paused ? "HELD" : "FEED"}
            </span>
            {offline ? null : <Equity desk={desk} offline={offline} />}
            <button className="icon-btn" aria-label="Show live rules" onClick={() => setRulesOpen(true)}>
              <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
              </svg>
            </button>
          </div>
        </div>
        <div className="strip">
          <div className="bar chips-row">
            <div className="chips">
              <span className={desk?.paused || stale ? "engine held" : "engine"}><span className="dot" />{offline ? "ENGINE UNSET" : stale ? "ENGINE STALE" : desk?.paused ? "ENGINE HELD" : "ENGINE FEED"}</span>
              <span className="readonly">READ ONLY</span>
              {offline ? null : <span className="quiet">{latestRun ? `${latestRun.mode} · ${latestRun.status}` : "NO RUN"}</span>}
            </div>
          </div>
          <div className="bar ticker-row">
            <div className="ticker">
              {offline ? <p className="empty">No feed connected.</p> : null}
              {!offline && ticks.length === 0 ? <p className="empty">No screened symbols yet.</p> : null}
              {ticks.map((tick) => (
                <button key={tick.key} className={current?.short_id === tick.key ? "tick active" : "tick"} onClick={() => tick.signalId && setSelectedSignal(tick.signalId)}>
                  <b>{tick.symbol}</b>
                  <span>{tick.text}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </header>
      <main className="page">
        {error ? <p className="banner">{error}</p> : null}
        <section>
          <div className="section-label"><span>AI agent room</span><span>Paper mode</span></div>
          <div className="agents">
            {ROLES.map((item) => {
              const step = findStep(latestRun, item.id);
              const text = stepText(step) || (item.id === "commander" ? commanderReport(latestRun) : current ? roleReport(current, item.id) : "");
              return (
                <button key={item.id} className={selectedRole === item.id ? "agent active" : "agent"} style={{ borderLeftColor: item.color }} onClick={() => setSelectedRole(item.id)}>
                  <header>
                    <span className="who">
                      <span className="dot" style={{ background: item.color }} />
                      <span className="who-name">{item.title}</span>
                    </span>
                  </header>
                  <div className="row">
                    <span className={statusClass(seatStatus(item.id, offline, text, latestRun, current))}>{seatStatus(item.id, offline, text, latestRun, current)}</span>
                    <span className="tag" style={{ color: item.color, borderColor: item.color }}>{item.badge}</span>
                  </div>
                  <p>{item.task}</p>
                </button>
              );
            })}
          </div>
        </section>
        <section className="floor">
          <div className="floor-head">
            <strong><span className="floor-short">AGENT ROOM</span><span className="floor-long">AI AGENT ROOM</span></strong>
            <span className={offline ? "empty" : "long"}>{offline ? "NO FEED" : `${open.length} OPEN`}</span>
          </div>
          <div className="floor-stage">
            <TradingFloor
              roles={ROLES.map((item) => ({ ...item, role: item.badge, reported: Boolean(current && roleReport(current, item.id)) }))}
              candles={candles}
              symbol={current ? `${current.symbol} ${current.timeframe}` : ""}
              selectedId={selectedRole}
              onSelect={setSelectedRole}
            />
            {role ? (
              <div className="inspector">
                <header>
                  <strong style={{ color: role.color }}>{role.title} <span className="tag" style={{ color: role.color, borderColor: role.color }}>{role.badge}</span></strong>
                  <button onClick={() => setSelectedRole("")} aria-label="Close">×</button>
                </header>
                <p className="task">{role.task}</p>
                <p>{offline ? "Not connected." : report || "No report on the selected signal."}</p>
              </div>
            ) : null}
          </div>
          <div className="legend">COMMANDER → VANTAGE → ATLAS → ORACLE → QUANT → SENTINEL → AEGIS</div>
        </section>
        <div className="split">
          <section className="card">
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <div>
                <div className="kicker">Paper outcomes</div>
                <OutcomeFigure desk={desk} offline={offline} />
              </div>
              <div className="stats">
                <div>MAX DD {drawdown(desk, offline)}</div>
                <div>OPEN {offline ? "—" : String(open.length)}</div>
              </div>
            </div>
            <EquityCurve desk={desk} offline={offline} />
            <Breakdown desk={desk} offline={offline} />
          </section>
          <Analysis signal={current} offline={offline} />
        </div>
        <section className="card">
          <div className="floor-head" style={{ padding: 0, background: "transparent", border: 0 }}>
            <h3 className="kicker" style={{ margin: 0 }}>Positions</h3>
            <span className="badge">{offline ? "NO FEED" : `${open.length} OPEN`}</span>
          </div>
          {offline ? <p className="empty">No feed connected.</p> : (
            <>
              <Group title="Pending" rows={pending} empty="No pending setups." selected={current?.short_id ?? ""} onPick={setSelectedSignal} />
              <Group title="Open" rows={open} empty="No open positions." selected={current?.short_id ?? ""} onPick={setSelectedSignal} />
              <Group title="Closed" rows={closed} empty="No closed outcomes." selected={current?.short_id ?? ""} onPick={setSelectedSignal} />
              <Group title="Ended" rows={ended} empty="No expired or invalidated signals." selected={current?.short_id ?? ""} onPick={setSelectedSignal} />
            </>
          )}
        </section>
        <section className="floor">
          <div className="panel-head">
            <span style={{ color: "#fbbf24" }}>DESK RULES · EVENT STREAM</span>
            <button className="readonly" onClick={() => setRulesOpen(true)}>View rules</button>
          </div>
          <div className="terminal">
            <div className="rules"><Rules desk={desk} offline={offline} /></div>
            <div className="log">
              <div className="section-label"><span>desk.log</span><span>{offline || !desk ? "no feed" : `${logLines(desk).length} events`}</span></div>
              {offline || !desk ? <p className="empty">No feed connected.</p> : logLines(desk).length === 0 ? <p className="empty">No events on the desk API.</p> : (
                <ul>{logLines(desk).map((line) => <li key={line.id}><span>{line.label}</span><span>{line.text}</span></li>)}</ul>
              )}
            </div>
          </div>
        </section>
        <p className="foot">Reference levels from the desk API. This page cannot place an order.</p>
      </main>
      {rulesOpen ? (
        <div className="modal" onClick={() => setRulesOpen(false)}>
          <div className="sheet" onClick={(event) => event.stopPropagation()}>
            <div className="section-label"><span>Rules from the desk API</span><button onClick={() => setRulesOpen(false)}>Close</button></div>
            <Rules desk={desk} offline={offline} />
          </div>
        </div>
      ) : null}
    </>
  );
}

function Equity({ desk, offline }: { desk: Desk | null; offline: boolean }) {
  if (offline || !desk) return <div className="equity"><small>EQUITY</small><strong>No feed</strong></div>;
  if (desk.performance.count === 0) return <div className="equity"><small>PAPER</small><strong>No closes</strong></div>;
  return <div className="equity"><small>EXPECTANCY</small><strong>{desk.performance.expectancy.toFixed(2)}R</strong></div>;
}

function OutcomeFigure({ desk, offline }: { desk: Desk | null; offline: boolean }) {
  if (offline || !desk) return <p className="figure">No feed</p>;
  if (desk.performance.count === 0) return <p className="figure" style={{ fontSize: "1.1rem" }}>No closed outcomes</p>;
  const wins = Math.round(desk.performance.win_rate * desk.performance.count);
  return (
    <>
      <p className="figure">{formatR(desk.performance.expectancy)}</p>
      <p className="muted">{wins} wins · {desk.performance.count - wins} losses · {formatPercent(desk.performance.win_rate)}</p>
    </>
  );
}

function EquityCurve({ desk, offline }: { desk: Desk | null; offline: boolean }) {
  if (offline || !desk) return <div className="curve">No feed connected.</div>;
  const points = desk.performance.equity_curve ?? [];
  if (points.length === 0) return <div className="curve">No closed paper outcomes yet.</div>;
  const values = points.map((point) => point.equity_r);
  const low = Math.min(...values, 0);
  const high = Math.max(...values, 0);
  const span = high - low || 1;
  const coords = values.map((value, index) => {
    const x = points.length === 1 ? 50 : (index / (points.length - 1)) * 100;
    const y = 100 - ((value - low) / span) * 100;
    return `${x},${y}`;
  }).join(" ");
  return (
    <div className="curve has-series" aria-label="Paper equity in R">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img">
        <polyline fill="none" stroke="#22d3ee" strokeWidth="2" points={coords} />
      </svg>
      <span>{formatR(values[values.length - 1] ?? 0)} realised</span>
    </div>
  );
}

function Breakdown({ desk, offline }: { desk: Desk | null; offline: boolean }) {
  if (offline || !desk) return null;
  const performance = desk.performance;
  const hasOpen = performance.partial_realised_r != null || performance.unrealised_r != null;
  if (performance.count === 0 && !hasOpen) return null;
  return (
    <div className="breakdown">
      {performance.count > 0 && <span>Profit factor {performance.profit_factor.toFixed(2)}</span>}
      {performance.count > 0 && <span>Average {formatR(performance.average_r)}</span>}
      <span>Realised {performance.realised_r === null ? "—" : formatR(performance.realised_r)}</span>
      <span>Partial {performance.partial_realised_r == null ? "—" : formatR(performance.partial_realised_r)}</span>
      <span>Unrealised {performance.unrealised_r === null ? "—" : formatR(performance.unrealised_r)}</span>
      {performance.by_symbol.map((row) => <span key={row.name}>{row.name} {row.count} · {formatR(row.average_r)}</span>)}
      {performance.by_timeframe.map((row) => <span key={`tf-${row.name}`}>{row.name} {row.count} · {formatPercent(row.win_rate)}</span>)}
    </div>
  );
}

function drawdown(desk: Desk | null, offline: boolean): string {
  if (offline || !desk || desk.performance.count === 0) return "—";
  return formatR(desk.performance.max_drawdown);
}

function Analysis({ signal, offline }: { signal: Signal | undefined; offline: boolean }) {
  return (
    <section className="card">
      <div className="kicker" style={{ color: "#f472b6" }}>Analysis</div>
      {offline ? <p className="empty">No feed connected.</p> : !signal ? <p className="empty">No setup analysed yet.</p> : (
        <div className="setup">
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <strong>{signal.symbol} <span className={signal.direction === "LONG" ? "long" : "short"}>{signal.direction}</span></strong>
            <span className="muted">{formatStamp(signal.created_at)}</span>
          </div>
          <p>{signal.rationale.decision || signal.rationale.bull || "No written rationale on this signal."}</p>
          <div className="levels">
            <div><small>ENTRY</small><span>{formatPrice(signal.entry.price)}</span></div>
            <div><small>STOP</small><span className="sl">{formatPrice(signal.stop_loss)}</span></div>
            <div><small>TARGET</small><span className="tp">{signal.take_profit[0] ? formatPrice(signal.take_profit[0].price) : "—"}</span></div>
          </div>
        </div>
      )}
      <div className="metrics">
        <div><small>PATH</small>{offline || !signal ? "—" : signal.agents.model_path}</div>
        <div><small>CONFIDENCE</small>{offline || !signal ? "—" : signal.confidence}</div>
        <div><small>R:R</small>{offline || !signal ? "—" : formatR(signal.risk_reward)}</div>
      </div>
    </section>
  );
}

function Group({ title, rows, empty, selected, onPick }: { title: string; rows: Signal[]; empty: string; selected: string; onPick: (id: string) => void }) {
  return (
    <div>
      <h3 className="kicker">{title} · {rows.length}</h3>
      {rows.length === 0 ? <p className="empty">{empty}</p> : rows.map((row) => (
        <button key={row.short_id} className={row.short_id === selected ? "pos active" : "pos"} onClick={() => onPick(row.short_id)}>
          <strong className={row.direction === "LONG" ? "long" : "short"}>{row.direction} {row.symbol}</strong>
          <span>{row.timeframe} · {row.status} · {row.entry.type} {formatPrice(row.entry.price)}</span>
          <span>Stop {formatPrice(row.stop_loss)} · {row.take_profit.map((target) => `${formatPrice(target.price)} (${target.r}R)`).join(" · ")}</span>
        </button>
      ))}
    </div>
  );
}

function Rules({ desk, offline }: { desk: Desk | null; offline: boolean }) {
  if (offline || !desk) return <p className="empty">No feed connected.</p>;
  const rows = Object.entries(desk.performance.edge.thresholds);
  if (rows.length === 0) return <p className="empty">No rule thresholds on this desk.</p>;
  return (
    <ul>
      {rows.map(([key, value]) => <li key={key}><span>{key}</span><span>{value}</span></li>)}
    </ul>
  );
}

function logLines(desk: Desk): { id: string; label: string; text: string }[] {
  const runs = desk.agents.map((run) => ({
    id: run.id,
    label: run.mode,
    text: `${run.status} · ${run.model_path} · ${run.tokens} tokens${run.error ? ` · ${run.error}` : ""}`,
  }));
  const signals = desk.signals.map((row) => ({
    id: row.short_id,
    label: row.symbol,
    text: `${row.direction} · ${row.status}`,
  }));
  return [...runs, ...signals];
}

function commanderReport(run: Desk["agents"][number] | undefined): string {
  if (!run) return "";
  return [run.mode, run.status, run.model_path, `${run.tokens} tokens`, run.error].filter((part) => part !== null && part !== "").join(" · ");
}

function findStep(run: Desk["agents"][number] | undefined, role: string): AgentStep | undefined {
  return run?.steps?.find((step) => step.agent.toLowerCase() === role);
}

function stepText(step: AgentStep | undefined): string {
  if (!step) return "";
  return [step.summary, step.error, step.provider].filter((part) => part).join(" · ");
}

function statusClass(label: string): string {
  if (label === "FAILED" || label === "REJECTED") return "status-failed";
  if (label === "DONE") return "status-done";
  if (label === "UNAVAILABLE" || label === "NO NEWS" || label === "RUNNING") return "status-wait";
  return "";
}

function seatStatus(role: string, offline: boolean, report: string, run: Desk["agents"][number] | undefined, signal: Signal | undefined): string {
  if (offline) return "OFFLINE";
  const step = findStep(run, role);
  if (role === "oracle" && (step?.status === "unavailable" || signal?.flags.news_status === "unavailable") && step?.status !== "completed") return "NO NEWS";
  if (step) return seatLabel(step.status, false);
  if (role === "commander" && run?.status) return seatLabel(run.status, false);
  return report ? "REPORT" : "IDLE";
}

function tickerRows(desk: Desk): { key: string; signalId: string; symbol: string; text: string }[] {
  const fromSignals = desk.signals.map((row) => ({
    key: row.short_id,
    signalId: row.short_id,
    symbol: row.symbol,
    text: `${row.direction} ${formatPrice(row.reference_price)}`,
  }));
  const seen = new Set(desk.signals.map((row) => row.symbol));
  const fromScreen = desk.screener.candidates.filter((row) => !seen.has(row.symbol)).map((row) => ({
    key: `screen-${row.symbol}`,
    signalId: "",
    symbol: row.symbol,
    text: candidateText(row),
  }));
  return [...fromSignals, ...fromScreen];
}

function candidateText(row: Candidate): string {
  return [row.direction, `score ${row.score.toFixed(1)}`].filter((part): part is string => Boolean(part)).join(" · ");
}

function roleReport(signal: Signal, role: string): string {
  const text = signal.rationale[role] ?? "";
  if (role === "aegis") return (text || signal.rationale.decision || "").trim();
  return text.trim();
}

createRoot(document.getElementById("root")!).render(<App />);
