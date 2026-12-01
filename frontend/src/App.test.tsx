import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { App, MODE_LABEL } from "./App";
import { deskFixture } from "./test/fixture";
import { isHeartbeatOnly } from "./lib/api";
import { telegramHtml } from "./views/Signals";

type Handler = () => void;

class FakeEventSource {
  static last: FakeEventSource | null = null;
  handlers: Record<string, Handler[]> = {};
  onerror: Handler | null = null;
  closed = false;
  constructor(public url: string) {
    FakeEventSource.last = this;
  }
  addEventListener(ev: string, h: Handler) {
    (this.handlers[ev] ??= []).push(h);
  }
  emit(ev: string) {
    this.handlers[ev]?.forEach((h) => h());
  }
  close() {
    this.closed = true;
  }
}

function okJson(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
}

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  FakeEventSource.last = null;
});

describe("W.A.R.P dashboard", () => {
  it("always shows the signals-only label", () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
    render(<App />);
    expect(screen.getByTestId("mode-label")).toHaveTextContent(MODE_LABEL);
    expect(MODE_LABEL).toBe("SIGNALS ONLY · NO EXECUTION");
  });

  it("shows an honest empty state, not fake numbers, when the API is down", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
    render(<App />);
    expect(await screen.findByText(/No data shown: offline/)).toBeInTheDocument();
    expect(screen.getByTestId("conn-state")).toHaveTextContent("API OFFLINE");
    expect(screen.getByTestId("last-updated")).toHaveTextContent("—");
  });

  it("renders the overview from /api/v1/desk", async () => {
    const fetchMock = vi.fn(() => okJson(deskFixture()));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    expect(await screen.findByText("Published Today")).toBeInTheDocument();
    expect(screen.getByText("0 / 6")).toBeInTheDocument();
    expect(screen.getByText("0 approved / 3 decisions")).toBeInTheDocument();
    expect(screen.getByText("NVIDIA NIM")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/desk", undefined);
  });

  it("goes live on the SSE hello and refetches on change events", async () => {
    const fetchMock = vi.fn(() => okJson(deskFixture()));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    await screen.findByText("Published Today");
    const es = FakeEventSource.last;
    expect(es?.url).toBe("/api/v1/stream");
    await act(async () => es?.emit("hello"));
    expect(screen.getByTestId("conn-state")).toHaveTextContent("LIVE · SSE");
    const before = fetchMock.mock.calls.length;
    await act(async () => es?.emit("change"));
    expect(fetchMock.mock.calls.length).toBeGreaterThan(before);
  });

  it("falls back to polling when the stream errors", async () => {
    vi.stubGlobal("fetch", vi.fn(() => okJson(deskFixture())));
    render(<App />);
    await screen.findByText("Published Today");
    await act(async () => FakeEventSource.last?.onerror?.());
    expect(screen.getByTestId("conn-state")).toHaveTextContent("POLLING 15s");
  });

  it("navigates all ten prototype views", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => (url.startsWith("/api/v1/desk") ? okJson(deskFixture()) : okJson({ candles: [], events: [], outbox: [], trace: [], decision: null, signal: deskFixture().signals[0] }))));
    render(<App />);
    await screen.findByText("Published Today");
    const views: [string, string][] = [
      ["Market Screener", "Canonical Market Universe & Watchlist"],
      ["AI Agent Room", "Multi-Agent DAG Orchestration & Provider Routing"],
      ["Trading Desk", "W.A.R.P AI Trading Floor · Live Operations"],
      ["Signal Center", "Canonical Signal Registry"],
      ["Paper Trading", "Open Paper Positions"],
      ["Analytics", "Performance by Instrument"],
      ["Risk Control", "Deterministic Server-Side Risk Policy"],
      ["System Monitoring", "Fly.io Process Group Topology"],
      ["Settings", "Provider & Notification Configuration"],
    ];
    for (const [nav, heading] of views) {
      fireEvent.click(screen.getByRole("button", { name: nav }));
      expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    }
  });

  it("keeps paper controls phase-2 and execution connectors disabled", async () => {
    vi.stubGlobal("fetch", vi.fn(() => okJson(deskFixture())));
    render(<App />);
    await screen.findByText("Published Today");
    fireEvent.click(screen.getByRole("button", { name: "Paper Trading" }));
    expect(screen.getByText("Paper engine disabled · signals only (ADR-005)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(screen.getByRole("button", { name: "Connect MT5 · Disabled" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Connect 3Commas · Disabled" })).toBeDisabled();
    expect(screen.getByDisplayValue("nvidia/nemotron-3.5-lightning-30b-a3b")).toBeInTheDocument();
  });

  it("shows signal rows and risk rejections from the API", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => (url === "/api/v1/desk" ? okJson(deskFixture()) : okJson({ signal: deskFixture().signals[0], events: [], decision: { verdict: "REJECTED", reason_codes: ["RR_BELOW_MIN"], risk_reward: [0.78], policy_version: "v" }, outbox: [], trace: [] }))));
    render(<App />);
    await screen.findByText("Published Today");
    fireEvent.click(screen.getByRole("button", { name: "Signal Center" }));
    expect(await screen.findByText("BBBBBBBB")).toBeInTheDocument();
    expect(await screen.findByText("RR_BELOW_MIN")).toBeInTheDocument();
    expect(screen.getByText(/No Telegram message: signal rejected/)).toBeInTheDocument();
  });

  it("throttles heartbeat-only change events", () => {
    expect(isHeartbeatOnly('{"tables":["heartbeats"],"seq":3}')).toBe(true);
    expect(isHeartbeatOnly('{"tables":["heartbeats","signals"],"seq":4}')).toBe(false);
    expect(isHeartbeatOnly(undefined)).toBe(false);
  });

  it("only lets Telegram formatting tags through", () => {
    expect(telegramHtml("<b>XAU</b> <script>x</script> &amp; <code>1</code>")).toBe(
      "<b>XAU</b> &lt;script&gt;x&lt;/script&gt; &amp; <code>1</code>",
    );
  });
});
