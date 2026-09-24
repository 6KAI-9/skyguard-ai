/**
 * The entrance and the page's failure states.
 *
 * The cold open must never hold a rehearsal hostage (spec section 7), and a
 * backend that is down must read as down — an empty grid would read as a
 * network with no stations, which is a different and false statement.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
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

describe("CommandCentre", () => {
  it("says the backend is unreachable rather than showing zero stations", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <CommandCentre />
      </QueryClientProvider>,
    );
    expect((await screen.findAllByText(/backend unreachable/i)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("group", { name: /normal/i })).not.toBeInTheDocument();
  });

  it("recovers by itself once the backend comes back, as its retrying message promises", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let up = false;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (!up) return Promise.reject(new TypeError("Failed to fetch"));
        const body = url.endsWith("/stations") ? { stations: [] } : { alerts: [], total: 0 };
        return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <CommandCentre />
      </QueryClientProvider>,
    );
    expect((await screen.findAllByText(/backend unreachable/i)).length).toBeGreaterThan(0);
    up = true;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(await screen.findByText(/no active alerts/i)).toBeInTheDocument();
  });

  it("shows the network once the reads land", async () => {
    const body = (path: string) =>
      path.endsWith("/stations")
        ? {
            stations: [
              {
                id: "AWS-001",
                name: "New Delhi / Palam",
                latitude: 28.6,
                longitude: 77.1,
                elevation_m: 220,
                status: null,
              },
            ],
          }
        : { alerts: [], total: 0 };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(body(url)), { status: 200 }))),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <CommandCentre />
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("row", { name: /AWS-001/ })).toBeInTheDocument();
    expect(screen.getByText(/no active alerts/i)).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /never assessed/i })).toHaveTextContent("1");
  });
});
