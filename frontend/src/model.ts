import { formatPercent, formatPrice, formatR, seatLabel } from "./format.ts";
import type { AgentStep, Candidate, Desk, Signal } from "./types.ts";

export const VIEWS = [
  ["overview", "Overview"],
  ["screener", "Market Screener"],
  ["agents", "AI Agent Room"],
  ["desk", "Trading Desk"],
  ["signals", "Signal Center"],
  ["paper", "Paper Trading"],
  ["analytics", "Analytics"],
  ["risk", "Risk Control"],
  ["monitor", "System Monitoring"],
  ["settings", "Settings"],
] as const;

export type ViewId = (typeof VIEWS)[number][0];
export type Feed = "loading" | "offline" | "live";
export type Tone = "" | "up" | "dn";

export const FLOW = ["HELD", "PUBLISHED", "PENDING_ENTRY", "OPEN", "TP1_HIT", "CLOSED"] as const;
export const SIGNAL_FILTERS = ["ALL", "HELD", "PUBLISHED", "PENDING_ENTRY", "OPEN", "TP1_HIT", "CLOSED", "EXPIRED", "INVALIDATED"] as const;
export const AGENT_ORDER = ["commander", "vantage", "atlas", "oracle", "quant", "sentinel", "aegis"] as const;

const OPEN_STATUSES = new Set(["OPEN", "TP1_HIT"]);
const PENDING_STATUSES = new Set(["PUBLISHED", "HELD", "PENDING_ENTRY"]);
const ENDED_STATUSES = new Set(["EXPIRED", "INVALIDATED"]);
const ACTIVE_STATUSES = new Set([...OPEN_STATUSES, ...PENDING_STATUSES]);

const STATION_DEFS = [
  { id: "atlas", name: "ATLAS", tag: "STRUCTURE", role: "Structure and liquidity", color: "#f43f5e", x: 20, y: 36 },
  { id: "vantage", name: "VANTAGE", tag: "REGIME", role: "Regime and directional bias", color: "#ec4899", x: 60, y: 36 },
  { id: "commander", name: "COMMANDER", tag: "LEAD", role: "Schedules the specialist graph", color: "#e2e8f0", x: 100, y: 36 },
  { id: "quant", name: "QUANT", tag: "STATS", role: "Uncertainty and sample size", color: "#3b82f6", x: 20, y: 58 },
  { id: "sentinel", name: "SENTINEL", tag: "RISK", role: "Exposure, spread, and volatility", color: "#f59e0b", x: 60, y: 58 },
  { id: "oracle", name: "ORACLE", tag: "CONTEXT", role: "Macro and news context", color: "#10b981", x: 100, y: 58 },
  { id: "risk", name: "RISK ENGINE", tag: "POLICY", role: "Deterministic validation", color: "#fb923c", x: 20, y: 80 },
  { id: "aegis", name: "AEGIS", tag: "DECISION", role: "Final recommendation", color: "#a78bfa", x: 60, y: 80 },
  { id: "paper", name: "PAPER ENGINE", tag: "LEDGER", role: "Paper outcomes in R", color: "#facc15", x: 100, y: 80 },
] as const;

export type StationView = (typeof STATION_DEFS)[number] & {
  status: string;
  text: string;
  meta: string;
};

export type Tile = { value: string; sub: string; tone: Tone };

type Run = Desk["agents"][number];

export function feedOf(booted: boolean, desk: Desk | null): Feed {
  if (desk) return "live";
  if (!booted) return "loading";
  return "offline";
}

export function cashTile(): Tile {
  return { value: "—", sub: "No cash balance on this feed", tone: "" };
}

export function queueTile(): Tile {
  return { value: "—", sub: "Not on the desk API", tone: "" };
}

export function rTone(value: number | null | undefined): Tone {
  if (value === null || value === undefined || value === 0) return "";
  return value > 0 ? "up" : "dn";
}

export function realisedTile(feed: Feed, count: number, value: number | null): Tile {
  if (feed !== "live") return pending(feed);
  if (value === null) return { value: "—", sub: "No realised R", tone: "" };
  return {
    value: formatR(value),
    sub: count > 0 ? "Closed outcomes and booked TP1" : "Booked partial, no full close",
    tone: rTone(value),
  };
}

