/**
 * The shell every page shares (ADR-0093 sidebar). It replaces AppHeader, so it
 * carries AppHeader's guarantees: the current page is marked, and the stream's
 * state — including a dropped-frame gap — is on every page.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLiveStore } from "@/lib/live/store";
import { PageShell } from "./PageShell";

const STATIONS = { stations: [{ id: "AWS-004", name: "Calcutta / Dum Dum", latitude: 22.6, longitude: 88.4, elevation_m: 6, status: "CRITICAL" }] };

function mount(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("PageShell", () => {
  beforeEach(() => {
    useLiveStore.getState().reset();
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(STATIONS), { status: 200 }))));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("marks the current page and titles it", () => {
    mount(<PageShell current="/health" title="Sensor health">body</PageShell>);
    expect(screen.getByRole("link", { name: "Sensor health" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("heading", { level: 1, name: "Sensor health" })).toBeInTheDocument();
    expect(screen.getByText("body")).toBeInTheDocument();
  });

  it("shows the stream's state on every page", () => {
    mount(<PageShell current="/faultlab" title="FaultLab">x</PageShell>);
    expect(screen.getByText(/reconnecting/i)).toBeInTheDocument();
  });

  it("shows a stream gap even where the page states liveness itself", () => {
    useLiveStore.getState().setConnected(true);
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 0 });
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 4 });
    mount(<PageShell current="/" title="Command Centre" subtitle="9 stations · Live">x</PageShell>);
    expect(screen.getByText(/stream gap/i)).toBeInTheDocument();
  });

  it("opens a station's page from the tree when not on the Command Centre", async () => {
    mount(<PageShell current={null} selected="AWS-004">x</PageShell>);
    expect(await screen.findByRole("link", { name: "AWS-004 Calcutta" })).toHaveAttribute("href", "/stations/AWS-004");
  });
});
