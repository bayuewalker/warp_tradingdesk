import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { apiLabel, deskSocketUrl, loadDesk, loadSignal } from "./api";
import { formatClock } from "./format";
import {
  feedOf,
  navCount,
  preferredSignal,
  providersSeen,
  runningCount,
  VIEWS,
  type ViewId,
} from "./model";
import type { Candle, Desk } from "./types";
import { token } from "./types";
import { DeskScreen, Ticker } from "./views";
import "./styles.css";

function App() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [booted, setBooted] = useState(false);
  const [error, setError] = useState("");
  const [view, setView] = useState<ViewId>("overview");
  const [selectedSignal, setSelectedSignal] = useState("");
  const [runId, setRunId] = useState("");
  const [stationId, setStationId] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [candleId, setCandleId] = useState("");
  const [candleState, setCandleState] = useState<"idle" | "loading" | "ready" | "missing">("idle");
  const clock = useClock();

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
        })
        .finally(() => {
          if (!stop) setBooted(true);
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
        if (!stop && Array.isArray(next.signals)) {
          setDesk(next);
          setBooted(true);
          setError("");
        }
      };
    }
    return () => {
      stop = true;
      window.clearInterval(timer);
      socket?.close();
    };
  }, []);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [view]);

  const feed = feedOf(booted, desk);
  const signal = desk ? preferredSignal(desk.signals, selectedSignal) : undefined;
  const run = (runId && desk?.agents.find((item) => item.id === runId)) || desk?.agents[0];
  const seen = providersSeen(run);
  const shownCandles = candleState === "ready" && candleId === signal?.short_id ? candles : [];
  const shownCandleState = candleState === "ready" && candleId !== signal?.short_id ? "loading" : candleState;

  useEffect(() => {
    if (!signal) {
      setCandles([]);
      setCandleId("");
      setCandleState("idle");
      return;
    }
    let stop = false;
    const shortId = signal.short_id;
    setCandleState("loading");
    loadSignal(shortId)
      .then((detail) => {
        if (stop) return;
        const next = Array.isArray(detail.candles) ? detail.candles : [];
        setCandles(next);
        setCandleId(shortId);
        setCandleState(next.length >= 2 ? "ready" : "missing");
      })
      .catch(() => {
        if (!stop) {
          setCandles([]);
          setCandleState("missing");
        }
      });
    return () => {
      stop = true;
    };
  }, [signal?.short_id]);

  return (
    <>
      <div className="sticky-head">
        <header className="topbar">
          <div className="topbar-inner">
            <div className="brand">
              <div className="brand-mark" aria-hidden="true">W</div>
              <div>
                <div className="brand-title">W.A.R.P <span className="accent">TRADING DESK</span></div>
                <div className="brand-sub">AUTONOMOUS INTELLIGENCE · BLUEPRINT v1.0</div>
              </div>
            </div>
            <div className="status-cluster">
              <span className="badge paper"><span className={feed === "live" && !desk?.paused ? "dot pulse" : "dot"} />PAPER MODE</span>
              <span className="badge locked desk-lock">LIVE EXECUTION DISABLED</span>
              <span className="badge locked desk-lock-short">READ ONLY</span>
              <span className="badge mono">{clock}</span>
              <span className={feed === "offline" || desk?.paused ? "badge warn" : "badge ok"}>
                {feed === "loading" ? "LOADING" : feed === "offline" ? "UNSET" : desk?.paused ? "HELD" : "NOT PAUSED"}
              </span>
            </div>
          </div>
        </header>
        <div className="nav-wrap">
          <nav aria-label="Primary">
            {VIEWS.map(([id, label]) => {
              const count = navCount(id, desk, run);
              return (
                <button key={id} type="button" className={view === id ? "on" : ""} aria-current={view === id ? "page" : undefined} onClick={() => setView(id)}>
                  {label}
                  {count > 0 ? <span className="pill-cnt">{count}</span> : null}
                </button>
              );
            })}
          </nav>
        </div>
      </div>
      <main className="wrap">
        {error ? <p className="banner" role="status">{error}</p> : null}
        {view === "desk" ? null : <Ticker desk={feed === "live" ? desk : null} signalId={signal?.short_id ?? ""} onSelectSignal={setSelectedSignal} quietEmpty />}
        <DeskScreen
          view={view}
          feed={feed}
          desk={desk}
          signal={signal}
          candles={shownCandles}
          candleState={shownCandleState}
          run={run}
          stationId={stationId}
          statusFilter={statusFilter}
          onView={setView}
          onSelectSignal={setSelectedSignal}
          onSelectRun={setRunId}
          onSelectStation={setStationId}
          onFilter={setStatusFilter}
        />
      </main>
      <footer className="foot">
        <div className="foot-group">
          <span>NVIDIA {seen.nvidia ? <b className="up">latest run</b> : <b className="mu">—</b>}</span>
          <span>OPENROUTER {seen.openrouter ? <b className="up">latest run</b> : <b className="mu">—</b>}</span>
          {seen.stub ? <span>STUB <b className="wait">latest run</b></span> : null}
          <span>RUNS <b>{feed === "live" ? runningCount(run) : "—"}</b></span>
          <span>OUTBOX <b className="mu">not on feed</b></span>
        </div>
        <div className="foot-group">
          <span>PAUSED {feed === "live" ? (desk?.paused ? <b className="dn">HELD</b> : <b>off</b>) : <b className="mu">—</b>}</span>
          <span className="paper-note">PAPER LEDGER ONLY · NO ORDER TICKET</span>
          <span>{feed === "live" ? apiLabel() : "feed unset"}</span>
        </div>
      </footer>
    </>
  );
}

function useClock(): string {
  const [clock, setClock] = useState(() => formatClock(new Date()));
  useEffect(() => {
    const timer = window.setInterval(() => setClock(formatClock(new Date())), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return clock;
}

createRoot(document.getElementById("root")!).render(<App />);
