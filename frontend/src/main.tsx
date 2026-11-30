import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { apiLabel, deskSocketUrl, loadDesk, loadSignal, setPaused } from "./api";
import { PriceChart } from "./Chart";
import type { Candle, Desk, Market, Signal } from "./types";
import { token } from "./types";
import "./styles.css";

type Page = "opportunities" | "screener" | "agents" | "performance" | "settings";

function App() {
  const [page, setPage] = useState<Page>("opportunities");
  const [desk, setDesk] = useState<Desk | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState("");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [market, setMarket] = useState<Market | "all">("all");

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
  const visible = signals.filter((row) => market === "all" || row.market === market);
  const current = visible.find((row) => row.short_id === selected) ?? visible.find((row) => row.symbol === "XAU/USD") ?? visible[0];

  useEffect(() => {
    if (!current) return;
    setSelected(current.short_id);
    loadSignal(current.short_id)
      .then((detail) => setCandles(detail.candles))
      .catch(() => setCandles([]));
  }, [current?.short_id]);

  return (
    <div className="app">
      <header id="nav">
        <div className="nav-row">
          <div className="nav-logo">
            <span className="nav-logo-mark" aria-hidden="true">
              <svg viewBox="0 0 16 16"><path d="M3 4 L8 12 L13 4" /></svg>
            </span>
            WARP<em>DESK</em>
          </div>
          <nav className="nav-links">
            {(["opportunities", "screener", "agents", "performance", "settings"] as Page[]).map((item) => (
              <button key={item} className={page === item ? "active" : ""} onClick={() => setPage(item)}>
                {item}
              </button>
            ))}
          </nav>
          <span className={desk?.paused ? "status-tag held" : "status-tag"}>
            <span className="status-dot" />
            read only
            <span className="div" />
            {desk?.paused ? "held" : apiLabel()}
          </span>
        </div>
      </header>
      <div className="wrap">
      {error ? <p className="banner">{error}</p> : null}
      {page === "opportunities" && desk ? (
        <main className="desk">
          <section className="panel">
            <p className="eyebrow">// opportunities</p>
            <div className="tabs">
              {(["all", "gold", "forex", "crypto"] as const).map((item) => (
                <button key={item} className={market === item ? "active" : ""} onClick={() => setMarket(item)}>{item}</button>
              ))}
            </div>
            {visible.map((row) => (
              <SignalButton key={row.short_id} row={row} active={row.short_id === current?.short_id} onPick={setSelected} />
            ))}
            {visible.length === 0 ? <p className="muted">No signals in this market.</p> : null}
          </section>
          {current ? (
            <>
              <section className="panel">
                <p className="eyebrow">// chart</p>
                <h2>{current.symbol} {current.timeframe}</h2>
                <PriceChart signal={current} candles={candles} />
                <p className="note">Entry, stop, and targets are reference levels from the data feed. This desk cannot place an order.</p>
              </section>
              <Rationale signal={current} />
            </>
          ) : (
            <section className="panel"><p className="muted">No published signals yet.</p></section>
          )}
        </main>
      ) : null}
      {page === "screener" && desk ? <Screener desk={desk} /> : null}
      {page === "agents" && desk ? <Agents desk={desk} /> : null}
      {page === "performance" && desk ? <Performance desk={desk} /> : null}
      {page === "settings" && desk ? <Settings desk={desk} onChange={setDesk} /> : null}
      </div>
    </div>
  );
}

function formatPrice(value: number): string {
  if (value >= 100) return value.toFixed(2);
  if (value >= 1) return value.toFixed(4);
  return value.toFixed(5);
}

function SignalButton({ row, active, onPick }: { row: Signal; active: boolean; onPick: (id: string) => void }) {
  return (
    <button className={active ? "card active" : "card"} onClick={() => onPick(row.short_id)}>
      <strong className={row.direction === "LONG" ? "long" : "short"}>{row.direction} {row.symbol}</strong>
      <small>{row.timeframe} · confidence {row.confidence} · R:R {row.risk_reward} · {row.status}</small>
    </button>
  );
}

