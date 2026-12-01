export interface View {
  id: string;
  label: string;
  milestone: string;
  purpose: string;
}

// Signals-only MVP views (ADR-005). The prototype's "Paper Trading" view is deferred to phase 2.
export const VIEWS: readonly View[] = [
  { id: "overview", label: "Overview", milestone: "M5 · PR-022", purpose: "Pipeline status and today's ranked signals." },
  { id: "screener", label: "Market Screener", milestone: "M5 · PR-023", purpose: "Screened candidates from the TradingView scanner." },
  { id: "agents", label: "AI Agent Room", milestone: "M5 · PR-023", purpose: "Structured results from the seven agents." },
  { id: "signals", label: "Signal Center", milestone: "M5 · PR-024", purpose: "Published signals with entry zone, SL, TP and R:R." },
  { id: "risk", label: "Risk Control", milestone: "M4 · PR-018", purpose: "Deterministic Risk Engine decisions and reason codes." },
  { id: "monitor", label: "System Monitoring", milestone: "M5 · PR-026", purpose: "Heartbeats, queue age and provider failover." },
  { id: "settings", label: "Settings", milestone: "M5 · PR-022", purpose: "Read-only configuration view." },
];
