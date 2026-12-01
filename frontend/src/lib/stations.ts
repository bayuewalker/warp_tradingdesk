// Trading-floor layout from the prototype (names, colours, grid positions). Layout only: no market data here.
import type { Station } from "./canvas";

export const STATIONS: Station[] = [
  { n: "ATLAS", tag: "STRUCTURE", role: "FVG & liquidity levels", c: "#f43f5e", x: 20, y: 36, ag: true, s: "XAUUSD" },
  { n: "VANTAGE", tag: "REGIME", role: "Directional bias & trend", c: "#ec4899", x: 60, y: 36, ag: true, s: "BTCUSDT" },
  { n: "COMMANDER", tag: "LEAD", role: "Durable graph scheduler", c: "#e2e8f0", x: 100, y: 36, ag: true, s: "EURUSD" },
  { n: "QUANT", tag: "MATH", role: "Backend R:R & uncertainty", c: "#3b82f6", x: 20, y: 58, ag: true, s: "ETHUSDT" },
  { n: "SENTINEL", tag: "RISK AI", role: "Spread, vol & exposure", c: "#f59e0b", x: 60, y: 58, ag: true, s: "GBPUSD" },
  { n: "ORACLE", tag: "MACRO", role: "Event risk & timestamps", c: "#10b981", x: 100, y: 58, ag: true, s: "XAUUSD" },
  { n: "RISK ENGINE", tag: "POLICY", role: "Deterministic gatekeeper", c: "#fb923c", x: 20, y: 80, s: "USDJPY" },
  { n: "AEGIS", tag: "SYNTHESIS", role: "Final proposal builder", c: "#a78bfa", x: 60, y: 80, ag: true, s: "SOLUSDT" },
  { n: "PAPER ENGINE", tag: "PHASE 2", role: "Deferred · signals only", c: "#facc15", x: 100, y: 80, s: "BTCUSDT" },
];

export const AGENT_NAMES = ["COMMANDER", "VANTAGE", "ATLAS", "ORACLE", "QUANT", "SENTINEL", "AEGIS"];

export const NAV: [string, string][] = [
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
];

export const PHASE2 = "Paper trading is deferred to phase 2 (ADR-005): signals only, no execution";
export const SIM_ONLY = "Failure injection is a test-harness tool (M6 PR-028), not a live control";
