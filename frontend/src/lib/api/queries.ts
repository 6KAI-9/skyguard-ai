/**
 * Read paths. Every page reads from here, so no page branches on whether a
 * value was fetched or streamed - the socket patches these same caches.
 *
 * The list shapes are the generated contract's own `StationList` and
 * `AlertList`, not re-declared here: ADR-0070 forbids hand-written API types.
 */
import { useQuery } from "@tanstack/react-query";
import { getJson, type Schemas } from "./client";

export const stationsQueryKey = ["stations"] as const;
export const alertsQueryKey = ["alerts"] as const;

export type StationList = Schemas["StationList"];
export type AlertList = Schemas["AlertList"];

export function useStations() {
  return useQuery({
    queryKey: stationsQueryKey,
    queryFn: ({ signal }) => getJson<StationList>("/api/v1/stations", signal),
  });
}

export function useAlerts() {
  return useQuery({
    queryKey: alertsQueryKey,
    queryFn: ({ signal }) => getJson<AlertList>("/api/v1/alerts", signal),
  });
}
