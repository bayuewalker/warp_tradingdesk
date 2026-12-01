import { describe, expect, it } from "vitest";

// Every application source file (tests and test fixtures excluded).
const SOURCES = import.meta.glob(["./**/*.{ts,tsx}", "!./**/*.test.{ts,tsx}", "!./test/**", "!./test-setup.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const DATA_KEYS = "price|last_price|bid|ask|entry|entry_low|entry_high|stop_loss|take_profit|take_profits|tp|sl|pnl|score|confidence|confidence_score|risk_reward|rr|equity|cash|atr|spread|calls|tokens|latency_ms";

export const RULES: [string, RegExp][] = [
  ["random numbers", /Math\.random\s*\(/],
  ["numeric literal assigned to a market/signal data key", new RegExp(`[{,]\\s*["']?(${DATA_KEYS})["']?\\s*:\\s*\\[?\\s*-?\\d`)],
  ["hardcoded price-like array", /\[\s*-?\d+\.\d+\s*,\s*-?\d+\.\d+\s*,\s*-?\d+\.\d+/],
  ["seeded / demo / mock dataset", /\b(seed|seeded|demo|mock|fake|sample)(Data|Rows|Signals|Ledger|Trades|Candles|Events)?\s*[:=]\s*[[{]/i],
  ["hardcoded instrument dataset", /\[\s*\[\s*["'](XAUUSD|BTCUSD|EURUSD|GBPUSD|USDJPY|ETHUSD)/],
];

describe("no hardcoded sample data in the dashboard", () => {
  it("scans the real component sources", () => {
    const files = Object.keys(SOURCES);
    expect(files.length).toBeGreaterThan(10);
    expect(files.some((f) => f.includes("views/Desk.tsx"))).toBe(true);
  });

  it("finds no sample arrays, seeded ledgers or random data in components", () => {
    const hits: string[] = [];
    for (const [file, src] of Object.entries(SOURCES)) {
      for (const [name, re] of RULES) {
        const m = src.match(re);
        if (m) hits.push(`${file}: ${name}: ${m[0]}`);
      }
    }
    expect(hits).toEqual([]);
  });

  it("would catch the prototype's seeded data", () => {
    const prototypeSnippets = [
      'XAUUSD: { p: 2650, atr: 7.9, sp: 0.35 }, { sym: "X", score: 82 }',
      '[["XAUUSD", "LONG", 1.9], ["BTCUSD", "SHORT", -1]]',
      "const o = p, cl = o + (Math.random() - 0.5) * x.atr;",
      "const mockSignals = [{ id: 1 }]",
      "const H = [2650.1, 2651.3, 2649.8]",
    ];
    for (const s of prototypeSnippets) expect(RULES.some(([, re]) => re.test(s)), s).toBe(true);
  });
});