export function markTile(feed: Feed, value: number | null, sub: string, empty: string): Tile {
  if (feed !== "live") return pending(feed);
  if (value === null) return { value: "—", sub: empty, tone: "" };
  return { value: formatR(value), sub, tone: rTone(value) };
}

export function closedStat(feed: Feed, count: number, value: number, kind: "r" | "percent" | "plain" | "drawdown"): Tile {
  if (feed !== "live") return pending(feed);
  if (count <= 0) return { value: "—", sub: "No closed outcomes", tone: "" };
  if (kind === "r") return { value: formatR(value), sub: `${count} closed`, tone: rTone(value) };
  if (kind === "drawdown") return { value: formatR(value), sub: `${count} closed`, tone: value > 0 ? "dn" : "" };
  if (kind === "percent") return { value: formatPercent(value), sub: `${count} closed`, tone: "" };
  return { value: value.toFixed(2), sub: `${count} closed`, tone: "" };
}

export function countTile(feed: Feed, value: number, sub: string): Tile {
  if (feed !== "live") return pending(feed);
  return { value: String(value), sub, tone: "" };
}

export function screenerTile(feed: Feed, desk: Desk | null): Tile {
  if (feed !== "live" || !desk) return pending(feed);
  if (!desk.screener.cycle_id) return { value: "—", sub: "No screener cycle", tone: "" };
  return { value: String(desk.screener.candidates.length), sub: "Candidates in the latest cycle", tone: "" };
}

export function routeLabel(path: string | undefined): string {
  if (!path) return "—";
  if (path === "primary") return "NVIDIA";
  if (path === "fallback") return "OPENROUTER";
  if (path === "stub") return "STUB";
  return path.toUpperCase();
}

export function routeTile(feed: Feed, run: Run | undefined): Tile {
  if (feed !== "live") return pending(feed);
  if (!run) return { value: "—", sub: "No run", tone: "" };
  return { value: routeLabel(run.model_path), sub: "Latest run route", tone: "" };
}

export function sampleNote(count: number, minClosed: number | undefined, pass: boolean): string {
  if (minClosed === undefined) return count === 0 ? "No closed outcomes" : `${count} closed`;
  if (count < minClosed) return `n < ${minClosed} · not a measured edge`;
  return pass ? "Edge gate passed" : "Edge gate still open";
}

export function meanBand(count: number, band: number[] | undefined): string {
  if (count <= 0 || !band || band.length < 2) return "—";
  const [low, high] = band;
  if (typeof low !== "number" || typeof high !== "number") return "—";
  return `${low.toFixed(2)} to ${high.toFixed(2)}`;
}

export function recordLabel(count: number, trades: { realised_r: number }[]): string {
  if (count <= 0) return "—";
  if (trades.length !== count) return `${count} closed`;
  const wins = trades.filter((trade) => trade.realised_r > 0).length;
  return `${wins}W / ${count - wins}L`;
}

export function isClosed(status: string): boolean {
  return status.startsWith("CLOSED");
}

export function matchesFilter(status: string, filter: string): boolean {
  if (filter === "ALL") return true;
  if (filter === "CLOSED") return isClosed(status);
  return status === filter;
}

export function isTerminal(status: string): boolean {
  return status === "EXPIRED" || status === "INVALIDATED" || status === "REJECTED";
}

export function flowLabel(step: (typeof FLOW)[number]): string {
  if (step === "PENDING_ENTRY") return "PENDING";
  if (step === "TP1_HIT") return "TP1";
  return step;
}

export function statusTone(status: string): string {
  if (isClosed(status)) return "cyan";
  if (status === "OPEN" || status === "TP1_HIT") return "ok";
  if (status === "PUBLISHED" || status === "HELD" || status === "PENDING_ENTRY") return "info";
  if (status === "EXPIRED") return "warn";
  if (status === "INVALIDATED" || status === "REJECTED" || status === "FAILED") return "locked";
  return "";
}

