import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stationsQueryKey } from "@/lib/api/queries";
import { createStationRefresher } from "./refresh";

const verdict = (sequence: number) => ({ kind: "verdict", sequence, verdict: {} }) as never;

function spied() {
  const client = new QueryClient();
  const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
  return { client, spy };
}

describe("createStationRefresher", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("turns a burst of verdicts into one leading and one trailing refetch", () => {
    const { client, spy } = spied();
    const refresher = createStationRefresher(client, 1000);
    for (let i = 0; i < 50; i++) refresher.onFrame(verdict(i));
    expect(spy).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1000);
    expect(spy).toHaveBeenCalledTimes(2);
    expect(spy).toHaveBeenLastCalledWith({ queryKey: stationsQueryKey });
  });

  it("refetches once, with no trailing call, for a lone verdict", () => {
    const { client, spy } = spied();
    const refresher = createStationRefresher(client, 1000);
    refresher.onFrame(verdict(0));
    vi.advanceTimersByTime(5000);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("ignores heartbeats and alerts", () => {
    const { client, spy } = spied();
    const refresher = createStationRefresher(client, 1000);
    refresher.onFrame({ kind: "heartbeat", sequence: 0 });
    refresher.onFrame({ kind: "alert", sequence: 1, alert: {} as never });
    vi.advanceTimersByTime(5000);
    expect(spy).not.toHaveBeenCalled();
  });

  it("drops the pending trailing refetch on dispose", () => {
    const { client, spy } = spied();
    const refresher = createStationRefresher(client, 1000);
    refresher.onFrame(verdict(0));
    refresher.onFrame(verdict(1));
    refresher.dispose();
    vi.advanceTimersByTime(5000);
    expect(spy).toHaveBeenCalledTimes(1);
  });
});
