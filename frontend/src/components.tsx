import type { ReactNode } from "react";

export const STS = ["DETECTED", "ANALYZING", "VALIDATING", "APPROVED", "PUBLISHED", "ACTIVE", "CLOSED"];

export function Badge({ c, children, title }: { c?: string; children: ReactNode; title?: string }) {
  return (
    <span className={`badge ${c ?? ""}`} title={title}>
      {children}
    </span>
  );
}

export function Card({ t, r, children, style }: { t: ReactNode; r?: ReactNode; children: ReactNode; style?: React.CSSProperties }) {
  return (
    <section className="card" style={style}>
      <div className="card-hd">
        <h3>{t}</h3>
        {r ? <small>{r}</small> : null}
      </div>
      {children}
    </section>
  );
}

export function Kpi({ l, v, s, c }: { l: string; v: ReactNode; s?: ReactNode; c?: string }) {
  return (
    <div className="kpi">
      <span className="kpi-lbl">{l}</span>
      <span className={`kpi-val ${c ?? ""}`}>{v}</span>
      <span className="kpi-sub">{s ?? "\u00a0"}</span>
    </div>
  );
}

export function Tbl({ h, children, empty }: { h: string[]; children: ReactNode[]; empty?: string }) {
  return (
    <div className="tbl-wrap">
      <table>
        <thead>
          <tr>
            {h.map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {children.length ? (
            children
          ) : (
            <tr>
              <td className="mu" colSpan={h.length} style={{ textAlign: "center", padding: 16 }}>
                {empty ?? "No records in current view"}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export function Stepper({ st }: { st: string }) {
  const idx = STS.indexOf(st);
  return (
    <div className="stepper">
      {STS.map((z, i) => (
        <span key={z} className={`st-node ${st === z ? "curr" : idx > i ? "done" : ""}`}>
          {z}
        </span>
      ))}
      {["REJECTED", "EXPIRED", "INVALIDATED"].includes(st) ? <span className="st-node term">{st}</span> : null}
    </div>
  );
}

export function Field({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}

export function Timeline({ rows, max }: { rows: { key: string; ts: string; body: ReactNode }[]; max?: number }) {
  return (
    <div className="timeline" style={max ? { maxHeight: max } : undefined}>
      {rows.length ? (
        rows.map((r) => (
          <div className="timeline-row" key={r.key}>
            <span className="ts">{new Date(r.ts).toISOString().substring(11, 19)}</span>
            {r.body}
          </div>
        ))
      ) : (
        <div className="timeline-row mu">No events recorded yet</div>
      )}
    </div>
  );
}
