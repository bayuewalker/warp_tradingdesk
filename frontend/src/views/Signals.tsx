import { useEffect, useState } from "react";
import { Badge, Card, STS, Stepper, Tbl, Timeline } from "../components";
import { getJson } from "../lib/api";
import type { Ctx } from "../lib/ctx";
import { entryMid, f, px, short, stateCol } from "../lib/format";
import type { SignalDetail } from "../lib/types";

const FILTERS = ["ALL", ...STS, "REJECTED", "EXPIRED", "INVALIDATED"];

/** Telegram HTML from our own renderer: escape everything, then re-allow only <b>, <i>, <code>. */
export function telegramHtml(text: string): string {
  const esc = text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return esc.replace(/&lt;(\/?)(b|i|code)&gt;/g, "<$1$2>").replace(/&amp;(lt|gt|amp);/g, "&$1;");
}

export function Signals({ c }: { c: Ctx }) {
  const { desk } = c;
  const [flt, setFlt] = useState("ALL");
  const [detail, setDetail] = useState<SignalDetail | null>(null);
  const rows = desk.signals.filter((s) => flt === "ALL" || s.state === flt);
  const s = c.sel;

  useEffect(() => {
    if (!s) return;
    let live = true;
    getJson<SignalDetail>(`/api/v1/signals/${s.signal_id}`)
      .then((d) => live && setDetail(d))
      .catch(() => live && setDetail(null));
    return () => {
      live = false;
    };
  }, [s, desk.generated_at]);

  const d = detail && s && detail.signal.signal_id === s.signal_id ? detail : null;
  const aegis = d?.trace.find((t) => t.agent === "AEGIS");
  const rr = d?.decision?.risk_reward?.[0] ?? s?.risk_reward?.[0] ?? null;
  const ob = d?.outbox[0];
  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        {FILTERS.map((z) => (
          <button key={z} className="btn sm" onClick={() => setFlt(z)} style={z === flt ? { borderColor: "var(--cyan)", color: "#fff" } : { opacity: 0.65 }}>
            {z}
          </button>
        ))}
      </div>
      <Card t="Canonical Signal Registry" r={`Showing ${rows.length} of ${desk.counts.signals_total} persisted signals`}>
        <Tbl h={["Signal ID", "Symbol", "Side", "Order", "Entry", "Stop Loss", "Take Profit", "Backend R:R", "Lifecycle State", "Action"]}>
          {rows.map((g) => {
            const e = entryMid(g);
            return (
              <tr key={g.signal_id} className={s && g.signal_id === s.signal_id ? "sel" : ""}>
                <td>
                  <b>{short(g.signal_id)}</b>
                </td>
                <td>
                  <b>{g.instrument}</b>
                </td>
                <td className={g.side === "LONG" ? "up" : g.side === "SHORT" ? "dn" : "mu"}>{g.side ?? "—"}</td>
                <td>{g.entry_type ?? "—"}</td>
                <td>{px(desk, g.instrument, e)}</td>
                <td>{px(desk, g.instrument, g.stop_loss)}</td>
                <td>{px(desk, g.instrument, g.take_profits?.[0])}</td>
                <td>{g.risk_reward?.[0] != null ? f(g.risk_reward[0]) : "—"}</td>
                <td>
                  <Badge c={stateCol(g.state)}>{g.state}</Badge>
                </td>
                <td>
                  <button className="btn sm" onClick={() => c.select(g.signal_id)}>
                    Inspect
                  </button>
                </td>
              </tr>
            );
          })}
        </Tbl>
      </Card>
      {s ? (
        <Card t={`Signal Inspector · ${short(s.signal_id)} (${s.instrument} ${s.side ?? "—"})`}>
          <Stepper st={s.state} />
          <div className="grid two-grid" style={{ marginTop: 12 }}>
            <div>
              <div className="mono" style={{ fontSize: 11, color: "var(--cyan)", marginBottom: 6 }}>
                DETERMINISTIC RISK ENGINE GATE
              </div>
              <div className="row" style={{ marginBottom: 8 }}>
                {d?.decision ? (
                  d.decision.verdict === "APPROVED" ? (
                    <Badge c="ok">POLICY APPROVED</Badge>
                  ) : (
                    d.decision.reason_codes.map((code) => (
                      <Badge c="locked" key={code}>
                        {code}
                      </Badge>
                    ))
                  )
                ) : (
                  <Badge>PENDING VALIDATION</Badge>
                )}
              </div>
              <p className="mu" style={{ fontSize: 12, margin: "0 0 10px" }}>
                Backend R:R = <b>{rr !== null ? f(rr) : "—"}</b> (never trusted from LLM output). Model confidence <b>{s.confidence_score ?? "—"}</b> is
                uncalibrated and not a win probability.
              </p>
              <div className="mono" style={{ fontSize: 11, color: "var(--cyan)", marginBottom: 4 }}>
                AEGIS FINAL RATIONALE
              </div>
              <p style={{ fontSize: 12.5, margin: "0 0 10px" }}>{aegis ? `${aegis.recommendation ?? ""} · ${aegis.summary ?? aegis.error ?? ""}` : "No AEGIS output recorded for this signal."}</p>
              <div className="mono" style={{ fontSize: 11, color: "var(--cyan)", marginBottom: 4 }}>
                APPEND-ONLY SIGNAL_EVENTS AUDIT LOG
              </div>
              <Timeline
                max={140}
                rows={(d?.events ?? []).map((e) => ({
                  key: String(e.sequence),
                  ts: e.occurred_at,
                  body: (
                    <>
                      {e.from_state} → <b>{e.to_state}</b> {e.reason}
                    </>
                  ),
                }))}
              />
            </div>
            <div>
              <div className="mono" style={{ fontSize: 11, color: "var(--cyan)", marginBottom: 6 }}>
                TELEGRAM TRANSACTIONAL OUTBOX
              </div>
              <div className="row" style={{ marginBottom: 8 }}>
                {ob ? (
                  <>
                    <Badge c={ob.status === "SENT" ? "ok" : "warn"}>{ob.status}</Badge>
                    <Badge>{ob.idempotency_key}</Badge>
                    {ob.provider_message_id ? <Badge c="cyan">msg {ob.provider_message_id}</Badge> : null}
                  </>
                ) : (
                  <Badge>NOT QUEUED (REJECTED/PENDING)</Badge>
                )}
              </div>
              {ob?.text ? (
                <div className="tg-bubble" dangerouslySetInnerHTML={{ __html: telegramHtml(ob.text) }} />
              ) : (
                <div className="tg-bubble">
                  {["DETECTED", "ANALYZING", "VALIDATING"].includes(s.state)
                    ? "Agent graph analysis in progress…"
                    : `No Telegram message: signal ${s.state.toLowerCase()} before publication.`}
                </div>
              )}
            </div>
          </div>
        </Card>
      ) : null}
    </>
  );
}
