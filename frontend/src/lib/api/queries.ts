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

/**
 * The lists also reconcile on a slow timer. The socket patches them between
 * reads, but a frame can land while a fetch is in flight and be overwritten, and
 * a read that failed while the backend was down would otherwise never be tried
 * again — leaving "retrying" on screen as a false statement (code review, P8).
 */
export const LIST_RECONCILE_MS = 5000;

export function useStations() {
  return useQuery({
    queryKey: stationsQueryKey,
    queryFn: ({ signal }) => getJson<StationList>("/api/v1/stations", signal),
    refetchInterval: LIST_RECONCILE_MS,
  });
}

export function useAlerts() {
  return useQuery({
    queryKey: alertsQueryKey,
    queryFn: ({ signal }) => getJson<AlertList>("/api/v1/alerts", signal),
    refetchInterval: LIST_RECONCILE_MS,
  });
}

/**
 * Per-station and per-alert reads. The socket does not patch these; they poll
 * at `DETAIL_REFRESH_MS` while their page is open, which at one station's
 * history is one small request every few seconds.
 */
export const DETAIL_REFRESH_MS = 5000;

const id = (value: string) => encodeURIComponent(value);

export const alertQueryKey = (alertId: string) => ["alert", alertId] as const;

export function useStation(stationId: string) {
  return useQuery({
    queryKey: ["station", stationId],
    queryFn: ({ signal }) => getJson<Schemas["StationDetail"]>(`/api/v1/stations/${id(stationId)}`, signal),
    refetchInterval: DETAIL_REFRESH_MS,
  });
}

export function useStationHistory(stationId: string, hours = 24) {
  return useQuery({
    queryKey: ["history", stationId, hours],
    queryFn: ({ signal }) =>
      getJson<Schemas["StationHistory"]>(`/api/v1/stations/${id(stationId)}/history?hours=${hours}`, signal),
    refetchInterval: DETAIL_REFRESH_MS,
  });
}

export function useStationHealth(stationId: string) {
  return useQuery({
    queryKey: ["health", stationId],
    queryFn: ({ signal }) => getJson<Schemas["StationHealth"]>(`/api/v1/stations/${id(stationId)}/health`, signal),
    refetchInterval: DETAIL_REFRESH_MS,
  });
}

export function useStationAlerts(stationId: string) {
  return useQuery({
    queryKey: ["alerts", "station", stationId],
    queryFn: ({ signal }) => getJson<AlertList>(`/api/v1/alerts?station_id=${id(stationId)}`, signal),
    refetchInterval: DETAIL_REFRESH_MS,
  });
}

export function useAlert(alertId: string) {
  return useQuery({
    queryKey: alertQueryKey(alertId),
    queryFn: ({ signal }) => getJson<Schemas["AlertDetail"]>(`/api/v1/alerts/${id(alertId)}`, signal),
  });
}

export function useScenarios() {
  return useQuery({
    queryKey: ["scenarios"],
    queryFn: ({ signal }) => getJson<Schemas["FaultScenarioList"]>("/api/v1/faultlab/scenarios", signal),
    staleTime: Infinity,
  });
}

export function useNetworkConsistency(variable: Schemas["Variable"]) {
  return useQuery({
    queryKey: ["network", variable],
    queryFn: ({ signal }) =>
      getJson<Schemas["NetworkConsistency"]>(`/api/v1/stations/network-consistency?variable=${variable}`, signal),
    refetchInterval: DETAIL_REFRESH_MS,
  });
}
