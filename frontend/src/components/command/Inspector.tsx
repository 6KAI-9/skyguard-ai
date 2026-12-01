/**
 * The selected station: who it is, its state and what was flagged, each
 * measured variable inside its own last 24 hours, and its health and trust.
 *
 * Readings come from the newest verdict; ranges from the station's 24-hour
 * history. A corrected value is shown only when the correction was applied,
 * and always beside the raw reading it replaces — the raw observation is never
 * hidden (ROADMAP §16, "raw never mutated").
 */
import type { InferenceVerdict, Schemas, StationSummary } from "@/lib/api/client";
import { Card } from "@/components/ui/Card";
import { RangeMeter } from "@/components/ui/RangeMeter";
import { RingGauge } from "@/components/ui/RingGauge";
import { QC_LABEL, ROOT_CAUSE_LABEL, VARIABLE_LABEL } from "@/lib/format/labels";
import { stateColour, stateWord, titleCase } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";

type Variable = Schemas["Variable"];
type Range = { low: number | null; high: number | null; mean: number | null };

export function rangeOf(history: Schemas["StationHistory"] | undefined, variable: Variable): Range {
  const values = (history?.points ?? [])
    .map((p) => p.observed[variable])
    .filter((v): v is number => v !== null && v !== undefined);
  if (values.length === 0) return { low: null, high: null, mean: null };
  return {
    low: Math.min(...values),
    high: Math.max(...values),
    mean: values.reduce((a, b) => a + b, 0) / values.length,
  };
}

const one = (v: number | null | undefined, unit: string, digits = 1) =>
  v === null || v === undefined ? "—" : `${v.toFixed(digits)} ${unit}`;

type Props = {
  station: StationSummary;
  verdict: InferenceVerdict | null;
  history: Schemas["StationHistory"] | undefined;
};

export function Inspector({ station, verdict, history }: Props) {
  const state = toStationState(station.status);
  const flagged = verdict?.anomaly.flagged ? verdict : null;
  const faulty = flagged?.root_cause.faulty_variable ?? null;
  const hotColour = flagged ? stateColour(toStationState(flagged.anomaly.severity)) : null;
  const hot = (variable: Variable) => (faulty === variable ? hotColour : null);
  const correction = verdict?.correction.applied ? verdict.correction : null;
  const qc = (variable: Variable) => (verdict ? QC_LABEL[verdict.qc_flags[variable]] : "—");
  const [t, p, rh] = [rangeOf(history, "temperature"), rangeOf(history, "pressure"), rangeOf(history, "humidity")];
  const corrected = (variable: Variable, unit: string): [string, string][] =>
    correction && faulty === variable && correction.value !== null && correction.value !== undefined
      ? [
          ["Corrected", one(correction.value, unit)],
          ...(correction.prediction_interval
            ? [["Band", `${correction.prediction_interval[0].toFixed(1)} – ${correction.prediction_interval[1].toFixed(1)}`] as [string, string]]
            : []),
        ]
      : [];

  return (
    <Card label="Selected station">
      <p className="text-[17px] font-medium text-text">
        {station.id} · {station.name}
      </p>
      <div className="mb-3 mt-3 flex flex-wrap gap-2 text-sm">
        <span
          data-chip
          className="rounded-[var(--sg-radius-control)] px-3 py-1 text-text"
          style={{ background: `color-mix(in srgb, ${stateColour(state)} 35%, transparent)` }}
        >
          {titleCase(stateWord(state))}
        </span>
        {faulty ? (
          <span data-chip className="rounded-[var(--sg-radius-control)] bg-control px-3 py-1 text-soft">
            {VARIABLE_LABEL[faulty]}
          </span>
        ) : null}
        {flagged ? (
          <span data-chip className="rounded-[var(--sg-radius-control)] bg-control px-3 py-1 text-soft">
            {ROOT_CAUSE_LABEL[flagged.root_cause.type]}
          </span>
        ) : null}
      </div>
      <RangeMeter
        label="Temperature"
        unit="°C"
        digits={1}
        value={verdict?.observed.temperature ?? null}
        low={t.low}
        high={t.high}
        hot={hot("temperature")}
        details={[
          ["Raw reading", one(verdict?.observed.temperature, "°C")],
          ...corrected("temperature", "°C"),
          ["Dew point", one(verdict?.derived.dew_point, "°C")],
          ["QC flag", qc("temperature")],
        ]}
      />
      <RangeMeter
        label="Pressure"
        unit="hPa"
        digits={1}
        value={verdict?.observed.pressure ?? null}
        low={p.low}
        high={p.high}
        hot={hot("pressure")}
        details={[
          ["Raw reading", one(verdict?.observed.pressure, "hPa")],
          ...corrected("pressure", "hPa"),
          ["24 h mean", one(p.mean, "hPa")],
          ["QC flag", qc("pressure")],
        ]}
      />
      <RangeMeter
        label="RH"
        unit="%"
        digits={0}
        value={verdict?.observed.humidity ?? null}
        low={rh.low}
        high={rh.high}
        hot={hot("humidity")}
        details={[
          ["Raw reading", one(verdict?.observed.humidity, "%", 0)],
          ...corrected("humidity", "%"),
          ["24 h mean", one(rh.mean, "%", 0)],
          ["Vapour pressure", one(verdict?.derived.vapour_pressure, "hPa")],
          ["QC flag", qc("humidity")],
        ]}
      />
      <div className="mt-3 grid grid-cols-2 gap-4">
        <RingGauge label="Health" value={station.health ?? null} />
        <RingGauge label="Trust" value={station.trust ?? null} suffix="%" />
      </div>
    </Card>
  );
}
