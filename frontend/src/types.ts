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
    profit_factor: number;
    max_drawdown: number;
    edge: { pass: boolean; reasons: string[]; closed: number; thresholds: Record<string, number> };
  };
  agents: { id: string; mode: string; status: string; model_path: string; tokens: number; error: string | null }[];
};

export const token =
  import.meta.env.VITE_API_TOKEN || (import.meta.env.DEV ? "dev-admin-token" : "");
