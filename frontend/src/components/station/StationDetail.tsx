"use client";

/**
 * Station Detail (ROADMAP §15.2 row 2): one station, everything we know about it.
 *
 * The variable stack drives the network comparison beside it, so choosing
 * "Humidity" on the stack compares humidity across the network. Charts draw the
 * last 24 hours of observed against expected, and ring the readings that raised
 * an alert. A station nothing has streamed says so in every panel rather than
 * drawing empty axes.
 */
import { useMemo, useState } from "react";
import { useStation, useStationAlerts, useStationHistory } from "@/lib/api/queries";
import type { Sample } from "@/lib/charts/path";
import { VARIABLE_LABEL, VARIABLE_UNIT, VARIABLES } from "@/lib/format/labels";
import { formatIst } from "@/lib/format/time";
import { toStationState } from "@/lib/state/severity";
import { PageShell } from "@/components/PageShell";
import { AlertStream } from "@/components/bento/AlertStream";
import { Panel } from "@/components/bento/Panel";
import { Failure, Loading } from "@/components/bento/ReadState";
import { TimeSeries } from "@/components/charts/TimeSeries";
import { Figure, StateDot } from "@/components/state/Figure";
import { NetworkPanel } from "./NetworkPanel";
import { TwinProfile } from "./TwinProfile";
import { VariableStack } from "./VariableStack";

export function StationDetail({ id }: { id: string }) {
  const station = useStation(id);
  const history = useStationHistory(id);
  const alerts = useStationAlerts(id);
  const [active, setActive] = useState(0);

  const points = useMemo(() => history.data?.points ?? [], [history.data]);
  const series = useMemo(() => {
    const pick = (source: "observed" | "expected") =>
      Object.fromEntries(
        VARIABLES.map((v) => [v, points.map((p): Sample => ({ t: Date.parse(p.timestamp), v: p[source][v] ?? null }))]),
      ) as Record<(typeof VARIABLES)[number], Sample[]>;
    return { observed: pick("observed"), expected: pick("expected") };
  }, [points]);
  const score = useMemo(
    () => points.map((p): Sample => ({ t: Date.parse(p.timestamp), v: p.anomaly_score ?? null })),
    [points],
  );
  const flagged = useMemo(
    () => (alerts.data?.alerts ?? []).map((a) => Date.parse(a.raised_at)),
    [alerts.data],
  );

  if (station.isError || !station.data) {
    return (
      <PageShell current={null} selected={id}>
        <main className="min-h-0 flex-1 overflow-y-auto p-6">
          <Panel title={`Station ${id}`}>
            {station.isError ? <Failure error={station.error} /> : <Loading what="station" />}
          </Panel>
        </main>
      </PageShell>
    );
  }

  const { station: summary, profile, health_by_variable, pressure_reference } = station.data;
  const variable = VARIABLES[active];

  return (
    <PageShell current={null} selected={id}>
      <main className="min-h-0 flex-1 overflow-y-auto grid gap-6 p-6 lg:grid-cols-12">
        <section
          className="flex flex-wrap items-end justify-between gap-6 border border-rule bg-surface px-6 py-5 lg:col-span-12"
          style={{ borderRadius: "var(--sg-radius-card)" }}
        >
          <div>
            <h1 className="text-3xl font-semibold tracking-tight text-text">
              <span style={{ fontVariantNumeric: "tabular-nums" }}>{summary.id}</span>{" "}
              <span className="font-normal text-muted">{summary.name}</span>
            </h1>
            <p className="mt-1 text-sm text-muted">
              {summary.climate_zone ?? "Climate zone not recorded"}, {summary.elevation_m.toFixed(0)} m
              {pressure_reference
                ? `, pressure ${pressure_reference === "MSL" ? "reduced to sea level" : "at station level"}`
                : ""}
            </p>
          </div>
          <dl className="flex gap-10 text-sm">
            <div>
              <dt className="text-xs text-muted">State</dt>
              <dd className="mt-1">
                <StateDot state={toStationState(summary.status)} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Trust</dt>
              <dd className="mt-1 text-2xl font-semibold">
                <Figure value={summary.trust ?? null} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Last report</dt>
              <dd className="mt-1 text-text" style={{ fontVariantNumeric: "tabular-nums" }}>
                {formatIst(summary.last_reported_at) ?? "never reported"}
              </dd>
            </div>
          </dl>
        </section>

        <div className="lg:col-span-4">
          <Panel title="Variables" className="h-full">
            <VariableStack health={health_by_variable ?? {}} series={series.observed} active={active} onChange={setActive} />
          </Panel>
        </div>

        <div className="lg:col-span-8">
          <Panel title="Observed and expected, last 24 hours" className="h-full">
            <div className="grid gap-4 px-5 pb-5">
              {history.isError ? (
                <Failure error={history.error} />
              ) : !history.data ? (
                <Loading what="history" />
              ) : (
                <>
                  {VARIABLES.map((v) => (
                    <TimeSeries
                      key={v}
                      title={VARIABLE_LABEL[v]}
                      unit={VARIABLE_UNIT[v]}
                      height={110}
                      flagged={flagged}
                      series={[
                        { label: "Observed", points: series.observed[v], ink: "var(--sg-text)" },
                        { label: "Expected", points: series.expected[v], ink: "var(--sg-muted)", dashed: true },
                      ]}
                    />
                  ))}
                  <TimeSeries
                    title="Anomaly score"
                    height={90}
                    yDomain={[0, 1]}
                    flagged={flagged}
                    series={[{ label: "Score", points: score, ink: "var(--sg-rule-strong)" }]}
                  />
                </>
              )}
            </div>
          </Panel>
        </div>

        <div className="lg:col-span-4">
          <Panel title="Digital-twin profile" className="h-full">
            <TwinProfile profile={profile} />
          </Panel>
        </div>
        <div className="lg:col-span-4">
          <Panel title="Anomaly history" className="h-full">
            {alerts.isError ? (
              <Failure error={alerts.error} />
            ) : alerts.data ? (
              <AlertStream alerts={alerts.data.alerts} />
            ) : (
              <Loading what="alerts" />
            )}
          </Panel>
        </div>
        <div className="lg:col-span-4">
          <NetworkPanel stationId={summary.id} variable={variable} />
        </div>
      </main>
    </PageShell>
  );
}
