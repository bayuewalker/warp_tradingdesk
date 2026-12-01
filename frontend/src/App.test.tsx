import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { App, MODE_LABEL } from "./App";
import { VIEWS } from "./views";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubFetch(impl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(impl));
}

describe("App shell", () => {
  it("always shows the signals-only label", () => {
    stubFetch(() => Promise.reject(new Error("offline")));
    render(<App />);
    expect(screen.getByTestId("mode-label")).toHaveTextContent(MODE_LABEL);
    expect(MODE_LABEL).toBe("SIGNALS ONLY · NO EXECUTION");
  });

  it("has no paper-trading view in the MVP", () => {
    expect(VIEWS.map((v) => v.id)).not.toContain("paper");
  });

  it("switches views from the nav", () => {
    stubFetch(() => Promise.reject(new Error("offline")));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Signal Center" }));
    expect(screen.getByRole("heading", { name: "Signal Center" })).toBeInTheDocument();
  });

  it("renders real health data from /healthz", async () => {
    const body = { status: "ok", version: "0.1.0", mode: "SIGNALS_ONLY", execution: "DISABLED", database_configured: false };
    stubFetch(() => Promise.resolve(new Response(JSON.stringify(body), { status: 200 })));
    render(<App />);
    expect(await screen.findByText("SIGNALS_ONLY")).toBeInTheDocument();
    expect(screen.getByText("not configured")).toBeInTheDocument();
  });

  it("shows the real database round-trip from /readyz", async () => {
    const health = { status: "ok", version: "0.1.0", mode: "SIGNALS_ONLY", execution: "DISABLED", database_configured: true };
    const ready = { status: "ready", database: { status: "ok", schema_version: 2, latency_ms: 12.5 } };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(new Response(JSON.stringify(url === "/readyz" ? ready : health), { status: 200 })),
      ),
    );
    render(<App />);
    expect(await screen.findByText("ok · schema v2 · 12.5 ms")).toBeInTheDocument();
  });

  it("shows a not-ready database state honestly", async () => {
    const health = { status: "ok", version: "0.1.0", mode: "SIGNALS_ONLY", execution: "DISABLED", database_configured: true };
    const ready = { status: "not_ready", database: { status: "schema_behind" } };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(new Response(JSON.stringify(url === "/readyz" ? ready : health), { status: url === "/readyz" ? 503 : 200 })),
      ),
    );
    render(<App />);
    expect(await screen.findByText("schema behind")).toBeInTheDocument();
  });

  it("shows unreachable instead of fake data when the API is down", async () => {
    stubFetch(() => Promise.resolve(new Response("", { status: 503 })));
    render(<App />);
    expect(await screen.findByText(/API unreachable \(HTTP 503\)/)).toBeInTheDocument();
  });
});