function Rationale({ signal }: { signal: Signal }) {
  const votes = signal.agents.risk_votes;
  return (
    <aside className="panel">
      <p className="eyebrow">// rationale</p>
      <h2>#{signal.short_id}</h2>
      <p>{signal.direction} {signal.entry.type} {formatPrice(signal.entry.price)}</p>
      <p>Stop {formatPrice(signal.stop_loss)}</p>
      {signal.take_profit.map((target) => (
        <p key={target.price}>Target {formatPrice(target.price)} ({target.r}R)</p>
      ))}
      <p className="muted">model {signal.agents.model_path} · prefilter {signal.prefilter.score}</p>
      {Object.entries(signal.rationale).map(([key, value]) => (
        <p key={key}><strong>{key}.</strong> {value}</p>
      ))}
      <p className="muted">votes {Object.entries(votes).map(([name, vote]) => `${name} ${vote}`).join(", ")}</p>
    </aside>
  );
}

function Screener({ desk }: { desk: Desk }) {
  const [market, setMarket] = useState<Market>("gold");
  const rows = desk.screener.candidates.filter((row) => row.market === market);
  return (
    <section className="page">
      <p className="eyebrow">// screener</p>
      <div className="tabs">
        {(["gold", "forex", "crypto"] as Market[]).map((item) => (
          <button key={item} className={market === item ? "active" : ""} onClick={() => setMarket(item)}>{item}</button>
        ))}
      </div>
      <table>
        <thead><tr><th>Symbol</th><th>Bias</th><th>Score</th><th>Selected</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.symbol}><td>{row.symbol}</td><td>{row.direction ?? "—"}</td><td>{row.score.toFixed(1)}</td><td>{row.selected ? "yes" : ""}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Agents({ desk }: { desk: Desk }) {
  return (
    <section className="page">
      <p className="eyebrow">// agents</p>
      <table>
        <thead><tr><th>Run</th><th>Mode</th><th>Path</th><th>Status</th><th>Tokens</th></tr></thead>
        <tbody>
          {desk.agents.map((row) => (
            <tr key={row.id}><td>{row.id.slice(0, 8)}</td><td>{row.mode}</td><td>{row.model_path}</td><td>{row.status}</td><td>{row.tokens}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="note">The model proposes a setup. The validator decides whether it can be published. Neither can send an order.</p>
    </section>
  );
}

function Performance({ desk }: { desk: Desk }) {
  const stats = desk.performance;
  const edge = stats.edge;
  return (
    <section className="page">
      <p className="eyebrow">// performance</p>
      <p>Closed {stats.count} · win rate {(stats.win_rate * 100).toFixed(1)}% · expectancy {stats.expectancy.toFixed(2)}R</p>
      <p>Profit factor {stats.profit_factor.toFixed(2)} · max drawdown {stats.max_drawdown.toFixed(2)}R</p>
      <p>Edge gate {edge.pass ? "pass" : "not passed"} · sample {edge.closed} / {edge.thresholds.min_closed}</p>
      {edge.reasons.length ? <p className="muted">Reasons: {edge.reasons.join(", ")}</p> : null}
      <p className="note">These thresholds were registered before the soak. Confidence is a rank, not a win probability.</p>
    </section>
  );
}

function Settings({ desk, onChange }: { desk: Desk; onChange: (desk: Desk) => void }) {
  const [message, setMessage] = useState("");
  const toggle = async () => {
    try {
      await setPaused(!desk.paused);
      const next = await loadDesk();
      onChange(next);
      setMessage(next.paused ? "Publication is paused. Cycles still run." : "Publication resumed.");
    } catch (reason: unknown) {
      setMessage(reason instanceof Error ? reason.message : "pause unavailable");
    }
  };
  if (!token) {
    return (
      <section className="page">
        <p className="eyebrow">// settings</p>
        <p className="note">This public desk only reads published levels. Pause and resume stay on the operator API.</p>
      </section>
    );
  }
  return (
    <section className="page">
      <p className="eyebrow">// settings</p>
      <button className="action" onClick={() => void toggle()}>{desk.paused ? "Resume publication" : "Pause publication"}</button>
      <p>{message}</p>
      <p className="note">Pause stores new signals as HELD. It does not cancel a broker order, because this build does not place one.</p>
    </section>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
