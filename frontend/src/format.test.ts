import assert from "node:assert/strict";
import test from "node:test";

import { formatClock, formatPercent, formatR, formatStamp, seatLabel } from "./format.ts";

test("agent labels distinguish finished, failed, and unavailable", () => {
  assert.equal(seatLabel(undefined, true), "OFFLINE");
  assert.equal(seatLabel(undefined, false), "IDLE");
  assert.equal(seatLabel("completed", false), "DONE");
  assert.equal(seatLabel("failed", false), "FAILED");
  assert.equal(seatLabel("unavailable", false), "UNAVAILABLE");
  assert.equal(seatLabel("running", false), "RUNNING");
});

test("formats stay numeric and do not invent a clock", () => {
  assert.equal(formatR(1.25), "1.25R");
  assert.equal(formatPercent(0.5), "50.0%");
  assert.equal(formatStamp(undefined), "—");
  assert.equal(formatStamp("not-a-date"), "—");
  assert.equal(formatStamp("2026-01-07T15:00:00.000Z"), "2026-01-07 15:00 UTC");
  assert.equal(formatClock(new Date("2026-01-07T15:04:05.000Z")), "15:04:05 UTC");
});
