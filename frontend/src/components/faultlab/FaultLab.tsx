"use client";

/**
 * FaultLab (ROADMAP §15.2 row 5): fault the live stream on purpose and watch
 * the system catch it.
 *
 * The station defaults to the narrative station (spec section 8), which is the
 * one the simulator streams. The scenario list is every scenario FaultLab ships
 * (ADR-0066); sealed ones are shown, marked and disabled, because the backend
 * refuses them and a control that looks usable and is not would be a lie. Any
 * refusal is shown in the backend's words.
 */
import { useState } from "react";
import type { Schemas } from "@/lib/api/client";
import { useInject } from "@/lib/api/mutations";
import { useScenarios, useStations } from "@/lib/api/queries";
import { NARRATIVE_STATION } from "@/lib/demo";
import { BAND_LABEL, FAULT_LABEL, VARIABLE_LABEL, VARIABLES } from "@/lib/format/labels";
import { AppHeader } from "@/components/AppHeader";
import { Panel } from "@/components/bento/Panel";
import { Failure, Loading } from "@/components/bento/ReadState";
import { InjectButton } from "./InjectButton";
import { LatencyReadout } from "./LatencyReadout";

type FaultType = Schemas["FaultType"];
type Band = Schemas["SeverityBand"];

const FIELD =
  "mt-1 w-full rounded-full border border-rule bg-control px-4 py-2 text-sm text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

export function FaultLab() {
  const stations = useStations();
  const scenarios = useScenarios();
  const inject = useInject();

  const [station, setStation] = useState(NARRATIVE_STATION);
  const [faultType, setFaultType] = useState<FaultType>("SPIKE");
  const [band, setBand] = useState<Band>("severe");
  const [variable, setVariable] = useState<Schemas["Variable"] | "">("temperature");
  const [duration, setDuration] = useState("");
  const [ackAt, setAckAt] = useState<number | null>(null);

  const stationIds = stations.data?.stations.map((s) => s.id) ?? [NARRATIVE_STATION];

  const fire = () =>
    inject.mutate(
      {
        station_id: station,
        fault_type: faultType,
        severity_band: band,
        variable: variable || null,
        duration_minutes: duration ? Number(duration) : null,
      },
      { onSuccess: () => setAckAt(Date.now()) },
    );

  const choose = (scenario: Schemas["FaultScenario"]) => {
    setFaultType(scenario.fault_type);
    const bands = scenario.severity_bands ?? [];
    if (bands.length > 0 && !bands.includes(band)) setBand(bands[0]);
    const variables = scenario.variables ?? [];
    if (variables.length > 0) setVariable(variables[0]);
  };

  return (
    <>
      <AppHeader current="/faultlab" />
      <main className="grid gap-3 p-3 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <Panel title="Inject a fault into the live stream" className="h-full">
            <div className="grid gap-6 px-5 pb-6">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="text-xs text-muted">
                  Station
                  <select aria-label="Station" className={FIELD} value={station} onChange={(e) => setStation(e.target.value)}>
                    {stationIds.map((id) => (
                      <option key={id} value={id}>
                        {id}
                        {id === NARRATIVE_STATION ? " (streaming)" : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="text-xs text-muted">
                  Fault
                  <select aria-label="Fault" className={FIELD} value={faultType} onChange={(e) => setFaultType(e.target.value as FaultType)}>
                    {(Object.keys(FAULT_LABEL) as FaultType[]).map((f) => (
                      <option key={f} value={f}>
                        {FAULT_LABEL[f]}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="text-xs text-muted">
                  Severity
                  <select aria-label="Severity" className={FIELD} value={band} onChange={(e) => setBand(e.target.value as Band)}>
                    {(Object.keys(BAND_LABEL) as Band[]).map((b) => (
                      <option key={b} value={b}>
                        {BAND_LABEL[b]}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="text-xs text-muted">
                  Variable
                  <select
                    aria-label="Variable"
                    className={FIELD}
                    value={variable}
                    onChange={(e) => setVariable(e.target.value as Schemas["Variable"] | "")}
                  >
                    <option value="">Let FaultLab choose</option>
                    {VARIABLES.map((v) => (
                      <option key={v} value={v}>
                        {VARIABLE_LABEL[v]}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="text-xs text-muted">
                  Duration in minutes
                  <input
                    className={FIELD}
                    aria-label="Duration in minutes"
                    type="number"
                    min={1}
                    inputMode="numeric"
                    placeholder="The fault's own length"
                    value={duration}
                    onChange={(e) => setDuration(e.target.value)}
                  />
                </label>
              </div>

              <div className="flex flex-wrap items-center gap-6">
                <InjectButton pending={inject.isPending} pulseKey={inject.data?.injection_id ?? null} onInject={fire} />
                {inject.isError ? (
                  <p role="alert" className="max-w-md text-sm text-text">
                    {inject.error.message}
                  </p>
                ) : inject.data ? (
                  <p className="text-xs text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
                    Accepted as {inject.data.injection_id}, seed {inject.data.seed}.
                  </p>
                ) : null}
              </div>
            </div>
          </Panel>
        </div>

        <div className="lg:col-span-5">
          <Panel title="Detection" className="h-full">
            <div className="px-5 pb-6">
              {inject.data && ackAt !== null ? (
                <LatencyReadout key={inject.data.injection_id} ack={inject.data} ackAt={ackAt} />
              ) : (
                <p className="text-sm text-muted">
                  Inject a fault and the time it takes the system to flag it appears here.
                </p>
              )}
            </div>
          </Panel>
        </div>

        <div className="lg:col-span-12">
          <Panel title="Scenarios">
            {scenarios.isError ? (
              <Failure error={scenarios.error} />
            ) : !scenarios.data ? (
              <Loading what="scenarios" />
            ) : (
              <ul className="grid gap-2 px-5 pb-5 sm:grid-cols-2 lg:grid-cols-3">
                {scenarios.data.scenarios.map((scenario) => (
                  <li key={scenario.id}>
                    <button
                      type="button"
                      disabled={scenario.sealed}
                      onClick={() => choose(scenario)}
                      className="flex h-full w-full flex-col items-start gap-1 border border-rule px-4 py-3 text-left hover:border-rule-strong disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                      style={{ borderRadius: "var(--sg-radius-badge)" }}
                    >
                      <span className="text-sm font-medium text-text">{scenario.name}</span>
                      <span className="text-xs text-muted">{scenario.description}</span>
                      <span className="text-xs text-muted">
                        {FAULT_LABEL[scenario.fault_type]}
                        {scenario.sealed ? ", sealed test scenario" : ""}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </main>
    </>
  );
}
