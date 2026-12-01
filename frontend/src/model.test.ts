import assert from "node:assert/strict";
import test from "node:test";

import {
  buildStations,
  cashTile,
  closedStat,
  meanBand,
  providersSeen,
  providerRows,
  queueTile,
  realisedTile,
  recordLabel,
  routeLabel,
  sampleNote,
  screenerTile,
  telegramPreview,
  tickerItems,
} from "./model.ts";
import type { Desk, Signal } from "./types.ts";

function emptyDesk(): Desk {
  return {
    paused: false,
    signals: [],
    screener: { cycle_id: null, candidates: [] },
    performance: {
      count: 0,
      win_rate: 0,
      expectancy: 0,
      average_r: 0,
      profit_factor: 0,
      max_drawdown: 0,
      realised_r: null,
      partial_realised_r: null,
      unrealised_r: null,
      equity_curve: [],
      by_symbol: [],
      by_timeframe: [],
      trades: [],
      lifecycle: {},
      edge: {
        pass: false,
        reasons: ["SAMPLE"],
        closed: 0,
        thresholds: { min_closed: 100, min_expectancy: 0.15, min_profit_factor: 1.3, max_symbol_share: 0.4, min_positive_groups: 2 },
        mean_ci: [0, 0],
      },
    },
    agents: [],
  };
}

test("empty performance is not rendered as a measured zero", () => {
  assert.equal(closedStat("live", 0, 0, "r").value, "—");
  assert.equal(closedStat("live", 0, 0, "percent").value, "—");
  assert.equal(realisedTile("live", 0, null).value, "—");
  assert.equal(meanBand(0, [0, 0]), "—");
  assert.equal(recordLabel(0, []), "—");
  assert.equal(cashTile().value, "—");
  assert.equal(cashTile().sub.includes("$"), false);
  assert.equal(queueTile().value, "—");
});

test("a live partial is shown and a stub route is not called NVIDIA", () => {
  assert.equal(realisedTile("live", 0, 0.4).value, "0.40R");
  assert.equal(routeLabel("stub"), "STUB");
  assert.equal(routeLabel("primary"), "NVIDIA");
  assert.deepEqual(providersSeen({ model_path: "stub", steps: [{ provider: "nvidia" }] }), { nvidia: false, openrouter: false, stub: true });
  assert.deepEqual(providersSeen({ model_path: "primary", steps: [] }), { nvidia: true, openrouter: false, stub: false });
  assert.deepEqual(providerRows([{ agent: "VANTAGE", status: "completed", summary: "quiet" }]), []);
});

test("screener and sample copy stay on the payload", () => {
  const desk = emptyDesk();
  assert.equal(screenerTile("live", desk).value, "—");
  assert.equal(screenerTile("offline", null).value, "—");
  assert.equal(sampleNote(0, 100, false), "n < 100 · not a measured edge");
  assert.equal(sampleNote(100, 100, true), "Edge gate passed");
  assert.deepEqual(tickerItems(desk), []);
});

test("stations do not invent a cash book", () => {
  const offline = buildStations("offline", null, undefined, undefined);
  assert.equal(offline.length, 9);
  assert.equal(offline.every((station) => station.status === "OFFLINE"), true);
  const live = buildStations("live", emptyDesk(), undefined, undefined);
  const paper = live.find((station) => station.id === "paper");
  assert.equal(paper?.text, "0 open · 0 closed");
  assert.equal(paper?.text.includes("$"), false);
  assert.equal(paper?.meta.includes("No cash balance"), true);
  const commander = live.find((station) => station.id === "commander");
  assert.match(commander?.meta ?? "", /does not call a model/i);
});

test("telegram preview is the signal row, not an order ticket", () => {
  const signal = {
    short_id: "ABCD1234",
    symbol: "XAU/USD",
    direction: "LONG",
    entry: { type: "LIMIT", price: 2650.25, valid_until: null },
    stop_loss: 2640,
    take_profit: [{ price: 2670.5, r: 2 }],
    risk_reward: 2,
    confidence: 71,
    status: "PUBLISHED",
  } as Signal;
  const text = telegramPreview(signal);
  assert.match(text, /XAU\/USD/);
  assert.match(text, /does not place an order/i);
  assert.equal(text.includes("$"), false);
});
