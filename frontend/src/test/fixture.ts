// Test-only API response used to check rendering. Never imported by application code.
import type { Desk } from "../lib/types";

export function deskFixture(over: Partial<Desk> = {}): Desk {
  const now = new Date().toISOString();
  return {
    generated_at: now,
    mode: "SIGNALS_ONLY",
    kill_switch: { enabled: false, updated_at: now },
    processes: [{ group: "worker", alive: 1, instances: 1, leader: null, last_seen_at: now, age_s: 3 }],
    markets: [
      {
        symbol: "XAUUSD", market: "METAL", source: "DERIV", decimals: 2, unit: "oz", max_spread_atr: 0.25,
        snapshot: { symbol: "XAUUSD", market: "METAL", source: "DERIV", last_price: 3637.75, bid: null, ask: null, spread: null,
          atr: 9.8, last_candle_at: now, as_of: now, session_open: true, screen: null, age_s: 12 },
      },
    ],
    candidates: [
      { event_id: "aaaaaaaa-0000-0000-0000-000000000001", source: "TRADINGVIEW_SCANNER", symbol: "XAUUSD", timeframe: "H1",
        direction_hint: "BULLISH", received_timestamp: now, setup: "EMA 20/50/200 trend continuation", score: 79, gate: "PASSED",
        signal_id: "bbbbbbbb-0000-0000-0000-000000000001", signal_state: "REJECTED" },
    ],
    signals: [
      { signal_id: "bbbbbbbb-0000-0000-0000-000000000001", instrument: "XAUUSD", market: "METAL", timeframe: "H1", state: "REJECTED",
        side: "LONG", setup: "EMA trend", entry_low: 3636.1, entry_high: 3637.1, stop_loss: 3620.5, take_profits: [3650.2],
        risk_reward: [0.78], confidence_score: 61, rank: null, valid_until: now, published_at: null, created_at: now, updated_at: now,
        score: 79, entry_type: "LIMIT" },
    ],
    agents: [
      { agent: "AEGIS", status: "COMPLETED", recommendation: "WAIT", confidence_score: 52, provider: "NVIDIA",
        model: "nvidia/nemotron-3.5-lightning-30b-a3b", fallback_used: false, latency_ms: 1649, tokens: 1300,
        summary: "Mixed evidence; wait.", signal_id: "bbbbbbbb-0000-0000-0000-000000000001", finished_at: now },
    ],
    trace: [],
    providers: [{ provider: "NVIDIA", calls: 9, failures: 0, fallbacks: 0, avg_latency_ms: 2400, tokens: 11000, model: "nvidia/nemotron-3.5-lightning-30b-a3b" }],
    provider_config: {
      primary: { provider: "NVIDIA", model: "nvidia/nemotron-3.5-lightning-30b-a3b", configured: true, daily_calls: 600 },
      fallback: { provider: "OPENROUTER", model: "deepseek/deepseek-chat-v3.1", configured: true, daily_calls: 50, daily_tokens: 150000 },
      max_analyses_per_hour: 8,
    },
    outbox: [],
    decisions: [{ decision_id: "d1", signal_id: "bbbbbbbb-0000-0000-0000-000000000001", verdict: "REJECTED",
      reason_codes: ["RR_BELOW_MIN"], risk_reward: [0.78], decided_at: now, instrument: "XAUUSD", side: "LONG" }],
    rejections: [{ code: "RR_BELOW_MIN", n: 3 }],
    timeline: [{ ts: now, kind: "signal", symbol: "XAUUSD", from_state: "VALIDATING", to_state: "REJECTED", actor: "RISK_ENGINE",
      message: "RR_BELOW_MIN", signal_id: "bbbbbbbb-0000-0000-0000-000000000001" }],
    queue: [],
    jobs_last: [],
    counts: { candidates_total: 4, candidates_today: 4, candidates_passed: 3, signals_total: 1, signals_active: 0, signals_running: 0,
      published_today: 0, published_total: 0, decisions_total: 3, decisions_approved: 0, outbox_pending: 0, outbox_sent: 0, agent_runs_total: 21 },
    analytics: { by_state: [{ state: "REJECTED", n: 1 }], by_symbol: [{ symbol: "XAUUSD", signals: 1, published: 0, rejected: 1, avg_rr: 0.78, avg_conf: 61 }] },
    activity: [],
    sparks: {},
    policy: { version: "risk-policy-2026.12-v1", min_rr: 2, stop_min_atr: 0.5, stop_max_atr: 3, target_max_atr: 12, max_spread_atr: 0.25,
      max_data_age_s: 7200, max_active: 3, max_daily: 6, max_correlated: 2, cooldown_bars: 6, min_confidence: 60, screen_threshold: 65, screen_cooldown_h: 6 },
    flags: { PIPELINE_ENABLED: true, TELEGRAM_DELIVERY_ENABLED: true, PAPER_TRADING_ENABLED: false, LIVE_EXECUTION_ENABLED: false,
      MT5_EXECUTION_ENABLED: false, THREECOMMAS_EXECUTION_ENABLED: false },
    telegram: { configured: true, chats: 1, min_interval_s: 5, max_per_hour: 12 },
    realtime: { listening: true, seq: 1 },
    ...over,
  };
}
