import type { Desk, Market, Signal } from "./types";

export const f = (n: number, d = 2) =>
  Number(n).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });

export const T = (iso: string | number | Date) => new Date(iso).toISOString().substring(11, 19);

export const short = (id: string | null | undefined) => (id ? id.slice(0, 8).toUpperCase() : "—");

export function decimals(desk: Desk | null, symbol: string): number {
  return desk?.markets.find((m) => m.symbol === symbol)?.decimals ?? 2;
}

export function px(desk: Desk | null, symbol: string, v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : f(v, decimals(desk, symbol));
}

export function entryMid(s: Signal): number | null {
  if (s.entry_low === null || s.entry_high === null) return null;
  return (s.entry_low + s.entry_high) / 2;
}

export const TERMINAL = ["REJECTED", "EXPIRED", "INVALIDATED"];

export const stateCol = (s: string) =>
  (
    ({
      REJECTED: "locked",
      INVALIDATED: "locked",
      EXPIRED: "warn",
      CLOSED: "cyan",
      ACTIVE: "ok",
      PUBLISHED: "info",
      APPROVED: "info",
    }) as Record<string, string>
  )[s] ?? "";

// A market is stale when its snapshot is older than three refresh cycles (refresh runs every minute).
export const STALE_AFTER_S = 180;

export function freshness(m: Market): { stale: boolean; label: string; cls: string } {
  const s = m.snapshot;
  if (!s) return { stale: true, label: "NO DATA", cls: "locked" };
  if (s.age_s > STALE_AFTER_S) return { stale: true, label: `STALE ${Math.round(s.age_s)}s`, cls: "locked" };
  if (!s.session_open) return { stale: false, label: `CLOSED · ${Math.round(s.age_s)}s`, cls: "warn" };
  return { stale: false, label: `${Math.round(s.age_s)}s OK`, cls: "ok" };
}

export const ago = (iso: string | null | undefined, now: number) =>
  iso ? `${Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000))}s ago` : "—";