export function ledKind(status: string): "run" | "ok" | "bad" | "wait" | "idle" {
  if (status === "RUNNING") return "run";
  if (status === "DONE" || status === "OPEN" || status === "TP1_HIT" || isClosed(status)) return "ok";
  if (status === "FAILED" || status === "REJECTED" || status === "INVALIDATED") return "bad";
  if (status === "UNAVAILABLE" || status === "NO NEWS" || status === "HELD" || status === "EXPIRED" || status === "LOADING") return "wait";
  return "idle";
}

export function cardKind(status: string): string {
  const kind = ledKind(status);
  if (kind === "run") return "run";
  if (kind === "ok") return "ok";
  if (kind === "bad") return "fail";
  return "";
}

export function openSignals(signals: Signal[]): Signal[] {
  return signals.filter((row) => OPEN_STATUSES.has(row.status));
}

export function pendingSignals(signals: Signal[]): Signal[] {
  return signals.filter((row) => PENDING_STATUSES.has(row.status));
}

export function endedSignals(signals: Signal[]): Signal[] {
  return signals.filter((row) => ENDED_STATUSES.has(row.status));
}

export function activeCount(signals: Signal[]): number {
  return signals.filter((row) => ACTIVE_STATUSES.has(row.status)).length;
}

export function preferredSignal(signals: Signal[], selected: string): Signal | undefined {
  return signals.find((row) => row.short_id === selected) ?? signals.find((row) => row.symbol === "XAU/USD") ?? signals[0];
}

export function signalSymbols(signals: Signal[]): string[] {
  const symbols: string[] = [];
  if (signals.some((row) => row.symbol === "XAU/USD")) symbols.push("XAU/USD");
  for (const row of signals) {
    if (!symbols.includes(row.symbol)) symbols.push(row.symbol);
  }
  return symbols;
}

export function tickerItems(desk: Desk): { key: string; signalId: string; symbol: string; text: string }[] {
  const fromSignals = desk.signals.map((row) => ({
    key: row.short_id,
    signalId: row.short_id,
    symbol: row.symbol,
    text: `${row.direction} ${formatPrice(row.reference_price)}`,
  }));
  const seen = new Set(desk.signals.map((row) => row.symbol));
  const fromScreen = desk.screener.candidates.filter((row) => !seen.has(row.symbol)).map((row) => ({
    key: `screen-${row.symbol}`,
    signalId: "",
    symbol: row.symbol,
    text: candidateText(row),
  }));
  return [...fromSignals, ...fromScreen];
}

export function timeline(desk: Desk): { id: string; at: string; text: string }[] {
  const rows: { id: string; at: string; text: string }[] = [];
  for (const run of desk.agents) {
    if (!run.started_at) continue;
    rows.push({
      id: `run-${run.id}`,
      at: run.started_at,
      text: [`Run ${run.mode}`, run.status, run.model_path, run.error].filter((part) => part).join(" · "),
    });
  }
  for (const signal of desk.signals) {
    if (!signal.created_at) continue;
    rows.push({
      id: `sig-${signal.short_id}`,
      at: signal.created_at,
      text: `${signal.short_id} ${signal.symbol} ${signal.direction} · ${signal.status}`,
    });
  }
  desk.performance.trades.forEach((trade, index) => {
    if (!trade.at) return;
    rows.push({
      id: `trade-${trade.at}-${trade.symbol}-${index}`,
      at: trade.at,
      text: `Closed ${trade.symbol} ${trade.timeframe} ${formatR(trade.realised_r)} · ${trade.close_reason || "—"}`,
    });
  });
  return rows.sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : 0)).slice(0, 32);
}

export function findStep(run: Run | undefined, role: string): AgentStep | undefined {
  return run?.steps?.find((step) => step.agent.toLowerCase() === role);
}

export function runningCount(run: Run | undefined): number {
  if (!run) return 0;
  const steps = run.steps?.filter((step) => step.status.toLowerCase() === "running").length ?? 0;
  if (run.status.toLowerCase() === "running") return Math.max(1, steps);
  return steps;
}

