import { useCallback, useEffect, useRef, useState } from "react";
import type { Desk } from "./types";

export type ConnState = "connecting" | "live" | "polling" | "offline";

export const POLL_MS = 15_000; // fallback cadence when the SSE stream is down
export const SAFETY_POLL_MS = 60_000; // refetch even when live, in case a NOTIFY was missed
const MIN_REFETCH_GAP_MS = 750;
// Heartbeat-only changes arrive every few seconds; they only move "Ns ago" ages, so refetch them at most this often.
export const HEARTBEAT_REFETCH_MS = 15_000;

export function isHeartbeatOnly(data: unknown): boolean {
  try {
    const tables = (JSON.parse(String(data)) as { tables?: string[] }).tables ?? [];
    return tables.length > 0 && tables.every((t) => t === "heartbeats");
  } catch {
    return false;
  }
}

export async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return (await r.json()) as T;
}

/** Live desk snapshot: SSE `change` events trigger a refetch; polling takes over when the stream fails. */
export function useDesk() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [conn, setConn] = useState<ConnState>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [seq, setSeq] = useState(0);
  const inflight = useRef(false);
  const last = useRef(0);
  const streamUp = useRef(false);

  const load = useCallback(async () => {
    if (inflight.current || Date.now() - last.current < MIN_REFETCH_GAP_MS) return;
    inflight.current = true;
    last.current = Date.now();
    try {
      const d = await getJson<Desk>("/api/v1/desk");
      setDesk(d);
      setError(null);
      setSeq((n) => n + 1);
      if (!streamUp.current) setConn("polling");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (!streamUp.current) setConn("offline");
    } finally {
      inflight.current = false;
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void load(), 0);
    let es: EventSource | null = null;
    if (typeof EventSource !== "undefined") {
      es = new EventSource("/api/v1/stream");
      es.addEventListener("hello", () => {
        streamUp.current = true;
        setConn("live");
        void load();
      });
      es.addEventListener("change", (ev?: Event) => {
        const data = ev && "data" in ev ? (ev as MessageEvent).data : undefined;
        if (isHeartbeatOnly(data) && Date.now() - last.current < HEARTBEAT_REFETCH_MS) return;
        last.current = 0;
        void load();
      });
      es.onerror = () => {
        streamUp.current = false;
        setConn((c) => (c === "offline" ? c : "polling"));
      };
    }
    const poll = setInterval(() => {
      if (!streamUp.current) void load();
    }, POLL_MS);
    const safety = setInterval(() => void load(), SAFETY_POLL_MS);
    return () => {
      clearTimeout(first);
      es?.close();
      clearInterval(poll);
      clearInterval(safety);
    };
  }, [load]);

  return { desk, conn, error, seq, reload: load };
}
