import { useEffect, useRef } from "react";
import { Card, Kpi, Stepper, Timeline } from "../components";
import { drawSeries } from "../lib/canvas";
import type { Ctx } from "../lib/ctx";
import { f, freshness, short } from "../lib/format";
import type { Desk } from "../lib/types";

export function timelineRows(desk: Desk, n: number) {
  return desk.timeline.slice(0, n).map((t, i) => ({
    key: `${t.ts}-${i}`,
    ts: t.ts,
    body:
      t.kind === "signal" ? (
        <>
          [{t.actor}] <b>{t.symbol}</b> {t.from_state} → <b>{t.to_state}</b> · {t.message}
        </>
      ) : (
        <>
          [AUDIT] {t.actor} · {t.message}
        </>
      ),
  }));
}

export function providerRoute(desk: Desk): { v: string; s: string; c: string } {
  const pc = desk.provider_config;
  const nv = desk.providers.find((p) => p.provider === "NVIDIA");
  const nvOk = pc.primary.configured && (!nv || nv.failures < nv.calls || nv.calls === 0);
  if (nvOk) return { v: "NVIDIA NIM", s: "Primary active", c: "up" };
  if (pc.fallback.configured) return { v: "OpenRouter", s: "Backup active", c: "" };
  return { v: "DOWN", s: "Fail-closed", c: "dn" };
}

export function Overview({ c }: { c: Ctx }) {
  const { desk } = c;
  const k = desk.counts;
  const eq = useRef<HTMLCanvasElement>(null);
  const stale = desk.markets.filter((m) => freshness(m).stale).length;
  const queued = desk.queue.filter((q) => q.status === "QUEUED" || q.status === "RUNNING").reduce((a, q) => a + q.n, 0);
  const route = providerRoute(desk);
  const s = c.sel;
  const pts = desk.activity.reduce<number[]>((acc, a) => [...acc, (acc.at(-1) ?? 0) + a.candidates], []);
  useEffect(() => {
    drawSeries(eq.current, pts, `CANDIDATES 24H ${pts.at(-1) ?? 0}`, "No candidate events in the last 24h");
  });
  return (
    <>
      <div className="grid k-grid" style={{ marginBottom: 12 }}>
        <Kpi l="Published Today" v={`${k.published_today} / ${desk.policy.max_daily}`} s={`${k.published_total} published all-time`} />
        <Kpi l="Candidates Today" v={k.candidates_today} s={`${k.candidates_passed} passed gate · ${k.candidates_total} total`} />
        <Kpi l="Active Signals" v={`${k.signals_active} / ${desk.policy.max_active}`} s="Published + active lifecycle" />
        <Kpi
          l="Risk Approval"
          v={k.decisions_total ? `${f((k.decisions_approved / k.decisions_total) * 100, 0)}%` : "—"}
          s={`${k.decisions_approved} approved / ${k.decisions_total} decisions`}
        />
        <Kpi l="Scanner Freshness" v={stale ? `${stale} STALE` : "FRESH"} s={`${desk.markets.length} canonical instruments`} c={stale ? "dn" : "up"} />
        <Kpi l="Queue Depth" v={queued + k.outbox_pending} s="Queued jobs + pending outbox" />
        <Kpi l="Provider Route" v={route.v} s={route.s} c={route.c} />
        <Kpi l="Signal Sample (n)" v={k.published_total} s={k.published_total < 100 ? "n < 100 · uncalibrated" : "Calibrated threshold"} />
      </div>
      <Card t="Live Signal Lifecycle Pipeline" r={s ? `Run ${short(s.signal_id)} · ${s.state}` : "Idle"}>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
          <span className="mono" style={{ fontSize: 12, color: "#fff" }}>
            {s ? (
              <>
                {short(s.signal_id)} · <b>{s.instrument}</b> {s.side ?? "—"} ({s.entry_type ?? "PENDING"})
              </>
            ) : (
              "No active signal selected"
            )}
          </span>
          <div className="row">
            <button className="btn sm" onClick={c.scan}>
              ▶ Trigger Scan
            </button>
            {s ? (
              <button className="btn sm" onClick={() => c.go("signals")}>
                Inspect Signal
              </button>
            ) : null}
          </div>
        </div>
        {s ? <Stepper st={s.state} /> : <span className="mu">Awaiting candidate event above score ≥ {desk.policy.screen_threshold}…</span>}
      </Card>
      <div className="grid two-grid">
        <Card t="Signal Activity Curve (24h)" r="Cumulative screened candidates per hour">
          <canvas ref={eq} />
        </Card>
        <Card t="Structured Event Timeline" r="Canonical state transitions">
          <Timeline rows={timelineRows(desk, 32)} />
        </Card>
      </div>
    </>
  );
}