export function providersSeen(run: { model_path?: string; steps?: { provider?: string }[] } | undefined): { nvidia: boolean; openrouter: boolean; stub: boolean } {
  if (!run) return { nvidia: false, openrouter: false, stub: false };
  const names = (run.steps ?? []).map((step) => (step.provider ?? "").toLowerCase());
  const stub = run.model_path === "stub" || names.some((name) => name.includes("stub"));
  if (stub) return { nvidia: false, openrouter: false, stub: true };
  return {
    nvidia: run.model_path === "primary" || names.some((name) => name.includes("nvidia")),
    openrouter: run.model_path === "fallback" || names.some((name) => name.includes("openrouter")),
    stub: false,
  };
}

export type ProviderRow = { provider: string; calls: number; failures: number; latency: number | null; tokens: number };

export function providerRows(steps: AgentStep[] | undefined): ProviderRow[] {
  const buckets = new Map<string, { calls: number; failures: number; latency: number; latencyCount: number; tokens: number }>();
  for (const step of steps ?? []) {
    const provider = step.provider?.trim();
    if (!provider) continue;
    const bucket = buckets.get(provider) ?? { calls: 0, failures: 0, latency: 0, latencyCount: 0, tokens: 0 };
    bucket.calls += 1;
    if (step.status.toLowerCase() === "failed") bucket.failures += 1;
    if (typeof step.latency_ms === "number") {
      bucket.latency += step.latency_ms;
      bucket.latencyCount += 1;
    }
    bucket.tokens += (step.tokens_in ?? 0) + (step.tokens_out ?? 0);
    buckets.set(provider, bucket);
  }
  return [...buckets.entries()].map(([provider, bucket]) => ({
    provider,
    calls: bucket.calls,
    failures: bucket.failures,
    latency: bucket.latencyCount ? Math.round(bucket.latency / bucket.latencyCount) : null,
    tokens: bucket.tokens,
  }));
}

export function decisionText(signal: Signal): string {
  return (signal.rationale.decision || signal.rationale.aegis || signal.rationale.bull || "").trim();
}

export function roleText(signal: Signal, role: string): string {
  if (role === "aegis") return (signal.rationale.aegis || signal.rationale.decision || "").trim();
  return (signal.rationale[role] ?? "").trim();
}

export function telegramPreview(signal: Signal): string {
  const target = signal.take_profit[0];
  return [
    `W.A.R.P PAPER SIGNAL · ${signal.short_id}`,
    `Instrument: ${signal.symbol} (${signal.direction} · ${signal.entry.type})`,
    `Entry: ${formatPrice(signal.entry.price)}`,
    `Stop: ${formatPrice(signal.stop_loss)}`,
    `Target: ${target ? `${formatPrice(target.price)} (${formatR(target.r)})` : "—"}`,
    `R:R: ${formatR(signal.risk_reward)} · Confidence: ${signal.confidence}`,
    `Status: ${signal.status}`,
    "Read only. This desk does not place an order.",
  ].join("\n");
}

export function targetText(signal: Signal): string {
  if (signal.take_profit.length === 0) return "—";
  return signal.take_profit.map((target) => formatPrice(target.price)).join(" · ");
}

export function candidateNote(row: Candidate): string {
  const flags = flagText(row.flags);
  if (flags !== "—") return flags;
  return componentText(row.components);
}

export function ruleLines(desk: Desk): { key: string; value: string }[] {
  return Object.entries(desk.performance.edge.thresholds).map(([key, value]) => ({ key, value: String(value) }));
}

export function floorCaption(feed: Feed, openCount: number): string {
  if (feed === "loading") return "WARP FLOOR · LOADING";
  if (feed !== "live") return "WARP FLOOR · NO FEED";
  return `WARP FLOOR · ${openCount} OPEN`;
}

export function buildStations(feed: Feed, desk: Desk | null, run: Run | undefined, signal: Signal | undefined): StationView[] {
  if (feed !== "live" || !desk) {
    const status = feed === "loading" ? "LOADING" : "OFFLINE";
    const text = feed === "loading" ? "Waiting for the desk feed." : "Not connected.";
    return STATION_DEFS.map((station) => ({ ...station, status, text, meta: "No feed connected." }));
  }
  const open = openSignals(desk.signals).length;
  const closed = desk.performance.count;
  return STATION_DEFS.map((station) => {
    const live = stationLive(station.id, run, signal, open, closed);
    return { ...station, ...live };
  });
}

