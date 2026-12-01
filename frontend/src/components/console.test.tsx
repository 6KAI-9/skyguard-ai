/**
 * The entrance and the page's failure states.
 *
 * The cold open must never hold a rehearsal hostage (spec section 7), and a
 * backend that is down must read as down — an empty grid would read as a
 * network with no stations, which is a different and false statement.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLiveStore } from "@/lib/live/store";
import { useSelection } from "@/lib/state/selection";
import { ColdOpen } from "./ColdOpen";
import { CommandCentre } from "./CommandCentre";

function reducedMotion(matches: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockReturnValue({ matches, addEventListener() {}, removeEventListener() {} }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("ColdOpen", () => {
  it("is skippable on click", () => {
    reducedMotion(false);
    const onDone = vi.fn();
    render(<ColdOpen onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("is skippable from the keyboard", () => {
    reducedMotion(false);
    const onDone = vi.fn();
    render(<ColdOpen onDone={onDone} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onDone).toHaveBeenCalled();
  });

  it("ends by itself", () => {
    reducedMotion(false);
    vi.useFakeTimers();
    const onDone = vi.fn();
    render(<ColdOpen onDone={onDone} />);
    act(() => vi.advanceTimersByTime(10_000));
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("does not play at all under reduced motion", () => {
    reducedMotion(true);
    const onDone = vi.fn();
    render(<ColdOpen onDone={onDone} />);
    expect(onDone).toHaveBeenCalled();
  });
});

const STATIONS = [
  { id: "AWS-001", name: "New Delhi / Palam", latitude: 28.56, longitude: 77.11, elevation_m: 233, status: "NORMAL", health: 90, trust: 85 },
  { id: "AWS-004", name: "Calcutta / Dum Dum", latitude: 22.65, longitude: 88.45, elevation_m: 6, status: "CRITICAL", health: 98, trust: 61 },
  { id: "AWS-009", name: "Ahmadabad", latitude: 23.07, longitude: 72.63, elevation_m: 55, status: null },
];

function api(stations: unknown[] = STATIONS) {
  return vi.fn((url: string) => {
    const path = new URL(url, "http://x").pathname;
    const body = path.endsWith("/stations")
      ? { stations }
      : path.endsWith("/history")
        ? { station_id: "AWS-004", start: "", end: "", interval_seconds: 3600, downsampled_from: 0, points: [] }
        : { alerts: [], total: 0 };
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  });
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CommandCentre />
    </QueryClientProvider>,
  );
}

describe("CommandCentre", () => {
  beforeEach(() => {
    useSelection.setState({ stationId: null });
    useLiveStore.getState().reset();
  });

  it("says the backend is unreachable rather than showing zero stations", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    mount();
    expect((await screen.findAllByText(/backend unreachable/i)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /AWS-00/ })).not.toBeInTheDocument();
  });

  it("recovers by itself once the backend comes back, as its retrying message promises", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let up = false;
    const live = api();
    vi.stubGlobal("fetch", vi.fn((url: string) => (up ? live(url) : Promise.reject(new TypeError("Failed to fetch")))));
    mount();
    expect((await screen.findAllByText(/backend unreachable/i)).length).toBeGreaterThan(0);
    up = true;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(await screen.findByText("No alerts raised")).toBeInTheDocument();
  });

  it("shows the network, summarised in words, once the reads land", async () => {
    vi.stubGlobal("fetch", api());
    mount();
    expect(await screen.findByRole("button", { name: "AWS-009 Ahmadabad, never assessed" })).toBeInTheDocument();
    expect(screen.getByText(/^3 stations · 1 normal, 1 critical, 1 not yet assessed · /)).toBeInTheDocument();
  });

  it("opens on the most severe station and follows the operator's choice", async () => {
    vi.stubGlobal("fetch", api());
    mount();
    const inspector = await screen.findByRole("region", { name: "Selected station" });
    expect(within(inspector).getByText("AWS-004 · Calcutta / Dum Dum")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^AWS-001 New Delhi/ }));
    expect(within(screen.getByRole("region", { name: "Selected station" })).getByText("AWS-001 · New Delhi / Palam")).toBeInTheDocument();
    expect(screen.getByText("Waiting for the next reading from AWS-001", { selector: "section[aria-label='Latest verdict'] p" })).toBeInTheDocument();
  });

  it("switches the hero between the map and the station table", async () => {
    vi.stubGlobal("fetch", api());
    mount();
    await screen.findByRole("button", { name: /AWS-004 Calcutta/ });
    fireEvent.click(screen.getByRole("button", { name: "Data" }));
    expect(screen.getByRole("row", { name: /AWS-004/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Data" })).toHaveAttribute("aria-pressed", "true");
  });
});
