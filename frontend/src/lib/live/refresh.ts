/**
 * Station rows follow the stream by refetch, never by guesswork (ADR-0077).
 *
 * A row's status, health and trust are backend computations over many verdicts,
 * so a verdict frame is treated as news that the row changed, not as the new
 * row. It schedules a refetch of the station list, throttled so a burst of
 * frames is one request at the start and one at the end: the leading call makes
 * the first change visible at once, the trailing call makes sure the last one
 * is never left unreflected.
 */
import type { QueryClient } from "@tanstack/react-query";
import { stationsQueryKey } from "@/lib/api/queries";
import type { LiveFrame } from "./store";

/** At most one station refetch per interval. A chosen pace, not a measurement. */
export const STATION_REFRESH_MS = 1000;

export function createStationRefresher(client: QueryClient, intervalMs = STATION_REFRESH_MS) {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let pending = false;

  const refetch = () => void client.invalidateQueries({ queryKey: stationsQueryKey });

  const settle = () => {
    timer = null;
    if (!pending) return;
    pending = false;
    refetch();
    timer = setTimeout(settle, intervalMs);
  };

  return {
    onFrame(frame: LiveFrame): void {
      if (frame.kind !== "verdict") return;
      if (timer) {
        pending = true;
        return;
      }
      refetch();
      timer = setTimeout(settle, intervalMs);
    },
    dispose(): void {
      if (timer) clearTimeout(timer);
      timer = null;
      pending = false;
    },
  };
}
