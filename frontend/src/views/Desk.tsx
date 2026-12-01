import { useEffect, useRef, useState } from "react";
import { Badge, Tbl, Timeline } from "../components";
import { getJson } from "../lib/api";
import { drawCandles, drawFloor, drawSeries, type Level, type Station, type StationState } from "../lib/canvas";
import { agentState, type Ctx } from "../lib/ctx";
import { decimals, entryMid, f, px, short, stateCol, TERMINAL } from "../lib/format";
import { STATIONS } from "../lib/stations";
import type { Desk as DeskT } from "../lib/types";
import { timelineRows } from "./Overview";

export function stationState(desk: DeskT, s: Station): StationState {
  if (s.ag) {
    const a = agentState(desk, s.n);
    return { st: a.st, txt: a.txt, at: a.at };
  }
  if (s.n === "RISK ENGINE") {
    const d = desk.decisions[0];
    const validating = desk.signals.some((g) => g.state === "VALIDATING");
    return {
      st: validating ? "RUNNING" : d ? (d.verdict === "APPROVED" ? "DONE" : "IDLE") : "IDLE",
      txt: d ? (d.verdict === "APPROVED" ? `Approved ${d.instrument}` : `Rejected ${d.instrument}: ${d.reason_codes[0] ?? ""}`) : "All deterministic rules armed",
      at: d ? new Date(d.decided_at).getTime() : undefined,
    };
  }
  return { st: "IDLE", txt: "Phase 2 · no paper orders (signals only)" };
}

