import type { Desk, Signal } from "./types";
import { token } from "./types";

const headers = token ? { Authorization: `Bearer ${token}` } : undefined;

function configuredOrigin(): string {
  const raw = (import.meta.env.VITE_API_BASE ?? "").trim().replace(/\/$/, "");
  if (!raw) return "";
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return "";
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
  return `${parsed.origin}${parsed.pathname.replace(/\/$/, "")}`;
}

export function apiConfigError(): string | null {
  const raw = (import.meta.env.VITE_API_BASE ?? "").trim();
  if (!raw) return import.meta.env.DEV ? null : "api base is not configured";
  if (!configuredOrigin()) return "api base must be an absolute http(s) url";
  return null;
}

export function apiLabel(): string {
  const origin = configuredOrigin();
  if (!origin) return import.meta.env.DEV ? "local proxy" : "unset";
  return new URL(origin).host;
}

function requestUrl(path: string): string {
  const problem = apiConfigError();
  if (problem) throw new Error(problem);
  const origin = configuredOrigin();
  return origin ? `${origin}${path}` : path;
}

export function deskSocketUrl(authToken: string): string | null {
  if (!authToken) return null;
  try {
    const httpUrl = requestUrl("/ws/desk");
    if (httpUrl.startsWith("/")) {
      const protocol = location.protocol === "https:" ? "wss:" : "ws:";
      return `${protocol}//${location.host}/ws/desk?token=${encodeURIComponent(authToken)}`;
    }
    const parsed = new URL(httpUrl);
    parsed.protocol = parsed.protocol === "https:" ? "wss:" : "ws:";
    parsed.searchParams.set("token", authToken);
    return parsed.toString();
  } catch {
    return null;
  }
}

export async function loadDesk(): Promise<Desk> {
  const response = await fetch(requestUrl("/api/desk"), { headers });
  if (!response.ok) throw new Error(`desk ${response.status}`);
  return response.json() as Promise<Desk>;
}

export async function loadSignal(shortId: string): Promise<Signal & { candles: { time: number; open: number; high: number; low: number; close: number }[] }> {
  const response = await fetch(requestUrl(`/api/signals/${shortId}`), { headers });
  if (!response.ok) throw new Error(`signal ${response.status}`);
  return response.json();
}

export async function setPaused(paused: boolean): Promise<void> {
  const response = await fetch(requestUrl(paused ? "/admin/pause" : "/admin/resume"), { method: "POST", headers });
  if (!response.ok) throw new Error(`pause ${response.status}`);
}
