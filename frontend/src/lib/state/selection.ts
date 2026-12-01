/**
 * Which station the Command Centre's inspector, score and verdict strip describe.
 *
 * The operator's choice is held as null until they make one, and resolved
 * against the live list on every render: the default follows the network (the
 * most severe station is the one worth opening on), a choice does not.
 */
import { create } from "zustand";
import type { StationSummary } from "@/lib/api/client";
import { NARRATIVE_STATION } from "@/lib/demo";

const RANK = { NORMAL: 0, WATCH: 1, SUSPICIOUS: 2, CRITICAL: 3 } as const;

type Selection = { stationId: string | null; select: (id: string) => void };

export const useSelection = create<Selection>((set) => ({
  stationId: null,
  select: (stationId) => set({ stationId }),
}));

/**
 * The most severe station, ties to the lower id; the narrative station when none
 * is above normal. An unassessed station is never "most severe": null is not a
 * severity, and opening on it would show an empty inspector as the headline.
 */
export function defaultStation(stations: readonly Pick<StationSummary, "id" | "status">[]): string {
  let best: { id: string; rank: number } | null = null;
  for (const { id, status } of stations) {
    const rank = status ? RANK[status] : -1;
    if (rank <= 0) continue;
    if (!best || rank > best.rank || (rank === best.rank && id < best.id)) best = { id, rank };
  }
  return best?.id ?? NARRATIVE_STATION;
}

export function resolveSelection(
  chosen: string | null,
  stations: readonly Pick<StationSummary, "id" | "status">[],
): string {
  return chosen && stations.some((s) => s.id === chosen) ? chosen : defaultStation(stations);
}
