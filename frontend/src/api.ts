import type { Desk, Signal } from "./types";
import { token } from "./types";

const headers = { Authorization: `Bearer ${token}` };

export async function loadDesk(): Promise<Desk> {
  const response = await fetch("/api/desk", { headers });
  if (!response.ok) throw new Error(`desk ${response.status}`);
  return response.json() as Promise<Desk>;
}

export async function loadSignal(shortId: string): Promise<Signal & { candles: { time: number; open: number; high: number; low: number; close: number }[] }> {
  const response = await fetch(`/api/signals/${shortId}`, { headers });
  if (!response.ok) throw new Error(`signal ${response.status}`);
  return response.json();
}

export async function setPaused(paused: boolean): Promise<void> {
  const response = await fetch(paused ? "/admin/pause" : "/admin/resume", { method: "POST", headers });
  if (!response.ok) throw new Error(`pause ${response.status}`);
}
