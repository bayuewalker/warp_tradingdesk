export type Market = "gold" | "forex" | "crypto";

export type Signal = {
  signal_id: string;
  short_id: string;
  symbol: string;
  market: Market;
  timeframe: string;
  direction: "LONG" | "SHORT";
  reference_price: number;
  atr: number;
  entry: { type: string; price: number; valid_until: string | null };
  stop_loss: number;
  take_profit: { price: number; r: number }[];
  risk_reward: number;
  confidence: number;
  rank: number;
  status: string;
  created_at?: string;
  reason_codes?: string[];
  rationale: Record<string, string>;
  flags: Record<string, unknown>;
  agents: { mode: string; model_path: string; risk_votes: Record<string, string> };
  prefilter: { score: number; version: string };
};

export type Candle = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
};

export type Candidate = {
  symbol: string;
  market: Market;
  direction: string | null;
  score: number;
  selected: boolean;
  flags: Record<string, unknown>;
  components: Record<string, number>;
};

export type Desk = {
  paused: boolean;
  signals: Signal[];
  screener: { cycle_id: string | null; candidates: Candidate[] };
  performance: {
    count: number;
    win_rate: number;
    expectancy: number;
    average_r: number;
    profit_factor: number;
    max_drawdown: number;
    realised_r: number | null;
    partial_realised_r: number | null;
    unrealised_r: number | null;
    equity_curve: { at: string; equity_r: number }[];
    by_symbol: { name: string; count: number; average_r: number; win_rate: number }[];
    by_timeframe: { name: string; count: number; average_r: number; win_rate: number }[];
    trades: { symbol: string; timeframe: string; realised_r: number; close_reason: string; at: string }[];
    lifecycle: Record<string, number>;
    edge: { pass: boolean; reasons: string[]; closed: number; thresholds: Record<string, number>; mean_ci?: number[] };
  };
  agents: {
    id: string;
    mode: string;
    status: string;
    model_path: string;
    tokens: number;
    error: string | null;
    started_at?: string;
    duration_ms?: number;
    steps?: AgentStep[];
  }[];
};

export type AgentStep = {
  agent: string;
  status: string;
  provider?: string;
  model?: string;
  latency_ms?: number;
  tokens_in?: number;
  tokens_out?: number;
  error?: string | null;
  summary?: string;
  started_at?: string;
  finished_at?: string;
};

export const token =
  import.meta.env.VITE_API_TOKEN || (import.meta.env.DEV ? "dev-admin-token" : "");
