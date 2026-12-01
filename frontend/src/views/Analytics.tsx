import { useEffect, useRef } from "react";
import { Badge, Card, Kpi, Tbl } from "../components";
import { drawSeries } from "../lib/canvas";
import type { Ctx } from "../lib/ctx";
import { f } from "../lib/format";

export function Analytics({ c }: { c: Ctx }) {
  const { desk } = c;
  const k = desk.counts;
  const cv = useRef<HTMLCanvasElement>(null);
  const rrs = [...desk.decisions].reverse().map((d) => d.risk_reward?.[0]).filter((v): v is number => typeof v === "number");
  const pub = desk.signals.filter((s) => s.published_at && s.risk_reward?.length);
  const avgRR = pub.length ? pub.reduce((a, s) => a + (s.risk_reward?.[0] ?? 0), 0) / pub.length : null;
  const rejected = desk.analytics.by_state.find((s) => s.state === "REJECTED")?.n ?? 0;
  const minRR = Number(desk.policy.min_rr);
  useEffect(() => {
    drawSeries(cv.current, rrs, rrs.length ? `LAST R:R ${f(rrs[rrs.length - 1])} · MIN ${f(minRR)}` : "", "No risk decisions recorded yet", minRR);
  });
  return (
    <>
      <div className="card" style={{ borderColor: "#f59e0b88", background: "linear-gradient(180deg,#261a0c,#141013)" }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <b style={{ color: "#fbbf24" }}>STATISTICAL SAMPLE SIZE NOTICE · n = {k.published_total} PUBLISHED SIGNALS</b>
            <p className="mu" style={{ margin: "4px 0 0", fontSize: 12 }}>
              Below n = 100 published signals, hit-rate and expectancy are not statistically significant. Outcome tracking (ACTIVE/CLOSED) is deferred, so no
              win rate is shown. AI confidence scores are uncalibrated model scores, not win probabilities.
            </p>
          </div>
          <Badge c="warn">SAMPLE n = {k.published_total}</Badge>
        </div>
      </div>
      <div className="grid k-grid" style={{ marginBottom: 12 }}>
        <Kpi l="Published / Rejected" v={`${k.published_total}P / ${rejected}R`} s={`${k.signals_total} signals analysed`} />
        <Kpi l="Avg Backend R:R" v={avgRR !== null ? `${f(avgRR)}R` : "—"} s="Published signals only" c={avgRR !== null ? "up" : ""} />
        <Kpi l="Risk Approval Rate" v={k.decisions_total ? `${f((k.decisions_approved / k.decisions_total) * 100, 1)}%` : "—"} s="Approved / risk decisions" />
        <Kpi l="Screen Pass Rate" v={k.candidates_total ? `${f((k.candidates_passed / k.candidates_total) * 100, 1)}%` : "—"} s={`Score ≥ ${desk.policy.screen_threshold}`} />
      </div>
      <div className="grid two-grid">
        <Card t="Backend R:R per Risk Decision">
          <canvas ref={cv} />
        </Card>
        <Card t="Performance by Instrument">
          <Tbl h={["Symbol", "Signals (n)", "Published", "Rejected", "Avg R:R", "Avg Conf"]}>
            {desk.analytics.by_symbol.map((v) => (
              <tr key={v.symbol}>
                <td>
                  <b>{v.symbol}</b>
                </td>
                <td>{v.signals}</td>
                <td className={v.published ? "up" : ""}>{v.published}</td>
                <td className={v.rejected ? "dn" : ""}>{v.rejected}</td>
                <td>{v.avg_rr !== null ? `${f(v.avg_rr)}R` : "—"}</td>
                <td>{v.avg_conf ?? "—"}</td>
              </tr>
            ))}
          </Tbl>
        </Card>
      </div>
    </>
  );
}