export function navCount(id: ViewId, desk: Desk | null, run: Run | undefined): number {
  if (!desk) return 0;
  if (id === "signals") return desk.signals.length;
  if (id === "paper") return openSignals(desk.signals).length;
  if (id === "agents") return runningCount(run);
  return 0;
}

function pending(feed: Feed): Tile {
  if (feed === "loading") return { value: "…", sub: "Loading", tone: "" };
  return { value: "—", sub: "No feed", tone: "" };
}

function candidateText(row: Candidate): string {
  const parts = [row.direction, Number.isFinite(row.score) ? `score ${row.score.toFixed(1)}` : ""].filter((part): part is string => Boolean(part));
  return parts.join(" · ") || "screened";
}

function flagText(flags: Record<string, unknown> | undefined): string {
  const parts = Object.entries(flags ?? {}).flatMap(([key, value]) => {
    if (value === "" || value === false || value === null || value === undefined) return [];
    if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return [`${key} ${value}`];
    return [];
  }).slice(0, 4);
  return parts.join(" · ") || "—";
}

function componentText(components: Record<string, number> | undefined): string {
  const parts = Object.entries(components ?? {})
    .filter((entry): entry is [string, number] => typeof entry[1] === "number" && Number.isFinite(entry[1]))
    .slice(0, 4)
    .map(([key, value]) => `${key} ${value.toFixed(2)}`);
  return parts.join(" · ") || "—";
}

function newsUnavailable(signal: Signal | undefined): boolean {
  return signal?.flags?.news_status === "unavailable";
}

function agentStatus(role: string, step: AgentStep | undefined, run: Run | undefined, signal: Signal | undefined): string {
  if (role === "oracle" && (step?.status === "unavailable" || newsUnavailable(signal)) && step?.status !== "completed") {
    if (step?.status === "unavailable" || newsUnavailable(signal)) return "NO NEWS";
  }
  if (step) return seatLabel(step.status, false);
  if (role === "commander" && run?.status) return seatLabel(run.status, false);
  return "IDLE";
}

function stationLive(id: string, run: Run | undefined, signal: Signal | undefined, open: number, closed: number): { status: string; text: string; meta: string } {
  if (id === "paper") {
    const status = open > 0 ? "OPEN" : closed > 0 ? "DONE" : "IDLE";
    return { status, text: `${open} open · ${closed} closed`, meta: "Outcomes are in R. No cash balance on this feed." };
  }
  if (id === "risk") {
    if (!signal) return { status: "IDLE", text: "No signal selected.", meta: "Validator result is the signal status. Policy edits are not on this desk." };
    const codes = (signal.reason_codes ?? []).filter(Boolean);
    return {
      status: signal.status,
      text: codes.length ? codes.join(", ") : `${signal.short_id} · ${signal.status}`,
      meta: "Validator result is the signal status. Policy edits are not on this desk.",
    };
  }
  if (id === "commander") {
    if (!run) return { status: "IDLE", text: "No run yet.", meta: "Schedules the run. Does not call a model." };
    const text = [run.mode, run.model_path, `${run.tokens} tokens`, run.error].filter((part) => part !== null && part !== "").join(" · ");
    return { status: seatLabel(run.status, false), text: text || run.status, meta: "Schedules the run. Does not call a model." };
  }
  const step = findStep(run, id);
  const status = agentStatus(id, step, run, signal);
  if (!run) return { status, text: "No run yet.", meta: "No model call stored." };
  if (!step) return { status: status === "NO NEWS" ? status : "IDLE", text: status === "NO NEWS" ? "News feed unavailable." : "No report on the latest run.", meta: "No model call stored." };
  const text = [step.summary, step.error].filter((part) => part).join(" · ");
  return { status, text: text || "No written summary.", meta: stepMeta(step) };
}

function stepMeta(step: AgentStep): string {
  const provider = step.provider?.trim();
  if (!provider) return "No model call stored.";
  const tokens = (step.tokens_in ?? 0) + (step.tokens_out ?? 0);
  const parts = [provider];
  if (step.model) parts.push(step.model);
  if (typeof step.latency_ms === "number") parts.push(`${step.latency_ms} ms`);
  parts.push(`${tokens} tok`);
  return parts.join(" · ");
}
