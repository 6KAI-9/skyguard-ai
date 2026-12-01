"use client";

/**
 * Sensor Health (ROADMAP §15.2 row 4): the instruments rather than the weather.
 *
 * One health read per station, fetched in parallel under the same keys Station
 * Detail uses, so moving between the two pages reuses what was already read.
 */
import { useQueries } from "@tanstack/react-query";
import { getJson, type Schemas } from "@/lib/api/client";
import { DETAIL_REFRESH_MS, useStations } from "@/lib/api/queries";
import { PageShell } from "@/components/PageShell";
import { Panel } from "@/components/bento/Panel";
import { Failure, Loading } from "@/components/bento/ReadState";
import { MaintenanceTable } from "./MaintenanceTable";

export function SensorHealth() {
  const stations = useStations();
  const ids = stations.data?.stations.map((s) => s.id) ?? [];
  const healths = useQueries({
    queries: ids.map((id) => ({
      queryKey: ["health", id],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        getJson<Schemas["StationHealth"]>(`/api/v1/stations/${encodeURIComponent(id)}/health`, signal),
      refetchInterval: DETAIL_REFRESH_MS,
    })),
  });
  const loaded = healths.flatMap((q) => (q.data ? [q.data] : []));
  const failed = healths.find((q) => q.isError)?.error ?? null;

  return (
    <PageShell current="/health" title="Sensor health">
      <main className="min-h-0 flex-1 overflow-y-auto grid gap-6 p-6">
        <Panel title="Sensor health">
          {stations.isError ? (
            <Failure error={stations.error} />
          ) : !stations.data || loaded.length < ids.length ? (
            failed ? (
              <Failure error={failed} />
            ) : (
              <Loading what="sensor health" />
            )
          ) : (
            <>
              <p className="px-5 pb-3 text-xs text-muted" style={{ maxWidth: "80ch" }}>
                Health is per sensor, 0 to 100. Drift is the trend in each sensor&apos;s error with its
                interval; time to threshold assumes the trend simply continues, and is not a forecast
                of failure.
              </p>
              <MaintenanceTable healths={loaded} />
            </>
          )}
        </Panel>
      </main>
    </PageShell>
  );
}
