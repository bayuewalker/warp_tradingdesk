// Shapes of /api/v1/desk and /api/v1/signals/{id}. Every value is read from Postgres by the api.
export type Num = number | null;

export interface Snapshot {
  symbol: string;
  market: string;
  source: string;
  last_price: Num;
  bid: Num;
  ask: Num;
  spread: Num;
  atr: Num;
  last_candle_at: string | null;
  as_of: string;
  session_open: boolean;
  screen: Record<string, unknown> | null;
  age_s: number;
}

export interface Market {
  symbol: string;
  market: string;
  source: string;
  decimals: number;
  unit: string;
  max_spread_atr: number;
  snapshot: Snapshot | null;
}

export interface Candidate {
  event_id: string;
  source: string;
  symbol: string;
  timeframe: string;
  direction_hint: string;
  received_timestamp: string;
  setup: string | null;
  score: Num;
  gate: string | null;
  signal_id: string | null;
  signal_state: string | null;
}

export interface Signal {
  signal_id: string;
  instrument: string;
  market: string;
  timeframe: string;
  state: string;
  side: string | null;
  setup: string | null;
  entry_low: Num;
  entry_high: Num;
  stop_loss: Num;
  take_profits: number[] | null;
  risk_reward: number[] | null;
  confidence_score: Num;
  rank: Num;
  valid_until: string | null;
  published_at: string | null;
  created_at: string;
  updated_at: string;
  score: Num;
  entry_type: string | null;
}

export interface AgentRun {
  agent: string;
  status: string;
  recommendation: string | null;
  confidence_score: Num;
  provider: string;
  model: string | null;
  fallback_used: boolean;
  fallback_reason?: string | null;
  latency_ms: Num;
  tokens?: Num;
  prompt_tokens?: Num;
  completion_tokens?: Num;
  summary: string | null;
  signal_id: string | null;
  finished_at: string | null;
  error?: string | null;
}

export interface ProviderStat {
  provider: string;
  calls: number;
  failures: number;
  fallbacks: number;
  avg_latency_ms: Num;
  tokens: number;
  model: string | null;
}

export interface Outbox {
  outbox_id: string;
  signal_id: string | null;
  status: string;
  idempotency_key: string;
  attempts: number;
  provider_message_id: string | null;
  last_error: string | null;
  created_at: string;
  sent_at: string | null;
  instrument: string | null;
}

export interface Decision {
  decision_id: string;
  signal_id: string;
  verdict: string;
  reason_codes: string[];
  risk_reward: number[];
  decided_at: string;
  instrument: string;
  side: string;
}

export interface TimelineRow {
  ts: string;
  kind: "signal" | "audit";
  symbol: string | null;
  from_state: string | null;
  to_state: string | null;
  actor: string;
  message: string;
  signal_id: string | null;
}

export interface Process {
  group: string;
  alive: number;
  instances: number;
  leader: boolean | null;
  last_seen_at: string;
  age_s: number;
}

export interface Desk {
  generated_at: string;
  mode: string;
  kill_switch: { enabled: boolean; updated_at: string } | null;
  processes: Process[];
  markets: Market[];
  candidates: Candidate[];
  signals: Signal[];
  agents: AgentRun[];
  trace: AgentRun[];
  providers: ProviderStat[];
  provider_config: {
    primary: { provider: string; model: string | null; configured: boolean; daily_calls: number };
    fallback: { provider: string; model: string | null; configured: boolean; daily_calls: number; daily_tokens: number };
    max_analyses_per_hour: number;
  };
  outbox: Outbox[];
  decisions: Decision[];
  rejections: { code: string; n: number }[];
  timeline: TimelineRow[];
  queue: { job_type: string; status: string; n: number }[];
  jobs_last: { job_type: string; status: string; finished_at: string; last_error: string | null }[];
  counts: Record<string, number>;
  analytics: {
    by_state: { state: string; n: number }[];
    by_symbol: { symbol: string; signals: number; published: number; rejected: number; avg_rr: Num; avg_conf: Num }[];
  };
  activity: { bucket: string; candidates: number; decisions: number; published: number }[];
  sparks: Record<string, number[][]>;
  policy: Record<string, number | string>;
  flags: Record<string, boolean>;
  telegram: { configured: boolean; chats: number; min_interval_s: number; max_per_hour: number };
  realtime: { listening: boolean; seq: number };
}

export interface SignalDetail {
  signal: Signal & { score_components: Record<string, number> | null; proposal: Record<string, unknown> | null };
  events: { sequence: number; from_state: string; to_state: string; reason: string; actor: string; occurred_at: string }[];
  decision: { verdict: string; reason_codes: string[]; risk_reward: number[]; policy_version: string } | null;
  outbox: {
    status: string;
    idempotency_key: string;
    attempts: number;
    provider_message_id: string | null;
    last_error: string | null;
    sent_at: string | null;
    text: string | null;
  }[];
  trace: AgentRun[];
}
