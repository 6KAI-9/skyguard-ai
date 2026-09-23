/**
 * Raw against corrected, for the variable the root cause blamed (§13).
 *
 * The raw reading is always shown — it is never mutated (§16's property) — and
 * the corrected value only when the confidence gate let it through (ADR-0042).
 * A withheld correction is said to be withheld; its value is not displayed,
 * because a number on screen is read as a number someone vouched for.
 */
import type { Schemas } from "@/lib/api/client";
import { percent, VARIABLE_LABEL, VARIABLE_UNIT } from "@/lib/format/labels";

const NUM = { fontVariantNumeric: "tabular-nums" } as const;

export function CorrectionDiff({
  variable,
  observed,
  correction,
}: {
  variable: Schemas["Variable"] | null | undefined;
  observed: Schemas["ObservedValues"];
  correction: Schemas["Correction"];
}) {
  if (!variable) {
    return <p className="text-sm text-muted">No single variable was blamed, so there is nothing to correct.</p>;
  }
  const raw = observed[variable];
  const unit = VARIABLE_UNIT[variable];
  const interval = correction.prediction_interval;

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div>
        <p className="text-xs text-muted">{VARIABLE_LABEL[variable]} as reported</p>
        <p className="mt-1 text-4xl font-semibold tracking-tight text-text" style={NUM}>
          <span>{raw === null || raw === undefined ? "—" : raw.toFixed(1)}</span>
          <span className="ml-1 text-base font-normal text-muted">{unit}</span>
        </p>
      </div>
      <div>
        <p className="text-xs text-muted">Corrected</p>
        {correction.applied && correction.value !== null && correction.value !== undefined ? (
          <>
            <p className="mt-1 text-4xl font-semibold tracking-tight text-text" style={NUM}>
              <span>{correction.value.toFixed(1)}</span>
              <span className="ml-1 text-base font-normal text-muted">{unit}</span>
            </p>
            <p className="mt-1 text-xs text-muted" style={NUM}>
              {interval ? `Interval ${interval[0].toFixed(1)} to ${interval[1].toFixed(1)} ${unit}` : "No interval"}
              {correction.method ? `, ${correction.method}` : ""}, confidence {percent(correction.confidence)}
            </p>
          </>
        ) : (
          <p className="mt-2 text-sm text-text">
            Not corrected. The correction did not clear its confidence gate, so the raw reading stands.
          </p>
        )}
      </div>
    </div>
  );
}
