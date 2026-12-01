import type { AgentRun, Desk, Signal } from "./types";

export interface Ctx {
  desk: Desk;
  now: number;
  go: (view: string) => void;
  sel: Signal | null;
  select: (id: string) => void;
  toast: (m: string) => void;
  kill: () => void;
  scan: () => void;
  sym: string;
  setSym: (s: string) => void;
}

export type AgentState = { st: "IDLE" | "RUNNING" | "DONE" | "FAILED"; txt: string; run: AgentRun | null; at?: number };

/** Agent card state from real agent_runs rows; RUNNING while a signal is in ANALYZING and the agent has not reported. */
export function agentState(desk: Desk, name: string): AgentState {
  const run = desk.agents.find((a) => a.agent === name) ?? null;
  const analyzing = desk.signals.find((s) => s.state === "ANALYZING");
  if (analyzing && (!run || run.signal_id !== analyzing.signal_id)) {
    return { st: "RUNNING", txt: `Analyzing ${analyzing.instrument}…`, run };
  }
  if (!run) return { st: "IDLE", txt: "Awaiting candidate event", run };
  const at = run.finished_at ? new Date(run.finished_at).getTime() : undefined;
  const st = run.status === "COMPLETED" ? "DONE" : run.status === "SKIPPED" ? "IDLE" : "FAILED";
  const rec = run.recommendation ? `${run.recommendation}${run.confidence_score !== null ? ` (${run.confidence_score})` : ""} · ` : "";
  return { st, txt: `${rec}${run.summary ?? run.error ?? run.status}`, run, at };
}