export function Desk({ c }: { c: Ctx }) {
  const { desk, sym } = c;
  const fl = useRef<HTMLCanvasElement>(null);
  const eq = useRef<HTMLCanvasElement>(null);
  const ch = useRef<HTMLCanvasElement>(null);
  const [bars, setBars] = useState<{ sym: string; candles: number[][] } | null>(null);
  const dp = decimals(desk, sym);
  const m = desk.markets.find((x) => x.symbol === sym);
  const last = m?.snapshot?.last_price ?? null;
  const active = desk.signals.filter((s) => s.state === "PUBLISHED" || s.state === "ACTIVE");
  const recent = desk.signals.filter((s) => TERMINAL.includes(s.state)).slice(0, 5);
  const levelSig = desk.signals.find((z) => z.instrument === sym && z.entry_low !== null && !TERMINAL.includes(z.state));
  const sg = c.sel;
  const aegis = agentState(desk, "AEGIS");
  const rec = aegis.run?.recommendation ?? "—";
  const k = desk.counts;

  useEffect(() => {
    let live = true;
    getJson<{ candles: [string, number, number, number, number][] }>(`/api/v1/candles/${sym}?limit=80`)
      .then((r) => live && setBars({ sym, candles: r.candles.map((x) => [x[1], x[2], x[3], x[4]]) }))
      .catch(() => live && setBars({ sym, candles: [] }));
    return () => {
      live = false;
    };
  }, [sym, desk.generated_at]);

  useEffect(() => {
    let raf = 0;
    let lf = 0;
    const loop = (ts: number) => {
      if (ts - lf > 60) {
        lf = ts;
        drawFloor(
          fl.current,
          {
            sym,
            bars: desk.sparks,
            symbols: desk.markets.map((x) => x.symbol),
            stations: STATIONS,
            state: (s) => stationState(desk, s),
            headline: `WARP FLOOR · ${active.length} ACTIVE · ${desk.kill_switch?.enabled ? "KILL SWITCH ON" : "READY"}`,
          },
          ts,
        );
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [desk, sym, active.length]);

  useEffect(() => {
    const pts = desk.activity.reduce<number[]>((acc, a) => [...acc, (acc.at(-1) ?? 0) + a.decisions], []);
    drawSeries(eq.current, pts, `RISK DECISIONS 24H ${pts.at(-1) ?? 0}`, "No risk decisions in the last 24h");
    const lv: Level[] = [];
    if (last !== null) lv.push({ t: m?.snapshot?.bid != null ? "BID" : "LAST", v: m?.snapshot?.bid ?? last, k: "#64748b" });
    if (levelSig) {
      const e = entryMid(levelSig);
      if (e !== null) lv.push({ t: "ENTRY", v: e, k: "#22d3ee" });
      if (levelSig.stop_loss !== null) lv.push({ t: "SL", v: levelSig.stop_loss, k: "#f43f5e" });
      if (levelSig.take_profits?.length) lv.push({ t: "TP", v: levelSig.take_profits[0], k: "#10b981" });
    }
    drawCandles(ch.current, bars?.sym === sym ? bars.candles : [], lv, dp);
  });

  const policy = desk.policy;
  const rules = `POLICY = {  # ${policy.version} · enforced server-side
  "universe":        [${desk.markets.map((x) => `"${x.symbol}"`).join(", ")}],
  "min_rr_ratio":    ${f(Number(policy.min_rr))},
  "stop_atr":        "${policy.stop_min_atr}–${policy.stop_max_atr} ATR",
  "max_spread":      "${policy.max_spread_atr} × ATR",
  "max_active":      ${policy.max_active},
  "max_daily":       ${policy.max_daily},
  "max_correlated":  ${policy.max_correlated},
  "min_confidence":  ${policy.min_confidence},
  "max_data_age_s":  ${policy.max_data_age_s},
  "live_execution":  False  # Hard-disabled
}`;

  return (
    <>
      <div className="card">
        <div className="card-hd">
          <h3>W.A.R.P AI Trading Floor · Live Operations</h3>
          <small>OPERATIONAL · H1 · {new Date(c.now).toISOString().substring(11, 19)} UTC</small>
        </div>
        <div className="row">
          <button className="btn sm" onClick={c.scan}>
            ▶ Run Scan Now
          </button>
          <button className="btn sm" onClick={() => c.go("risk")}>
            Risk Policy
          </button>
          <button className="btn sm" onClick={() => c.go("settings")}>
            Universe Setup
          </button>
          <Badge c="paper">SIGNALS ONLY DESK · NO BROKER CONNECTION</Badge>
        </div>
        <div className="ticker">
          <div className="ticker-track">
            {[0, 1].map((rep) =>
              desk.markets.map((x) => (
                <span className="ticker-item" key={`${rep}-${x.symbol}`}>
                  {x.symbol} <b>{px(desk, x.symbol, x.snapshot?.last_price)}</b>{" "}
                  <span className="mu">({x.snapshot?.spread != null ? px(desk, x.symbol, x.snapshot.spread) : "n/a"})</span>
                </span>
              )),
            )}
          </div>
        </div>
        <canvas id="fl" ref={fl} />
      </div>

      <div className="grid station-grid" style={{ marginBottom: 12 }}>
        {STATIONS.map((s) => {
          const z = stationState(desk, s);
          return (
            <div className={`station-card ${z.st === "RUNNING" ? "run" : ""}`} style={{ "--c": s.c } as React.CSSProperties} key={s.n}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b>{s.n}</b>
                <span className="badge" style={{ padding: "2px 5px", fontSize: 9.5 }}>
                  {s.tag}
                </span>
              </div>
              <small className="mu" style={{ display: "block", fontSize: 11 }}>
                {s.role}
              </small>
              <div className="mono mu" style={{ fontSize: 10, marginTop: 4 }}>
                <i className={`led ${z.st}`} />
                {z.st}
              </div>
              <p>{z.txt || "—"}</p>
            </div>
          );
        })}
      </div>

      <div className="grid two-grid">
        <div className="card">
          <div className="card-hd">
            <h3>Signal Output & Session Stats</h3>
            <small>Live from Postgres</small>
          </div>
          <div className="kpi" style={{ border: "none", padding: "2px 0", background: "transparent" }}>
            <span className="kpi-lbl">PUBLISHED SIGNALS TODAY</span>
            <span className="kpi-val up" style={{ fontSize: 26 }}>
              {k.published_today}
            </span>
            <span className="kpi-sub">
              Candidates {k.candidates_today} · Decisions {k.decisions_total} · Outbox pending {k.outbox_pending}
            </span>
          </div>
          <canvas ref={eq} style={{ height: 155, marginTop: 10 }} />
        </div>
        <div className="card">
          <div className="card-hd">
            <h3>AEGIS Proposal & Risk Gate</h3>
            <small>AI proposes · Risk validates</small>
          </div>
          <div className="grid k-grid" style={{ marginBottom: 8 }}>
            <div className="kpi">
              <span className="kpi-lbl">AEGIS CALL</span>
              <span className="kpi-val" style={{ color: rec === "LONG" || rec === "SHORT" ? "var(--green)" : rec === "WAIT" ? "var(--amber)" : "var(--muted)" }}>
                {rec}
              </span>
            </div>
            <div className="kpi">
              <span className="kpi-lbl">CANDIDATE SCORE</span>
              <span className="kpi-val">{sg?.score ?? "—"}</span>
            </div>
            <div className="kpi">
              <span className="kpi-lbl">INSTRUMENT</span>
              <span className="kpi-val" style={{ fontSize: 15 }}>
                {sg ? `${sg.instrument} ${sg.side ?? ""}` : "—"}
              </span>
            </div>
          </div>
          <p className="mu" style={{ margin: 0, fontSize: 12 }}>
            {sg ? (
              <>
                <b>{short(sg.signal_id)}</b> [{sg.state}] ·{" "}
              </>
            ) : null}
            {aegis.txt}
          </p>
        </div>
      </div>

      <div className="card">
        <div className="card-hd">
          <h3>
            {sym} · H1 · {m?.snapshot?.bid != null ? `Bid ${px(desk, sym, m.snapshot.bid)} / Ask ${px(desk, sym, m.snapshot.ask)}` : `Last ${px(desk, sym, last)}`}
          </h3>
          <small>Entry / SL / TP overlay</small>
        </div>
        <div className="row" style={{ marginBottom: 10 }}>
          {desk.markets.map((x) => (
            <button
              key={x.symbol}
              className="btn sm"
              onClick={() => c.setSym(x.symbol)}
              style={x.symbol === sym ? { borderColor: "var(--cyan)", color: "#fff" } : { opacity: 0.6 }}
            >
              {x.symbol}
            </button>
          ))}
        </div>
        <canvas ref={ch} />
      </div>

      <div className="grid two-grid">
        <div className="card">
          <div className="card-hd">
            <h3>desk_policy.py</h3>
            <small>Immutable server-side guardrails</small>
          </div>
          <pre className="rules">{rules}</pre>
        </div>
        <div className="card">
          <div className="card-hd">
            <h3>desk_audit.log</h3>
            <small>Correlation & state trail</small>
          </div>
          <Timeline rows={timelineRows(desk, 18)} max={220} />
        </div>
      </div>

      <div className="card">
        <div className="card-hd">
          <h3>Published Signals & Recent Lifecycle Outcomes</h3>
          <small>Signals only · no positions are opened</small>
        </div>
        <div className="mono mu" style={{ fontSize: 10.5, marginBottom: 4 }}>
          ACTIVE PUBLISHED SIGNALS ({active.length})
        </div>
        <Tbl h={["Symbol", "Dir", "Entry Zone", "SL", "TP", "R:R", "Conf", "Valid Until", "Action"]}>
          {active.map((p) => (
            <tr key={p.signal_id}>
              <td>
                <b>{p.instrument}</b>
              </td>
              <td className={p.side === "LONG" ? "up" : "dn"}>{p.side}</td>
              <td>
                {px(desk, p.instrument, p.entry_low)}–{px(desk, p.instrument, p.entry_high)}
              </td>
              <td>{px(desk, p.instrument, p.stop_loss)}</td>
              <td>{px(desk, p.instrument, p.take_profits?.[0])}</td>
              <td>{p.risk_reward?.[0] != null ? f(p.risk_reward[0]) : "—"}</td>
              <td>{p.confidence_score ?? "—"}</td>
              <td>{p.valid_until ? new Date(p.valid_until).toISOString().substring(11, 16) : "—"}</td>
              <td>
                <button className="btn sm" onClick={() => (c.select(p.signal_id), c.go("signals"))}>
                  Inspect
                </button>
              </td>
            </tr>
          ))}
        </Tbl>
        <div className="mono mu" style={{ fontSize: 10.5, margin: "10px 0 4px" }}>
          RECENT TERMINAL LIFECYCLE
        </div>
        <Tbl h={["Time", "Symbol", "Dir", "Backend R:R", "State", "Score", "Origin"]}>
          {recent.map((l) => (
            <tr key={l.signal_id}>
              <td>{new Date(l.updated_at).toISOString().substring(11, 19)}</td>
              <td>
                <b>{l.instrument}</b>
              </td>
              <td>{l.side ?? "—"}</td>
              <td>{l.risk_reward?.[0] != null ? f(l.risk_reward[0]) : "—"}</td>
              <td>
                <Badge c={stateCol(l.state)}>{l.state}</Badge>
              </td>
              <td>{l.score ?? "—"}</td>
              <td>
                <Badge c="info">PIPELINE</Badge>
              </td>
            </tr>
          ))}
        </Tbl>
      </div>
    </>
  );
}
