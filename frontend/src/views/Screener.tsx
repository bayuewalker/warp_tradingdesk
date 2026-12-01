import { Badge, Card, Tbl } from "../components";
import { SIM_ONLY } from "../lib/stations";
import type { Ctx } from "../lib/ctx";
import { freshness, px, short } from "../lib/format";

export function Screener({ c }: { c: Ctx }) {
  const { desk } = c;
  const passed = desk.candidates.filter((e) => e.gate === "PASSED").length;
  return (
    <>
      <Card t="Canonical Market Universe & Watchlist" r={`${desk.markets.length} configured instruments · >180s marked stale`}>
        <Tbl h={["Symbol", "Class", "Bid", "Ask", "Spread", "Cap", "ATR", "Freshness", "Scan", "Last Candidate"]}>
          {desk.markets.map((m) => {
            const s = m.snapshot;
            const e = desk.candidates.find((z) => z.symbol === m.symbol);
            const fr = freshness(m);
            const cap = s?.atr ? s.atr * m.max_spread_atr : null;
            const spHigh = s?.spread != null && cap !== null && s.spread > cap;
            return (
              <tr key={m.symbol}>
                <td>
                  <b>{m.symbol}</b>
                </td>
                <td>
                  <Badge>{m.market}</Badge>
                </td>
                <td>{s?.bid != null ? px(desk, m.symbol, s.bid) : s ? <span title="Last trade (venue publishes no bid)">{px(desk, m.symbol, s.last_price)}</span> : "—"}</td>
                <td>{s?.ask != null ? px(desk, m.symbol, s.ask) : <span className="mu">—</span>}</td>
                <td className={spHigh ? "dn" : ""}>{s?.spread != null ? px(desk, m.symbol, s.spread) : <span className="mu">n/a</span>}</td>
                <td className="mu">{px(desk, m.symbol, cap)}</td>
                <td className="mu">{px(desk, m.symbol, s?.atr)}</td>
                <td>
                  <Badge c={fr.cls}>{fr.label}</Badge>
                </td>
                <td>
                  <input type="checkbox" checked readOnly disabled aria-label={`Scan enabled for ${m.symbol}`} title="Universe is fixed by the symbol registry (ADR-009)" />
                </td>
                <td>
                  {e ? (
                    <>
                      {e.direction_hint} · {e.setup ?? "—"} (<b>{e.score ?? "—"}</b>)
                    </>
                  ) : (
                    <span className="mu">—</span>
                  )}
                </td>
              </tr>
            );
          })}
        </Tbl>
      </Card>
      <Card t="Ingress & Candidate Screening Gate" r={`Threshold: score ≥ ${desk.policy.screen_threshold} · Passed: ${passed} of ${desk.candidates.length}`}>
        <div className="row" style={{ marginBottom: 10 }}>
          <select aria-label="Select symbol for webhook simulation" disabled title={SIM_ONLY}>
            {desk.markets.map((m) => (
              <option key={m.symbol}>{m.symbol}</option>
            ))}
          </select>
          <button className="btn" disabled title={SIM_ONLY}>
            Simulate TradingView Webhook
          </button>
          <button className="btn" disabled title={SIM_ONLY}>
            Test Idempotent Duplicate
          </button>
          <button className="btn" disabled title={SIM_ONLY}>
            Inject XAUUSD Stale Feed
          </button>
        </div>
        <Tbl h={["Event ID", "Source", "Symbol", "TF", "Bias", "Setup Candidate", "Received", "Score", "Gate Status", "Action"]}>
          {desk.candidates.map((e) => (
            <tr key={e.event_id}>
              <td>{short(e.event_id)}</td>
              <td>{e.source}</td>
              <td>
                <b>{e.symbol}</b>
              </td>
              <td>{e.timeframe}</td>
              <td className={e.direction_hint === "BULLISH" ? "up" : e.direction_hint === "BEARISH" ? "dn" : "mu"}>{e.direction_hint}</td>
              <td>{e.setup ?? "—"}</td>
              <td>{new Date(e.received_timestamp).toISOString().substring(11, 19)}</td>
              <td>
                <b>{e.score ?? "—"}</b>
              </td>
              <td>
                <Badge c={e.gate === "PASSED" ? "info" : "warn"}>{e.gate ?? "—"}</Badge>
              </td>
              <td>
                <button
                  className="btn sm"
                  onClick={() => (e.signal_id ? (c.select(e.signal_id), c.go("signals")) : c.toast(`Candidate ${e.gate ?? ""}: filtered out before AI orchestration`))}
                >
                  Inspect
                </button>
              </td>
            </tr>
          ))}
        </Tbl>
      </Card>
    </>
  );
}
