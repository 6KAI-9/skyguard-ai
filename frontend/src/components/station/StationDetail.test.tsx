/**
 * Station Detail's promises: an unassessed station says so per variable and
 * draws no empty axes, the variable stack answers the keyboard, and the network
 * panel withholds z-scores below its coverage minimum while still showing who
 * reported (ADR-0008 — a comparison, never evidence).
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NetworkPanel } from "./NetworkPanel";
import { StationDetail } from "./StationDetail";

const summary = {
  id: "AWS-003",
  name: "Madras / Minambakkam",
  latitude: 13,
  longitude: 80.2,
  elevation_m: 10,
  status: null,
  health: null,
  trust: null,
  last_reported_at: null,
};

const insufficient = {
  timestamp: "2024-01-08T08:00:00Z",
  variable: "temperature",
  reporting_stations: 2,
  minimum_stations: 5,
  sufficient_coverage: false,
  network_median: null,
  network_mad: null,
  deviations: [
    { station_id: "AWS-001", reported: true, value: 21.4, robust_z: null },
    { station_id: "AWS-003", reported: true, value: 27.9, robust_z: null },
    { station_id: "AWS-004", reported: false, value: null, robust_z: null },
  ],
  note: null,
};

function routes(map: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const key = Object.keys(map).find((k) => url.includes(k));
      return Promise.resolve(new Response(JSON.stringify(key ? map[key] : {}), { status: key ? 200 : 404 }));
    }),
  );
}

function renderWithClient(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("StationDetail", () => {
  it("says never assessed per variable, and no readings yet instead of empty charts", async () => {
    routes({
      "/history": { station_id: "AWS-003", start: "x", end: "y", interval_seconds: 3600, downsampled_from: 0, points: [] },
      "/network-consistency": insufficient,
      "/alerts": { alerts: [], total: 0 },
      "/stations/AWS-003": { station: summary, profile: { residual_scale: {} }, health_by_variable: {} },
    });
    renderWithClient(<StationDetail id="AWS-003" />);
    // Level 1: the loading panel's own heading also names the station.
    expect(await screen.findByRole("heading", { level: 1, name: /AWS-003/ })).toBeInTheDocument();
    const stack = screen.getByRole("group", { name: /variables/i });
    expect(within(stack).getAllByText(/never assessed/i).length).toBeGreaterThanOrEqual(1);
    expect((await screen.findAllByText(/no readings yet/i)).length).toBeGreaterThan(0);
  });

  it("moves the variable stack forward on ArrowRight", async () => {
    routes({
      "/history": { station_id: "AWS-003", start: "x", end: "y", interval_seconds: 3600, downsampled_from: 0, points: [] },
      "/network-consistency": insufficient,
      "/alerts": { alerts: [], total: 0 },
      "/stations/AWS-003": { station: summary, profile: { residual_scale: {} }, health_by_variable: {} },
    });
    renderWithClient(<StationDetail id="AWS-003" />);
    const stack = await screen.findByRole("group", { name: /variables/i });
    expect(within(stack).getByRole("heading", { name: "Temperature" })).toHaveAttribute("data-active", "true");
    fireEvent.keyDown(stack, { key: "ArrowRight" });
    expect(within(stack).getByRole("heading", { name: "Pressure" })).toHaveAttribute("data-active", "true");
  });

  it("states the backend's refusal for an unknown station", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: "Unknown station AWS-099." }), { status: 404 }))),
    );
    renderWithClient(<StationDetail id="AWS-099" />);
    expect(await screen.findByText("Unknown station AWS-099.")).toBeInTheDocument();
  });
});

describe("NetworkPanel", () => {
  it("below the coverage minimum, shows who reported and no z-scores", async () => {
    routes({ "/network-consistency": insufficient });
    renderWithClient(<NetworkPanel stationId="AWS-003" variable="temperature" />);
    expect(await screen.findByText(/insufficient network coverage/i)).toBeInTheDocument();
    expect(screen.getByText(/2 of 5/)).toBeInTheDocument();
    expect(screen.getByText("AWS-001")).toBeInTheDocument();
    expect(screen.queryByText(/\bz\b|robust z/i)).not.toBeInTheDocument();
  });

  it("says it is a comparison, not evidence", async () => {
    routes({ "/network-consistency": insufficient });
    renderWithClient(<NetworkPanel stationId="AWS-003" variable="temperature" />);
    expect(await screen.findByText(/never feeds the verdict/i)).toBeInTheDocument();
  });
});
