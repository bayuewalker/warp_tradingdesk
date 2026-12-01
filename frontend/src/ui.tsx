import type { ReactNode } from "react";
import { formatStamp } from "./format";
import { flowLabel, FLOW, isClosed, isTerminal, type Tile } from "./model";

export function Card({ title, extra, children, className = "" }: { title: string; extra?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`.trim()}>
      <div className="card-hd">
        <h3>{title}</h3>
        {extra ? <small>{extra}</small> : null}
      </div>
      {children}
    </section>
  );
}

export function Kpi({ label, tile }: { label: string; tile: Tile }) {
  return (
    <div className="kpi">
      <span className="kpi-lbl">{label}</span>
      <span className={`kpi-val ${tile.tone}`}>{tile.value}</span>
      <span className="kpi-sub">{tile.sub || "\u00a0"}</span>
    </div>
  );
}

export function Badge({ children, tone = "" }: { children: ReactNode; tone?: string }) {
  return <span className={`badge ${tone}`.trim()}>{children}</span>;
}

export function DataTable({
  headers,
  rows,
  empty = "No records in this view",
}: {
  headers: string[];
  rows: { key: string; cells: ReactNode[]; selected?: boolean; onSelect?: () => void }[];
  empty?: string;
}) {
  return (
    <div className="tbl-wrap">
      <table>
        <thead>
          <tr>{headers.map((header) => <th key={header}>{header}</th>)}</tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr><td className="mu" colSpan={headers.length}>{empty}</td></tr>
          ) : rows.map((row) => (
            <tr key={row.key} className={row.selected ? "sel pick" : row.onSelect ? "pick" : undefined} onClick={row.onSelect}>
              {row.cells.map((cell, index) => <td key={`${row.key}-${index}`}>{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Stepper({ status }: { status: string }) {
  const terminal = isTerminal(status);
  const current = isClosed(status) ? "CLOSED" : status;
  const known = FLOW.some((step) => step === current);
  return (
    <div className="stepper">
      {FLOW.map((step) => (
        <span key={step} className={`st-node ${!terminal && step === current ? "curr" : ""}`.trim()}>{flowLabel(step)}</span>
      ))}
      {terminal || !known ? <span className="st-node term">{status}</span> : null}
    </div>
  );
}

export function Timeline({ rows, empty }: { rows: { id: string; at: string; text: string }[]; empty: string }) {
  if (rows.length === 0) return <p className="empty">{empty}</p>;
  return (
    <div className="timeline">
      {rows.map((row) => (
        <div key={row.id} className="timeline-row">
          <span className="ts">{formatStamp(row.at)}</span>
          {" "}
          {row.text}
        </div>
      ))}
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="field">
      <span>{label}</span>
      {children}
    </div>
  );
}

export function FeedGap({ feed, live }: { feed: "loading" | "offline" | "live"; live: ReactNode }) {
  if (feed === "loading") return <p className="empty">Loading the desk feed.</p>;
  if (feed === "offline") return <p className="empty">No feed connected.</p>;
  return live;
}
